"""In-memory corridor graphs for fast route planning (SciPy csgraph Dijkstra).

pgRouting rebuilds its graph from SQL on every call; on the 61k-edge Guwahati–Silchar network that loading,
not Dijkstra itself, dominated latency. Here each process loads a corridor's static graph once (edges, costs,
sections, bridges, simplified geometry, a KD-tree of vertices) and applies the live parts per request:
  - road status (SectionStatus): BLOCKED removes arcs; RESTRICTED multiplies cost (x1.5, or x2 one-lane) and
    removes arcs for vehicles over its weight limit;
  - bridge load limits (Bridge.load_limit_t, may be edited by inspectors) and OSM maxweight vs vehicle weight;
  - extra blocked sections and alternative-route penalties.
The database stays the source of truth; a cached graph is rebuilt whenever its corridor is rebuilt (built_at).
"""

import json
import math
import threading
from dataclasses import dataclass

import numpy as np
from django.db import connection
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from .models import Bridge, CorridorSection, RoadEdge, RoadStatus, RoadVertex, SectionStatus

RESTRICTED_FACTOR, ONE_LANE_FACTOR = 1.5, 2.0
EARTH_M_PER_DEG = 111_320.0
MIN_ARC_COST_S = 0.01  # csgraph needs strictly positive weights


@dataclass
class Overlay:
    """Live state applied to a static graph for one request."""

    cost: np.ndarray  # per arc, inf = unusable
    section_status: dict  # section index -> (status, max_weight_t, one_lane, reason)
    bridge_limit: np.ndarray  # per bridge index (last = no bridge), inf = no limit
    section_blocked: np.ndarray  # per section index (last = no section): blocked by status/extra


class CorridorGraph:
    def __init__(self, corridor):
        self.corridor_id = corridor.id
        self.built_at = corridor.built_at
        self._load()

    # ------------------------------------------------------------------ static load
    def _load(self):
        cid = self.corridor_id
        with connection.cursor() as cur:
            cur.execute(
                f"""SELECT id, source, target, cost_s, reverse_cost_s, length_m, section_id, bridge_id,
                           COALESCE(maxweight_t, 'Infinity'::float8), ref,
                           ST_AsGeoJSON(ST_Simplify(geom, 0.00004), 6)
                    FROM {RoadEdge._meta.db_table} WHERE corridor_id = %s ORDER BY id""",
                [cid],
            )
            rows = cur.fetchall()
            cur.execute(f"SELECT id, ST_X(geom), ST_Y(geom) FROM {RoadVertex._meta.db_table} WHERE corridor_id = %s ORDER BY id", [cid])
            vertices = cur.fetchall()

        # Vertices: index <-> id, coordinates, KD-tree in locally-scaled degrees (~metres / 111 km).
        self.node_ids = np.array([v[0] for v in vertices], dtype=np.int64)
        self.node_lon = np.array([v[1] for v in vertices])
        self.node_lat = np.array([v[2] for v in vertices])
        self.cos_lat = math.cos(math.radians(float(self.node_lat.mean()))) if len(vertices) else 1.0
        self.tree = cKDTree(np.column_stack([self.node_lon * self.cos_lat, self.node_lat]))
        n = len(self.node_ids)

        # Sections and bridges get dense indices; the extra last slot means "none".
        sections = list(CorridorSection.objects.filter(corridor_id=cid).order_by("id"))
        self.sections = sections
        self.section_index = {s.id: i for i, s in enumerate(sections)}
        self.no_section = len(sections)
        bridges = list(Bridge.objects.filter(corridor_id=cid).order_by("id").values_list("id", "name"))
        self.bridge_ids = [b[0] for b in bridges]
        self.bridge_names = [b[1] for b in bridges]
        self.bridge_index = {bid: i for i, bid in enumerate(self.bridge_ids)}
        self.no_bridge = len(bridges)

        m = len(rows)
        self.edge_ids = np.empty(m, dtype=np.int64)
        self.edge_length = np.empty(m)
        self.edge_section = np.empty(m, dtype=np.int32)
        self.edge_bridge = np.empty(m, dtype=np.int32)
        self.edge_maxweight = np.empty(m)
        self.edge_refs = []
        coords, offsets = [], [0]
        arc_edge, arc_from, arc_to, arc_cost, arc_fwd = [], [], [], [], []
        node_pos = {int(v): i for i, v in enumerate(self.node_ids)}
        for i, (eid, src, tgt, cost, rcost, length, sid, bid, maxw, ref, gj) in enumerate(rows):
            self.edge_ids[i] = eid
            self.edge_length[i] = length
            self.edge_section[i] = self.section_index.get(sid, self.no_section)
            self.edge_bridge[i] = self.bridge_index.get(bid, self.no_bridge)
            self.edge_maxweight[i] = maxw
            self.edge_refs.append(ref or "")
            pts = json.loads(gj)["coordinates"]
            coords.extend(pts)
            offsets.append(len(coords))
            a, b = node_pos[src], node_pos[tgt]
            if cost >= 0:
                arc_edge.append(i), arc_from.append(a), arc_to.append(b), arc_cost.append(cost), arc_fwd.append(True)
            if rcost >= 0:
                arc_edge.append(i), arc_from.append(b), arc_to.append(a), arc_cost.append(rcost), arc_fwd.append(False)
        self.coords = np.array(coords, dtype=np.float64).reshape(-1, 2) if coords else np.zeros((0, 2))
        self.offsets = np.array(offsets, dtype=np.int64)

        # Arcs sorted by (from, to) so parallel arcs form contiguous groups and the CSR structure is static.
        order = np.lexsort((np.array(arc_to), np.array(arc_from)))
        self.arc_edge = np.array(arc_edge, dtype=np.int64)[order]
        self.arc_from = np.array(arc_from, dtype=np.int64)[order]
        self.arc_to = np.array(arc_to, dtype=np.int64)[order]
        self.arc_cost = np.maximum(np.array(arc_cost, dtype=np.float64)[order], MIN_ARC_COST_S)
        self.arc_fwd = np.array(arc_fwd, dtype=bool)[order]
        self.arc_section = self.edge_section[self.arc_edge]
        self.arc_bridge = self.edge_bridge[self.arc_edge]
        self.arc_maxweight = self.edge_maxweight[self.arc_edge]
        new_pair = np.ones(len(order), dtype=bool)
        if len(order) > 1:
            new_pair[1:] = (self.arc_from[1:] != self.arc_from[:-1]) | (self.arc_to[1:] != self.arc_to[:-1])
        self.pair_start = np.flatnonzero(new_pair)
        self.pair_end = np.append(self.pair_start[1:], len(order))
        self.pair_from = self.arc_from[self.pair_start]
        self.pair_to = self.arc_to[self.pair_start]
        self.pair_key = self.pair_from * max(n, 1) + self.pair_to  # sorted, for arc lookup by (from, to)
        self.n = n
        self.edge_pos = {int(e): i for i, e in enumerate(self.edge_ids)}
        # Each edge's forward (source -> target) and reverse arc, -1 where that direction is one-way closed.
        self.edge_fwd_arc = np.full(m, -1, dtype=np.int64)
        self.edge_rev_arc = np.full(m, -1, dtype=np.int64)
        k = np.arange(len(order))
        self.edge_fwd_arc[self.arc_edge[self.arc_fwd]] = k[self.arc_fwd]
        self.edge_rev_arc[self.arc_edge[~self.arc_fwd]] = k[~self.arc_fwd]

    # ------------------------------------------------------------------ per-request overlay
    def overlay(self, weight_t: float, extra_blocked_sections=(), *, use_status: bool = True) -> Overlay:
        """use_status=False gives the normal network (every road open), for before/after comparisons."""
        statuses = {}
        for st in (SectionStatus.objects.filter(section__corridor_id=self.corridor_id) if use_status else ()):
            if st.section_id in self.section_index:
                statuses[self.section_index[st.section_id]] = (st.status, st.max_weight_t, st.one_lane, st.reason)
        size = self.no_section + 1
        blocked = np.zeros(size, dtype=bool)
        factor = np.ones(size)
        for idx, (status, max_w, one_lane, _) in statuses.items():
            if status == RoadStatus.BLOCKED or (status == RoadStatus.RESTRICTED and max_w is not None and max_w < weight_t):
                blocked[idx] = True
            elif status == RoadStatus.RESTRICTED:
                factor[idx] = ONE_LANE_FACTOR if one_lane else RESTRICTED_FACTOR
        for sid in extra_blocked_sections:
            if (idx := self.section_index.get(int(sid))) is not None:
                blocked[idx] = True

        bridge_limit = np.full(self.no_bridge + 1, np.inf)
        if self.no_bridge:
            for bid, limit in Bridge.objects.filter(corridor_id=self.corridor_id, load_limit_t__isnull=False).values_list(
                "id", "load_limit_t"
            ):
                if (idx := self.bridge_index.get(bid)) is not None:
                    bridge_limit[idx] = limit

        cost = self.arc_cost * factor[self.arc_section]
        unusable = blocked[self.arc_section] | (bridge_limit[self.arc_bridge] < weight_t) | (self.arc_maxweight < weight_t)
        cost[unusable] = np.inf
        return Overlay(cost=cost, section_status=statuses, bridge_limit=bridge_limit, section_blocked=blocked)

    def penalized(self, ov: Overlay, edge_indices, factor: float) -> Overlay:
        """Same overlay with the given edges' arcs made `factor` times more expensive (for distinct alternatives)."""
        pen = np.zeros(len(self.edge_ids), dtype=bool)
        pen[list(edge_indices)] = True
        cost = ov.cost.copy()
        cost[pen[self.arc_edge]] *= factor
        return Overlay(cost=cost, section_status=ov.section_status, bridge_limit=ov.bridge_limit,
                       section_blocked=ov.section_blocked)

    def _csr(self, cost: np.ndarray):
        """Cheapest arc per (from, to) pair, unusable pairs dropped."""
        pair_cost = np.minimum.reduceat(cost, self.pair_start) if len(cost) else cost
        keep = np.isfinite(pair_cost)
        rows, cols, data = self.pair_from[keep], self.pair_to[keep], pair_cost[keep]
        indptr = np.concatenate([[0], np.cumsum(np.bincount(rows, minlength=self.n))])
        return csr_matrix((data, cols, indptr), shape=(self.n, self.n))

    # ------------------------------------------------------------------ queries
    def index_of(self, vertex_id: int) -> int | None:
        i = int(np.searchsorted(self.node_ids, vertex_id))
        return i if i < self.n and self.node_ids[i] == vertex_id else None

    def metres(self, lon, lat, idx) -> np.ndarray:
        dx = (self.node_lon[idx] - lon) * EARTH_M_PER_DEG * math.cos(math.radians(lat))
        dy = (self.node_lat[idx] - lat) * 110_540
        return np.hypot(dx, dy)

    def nearest(self, lon: float, lat: float, max_m: float, open_nodes: np.ndarray | None = None):
        """(node index, metres) of the nearest vertex (optionally only nodes with an open road) within max_m."""
        k = min(64, self.n)
        if k == 0:
            return None
        for kk in (k, min(4096, self.n)):
            _, idx = self.tree.query([lon * self.cos_lat, lat], k=kk)
            idx = np.atleast_1d(idx)
            idx = idx[idx < self.n]
            if open_nodes is not None:
                idx = idx[open_nodes[idx]]
            if len(idx):
                d = self.metres(lon, lat, idx)
                best = int(np.argmin(d))
                return (int(idx[best]), float(d[best])) if d[best] <= max_m else None
        return None

    def open_nodes(self, ov: Overlay) -> np.ndarray:
        """Nodes with at least one road in a section open to this vehicle (bridge and OSM weight limits don't count)."""
        ok = ~ov.section_blocked[self.arc_section]
        counts = np.bincount(self.arc_from[ok], minlength=self.n) + np.bincount(self.arc_to[ok], minlength=self.n)
        return counts > 0

    def shortest(self, ov: Overlay, source: int, target: int):
        """(node index path, arc index path, total seconds) or None if unreachable."""
        dist, pred = dijkstra(self._csr(ov.cost), directed=True, indices=source, return_predecessors=True)
        if not np.isfinite(dist[target]):
            return None, dist
        nodes = [target]
        while nodes[-1] != source:
            nodes.append(int(pred[nodes[-1]]))
        nodes.reverse()
        # The arc used for each step u -> v: its (from, to) group, then the cheapest of any parallel arcs.
        path = np.array(nodes, dtype=np.int64)
        p = np.searchsorted(self.pair_key, path[:-1] * self.n + path[1:])
        arcs = self.pair_start[p].copy()
        for i in np.flatnonzero(self.pair_end[p] - arcs > 1):
            arcs[i] += np.argmin(ov.cost[arcs[i]:self.pair_end[p[i]]])
        return (nodes, arcs.tolist(), float(dist[target])), dist

    def path_cost(self, ov: Overlay, from_vertex_ids, edge_ids) -> float:
        """Seconds to drive a given path (each edge entered at its from-vertex) under this overlay; inf if any
        part of it is unusable now or isn't in the graph."""
        if not len(edge_ids):
            return 0.0
        idx = np.array([self.edge_pos.get(int(e), -1) for e in edge_ids], dtype=np.int64)
        if (idx < 0).any():
            return math.inf
        start = np.searchsorted(self.node_ids, np.asarray(from_vertex_ids, dtype=np.int64)).clip(0, max(self.n - 1, 0))
        fwd, rev = self.edge_fwd_arc[idx], self.edge_rev_arc[idx]
        use_fwd = (fwd >= 0) & (self.arc_from[fwd] == start)
        use_rev = (rev >= 0) & (self.arc_from[rev] == start)
        if not (use_fwd | use_rev).all():
            return math.inf
        return float(np.sum(ov.cost[np.where(use_fwd, fwd, rev)]))

    def distances(self, ov: Overlay, sources, *, towards: bool = False, limit: float = float("inf")) -> np.ndarray:
        """Seconds from the nearest of sources to every node (towards=True: from every node to the nearest source,
        i.e. on the reversed graph). inf where unreachable."""
        sources = [s for s in sources if s is not None]
        if not sources:
            return np.full(self.n, np.inf)
        csr = self._csr(ov.cost)
        if towards:
            csr = csr.transpose().tocsr()
        return dijkstra(csr, directed=True, indices=sources, min_only=True, limit=limit)

    def geometry(self, arcs) -> dict:
        """The path as one LineString (simplified edge geometries, each in travel direction, joined end to end)."""
        parts = []
        for i, a in enumerate(arcs):
            e = self.arc_edge[a]
            pts = self.coords[self.offsets[e]:self.offsets[e + 1]]
            if not self.arc_fwd[a]:
                pts = pts[::-1]
            parts.append(pts if i == 0 else pts[1:])  # each edge starts where the previous one ended
        line = np.round(np.concatenate(parts), 5) if parts else np.zeros((0, 2))
        return {"type": "LineString", "coordinates": line.tolist()}


_cache: dict[int, CorridorGraph] = {}
_lock = threading.Lock()


def graph_for(corridor) -> CorridorGraph:
    g = _cache.get(corridor.id)
    if g is None or g.built_at != corridor.built_at:
        with _lock:
            g = _cache.get(corridor.id)
            if g is None or g.built_at != corridor.built_at:
                g = _cache[corridor.id] = CorridorGraph(corridor)
    return g


def invalidate(corridor_id: int | None = None):
    with _lock:
        if corridor_id is None:
            _cache.clear()
        else:
            _cache.pop(corridor_id, None)


def warm_all():
    """Load every built corridor's graph (call from a background thread at process start)."""
    from .models import Corridor

    try:
        for corridor in Corridor.objects.exclude(built_at=None):
            graph_for(corridor)
    finally:
        connection.close()
