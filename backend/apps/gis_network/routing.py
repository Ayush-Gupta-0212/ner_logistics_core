"""Routing on a corridor graph.

plan_route() is the routing service used by the API and the fleet simulator. It runs on an in-memory copy of the
corridor graph (graph_engine: SciPy Dijkstra), with live road status overlaid on every call:
- BLOCKED sections are removed; RESTRICTED ones are slower (x1.5, or x2 for one-lane) and closed to vehicles
  over their weight limit;
- vehicle weight vs bridge load limits (Bridge.load_limit_t, OSM maxweight);
- distinct alternatives by penalising edges already used (k-shortest paths tend to differ by a few metres);
- when nothing gets through, an ISOLATED result with the reachable staging point nearest the destination.
The database stays the source of truth: status is read fresh on every call, and the graph reloads when a
corridor is rebuilt.

shortest_path() is the plain static pgRouting version used by the Phase 1 network checks, and doubles as an
independent cross-check of the engine in the tests.
"""

import time
from dataclasses import asdict, dataclass, field

import numpy as np
from django.db import connection

from .graph_engine import ONE_LANE_FACTOR, RESTRICTED_FACTOR, graph_for
from .models import Bridge, CorridorSection, RoadEdge, RoadStatus, RoadVertex, SectionStatus

EDGE = RoadEdge._meta.db_table
VERTEX = RoadVertex._meta.db_table
STATUS = SectionStatus._meta.db_table
BRIDGE = Bridge._meta.db_table
SECTION = CorridorSection._meta.db_table

VEHICLES = {
    "CAR": {"label": "Car / light vehicle", "weight_t": 1.5},
    "TRUCK_7T": {"label": "7 t truck", "weight_t": 7.0},
    "TRUCK_16T": {"label": "16 t truck", "weight_t": 16.0},
    "TANKER_25T": {"label": "25 t fuel tanker", "weight_t": 25.0},
}
DEFAULT_VEHICLE = "TRUCK_16T"
ALT_PENALTY = 1.6  # cost multiplier on edges of routes already found
ALT_MAX_ETA_RATIO = 1.6  # alternatives slower than this x the best are not offered
ALT_MAX_OVERLAP = 0.8  # alternatives sharing more than this share of length with a found route are skipped
SNAP_MAX_M = 5000


# ---------------------------------------------------------------- SQL building blocks (pgRouting)


def status_factor_sql() -> str:
    return (f"(CASE WHEN st.status = '{RoadStatus.RESTRICTED}' THEN "
            f"(CASE WHEN st.one_lane THEN {ONE_LANE_FACTOR} ELSE {RESTRICTED_FACTOR} END) ELSE 1 END)")


def edges_sql(corridor_id: int, *, weight_t: float | None = None, blocked_section_ids=(), use_status: bool = True) -> str:
    """pgRouting edge query with the same rules as the engine. Unusable edges get cost -1 (pgRouting skips them)."""
    blocked = []
    if use_status:
        blocked.append(f"st.status = '{RoadStatus.BLOCKED}'")
    if ids := ",".join(str(int(i)) for i in blocked_section_ids):
        blocked.append(f"e.section_id IN ({ids})")
    joins = f" LEFT JOIN {STATUS} st ON st.section_id = e.section_id" if use_status else ""
    if weight_t:
        w = float(weight_t)
        joins += f" LEFT JOIN {BRIDGE} b ON b.id = e.bridge_id"
        blocked.append(f"(b.load_limit_t IS NOT NULL AND b.load_limit_t < {w})")
        blocked.append(f"(e.maxweight_t IS NOT NULL AND e.maxweight_t < {w})")
        if use_status:
            blocked.append(f"(st.status = '{RoadStatus.RESTRICTED}' AND st.max_weight_t IS NOT NULL AND st.max_weight_t < {w})")
    block = " OR ".join(blocked) or "false"
    factor = status_factor_sql() if use_status else "1"
    return (
        f"SELECT e.id, e.source, e.target, "
        f"CASE WHEN {block} THEN -1 ELSE e.cost_s * {factor} END AS cost, "
        f"CASE WHEN {block} THEN -1 ELSE e.reverse_cost_s * {factor} END AS reverse_cost "
        f"FROM {EDGE} e{joins} WHERE e.corridor_id = {int(corridor_id)}"
    )


def nearest_vertex(
    corridor_id: int, lon: float, lat: float, max_m: float = 2000, blocked_section_ids=()
) -> tuple[int, float] | None:
    """Closest graph vertex to a point that still has an open road, with its distance in metres.

    A vertex whose every road is in a blocked section can't start or end a trip, so it is skipped.
    Returns None if nothing usable is within max_m.
    """
    point = "ST_SetSRID(ST_MakePoint(%s, %s), 4326)"
    ids = [int(i) for i in blocked_section_ids]
    open_edge = "(e.section_id IS NULL OR NOT (e.section_id = ANY(%s)))"
    radius_deg = max_m / 90_000  # generous: a degree of longitude is ~100 km here
    row = None
    with connection.cursor() as cur:
        # Nearest candidates straight from the spatial index first, then the open-road check on just those.
        # (Filtering every vertex of the corridor first made this the slowest step of routing.)
        for limit in (64, 5000):
            cur.execute(
                f"""WITH cand AS (
                        SELECT v.id, v.geom FROM {VERTEX} v
                        WHERE v.corridor_id = %s AND v.geom && ST_Expand({point}, %s)
                        ORDER BY v.geom <-> {point} LIMIT %s)
                    SELECT c.id, ST_Distance(c.geom::geography, {point}::geography) FROM cand c
                    WHERE EXISTS (SELECT 1 FROM {EDGE} e WHERE e.source = c.id AND {open_edge})
                       OR EXISTS (SELECT 1 FROM {EDGE} e WHERE e.target = c.id AND {open_edge})
                    ORDER BY c.geom <-> {point} LIMIT 1""",
                [corridor_id, lon, lat, radius_deg, lon, lat, limit, lon, lat, ids, ids, lon, lat],
            )
            row = cur.fetchone()
            if row:
                break
    if not row or row[1] > max_m:
        return None
    return row[0], row[1]


def dijkstra(sql: str, source: int, target: int) -> list[tuple[int, int]]:
    """[(node, edge), ...] in travel order; each edge is entered at `node`. Empty if unreachable."""
    if source == target:
        return []
    with connection.cursor() as cur:
        cur.execute(
            "SELECT node, edge FROM pgr_dijkstra(%s, %s::bigint, %s::bigint, directed := true) WHERE edge <> -1 ORDER BY seq",
            [sql, source, target],
        )
        return cur.fetchall()


# ---------------------------------------------------------------- static shortest path (Phase 1 checks)


@dataclass
class RouteResult:
    edge_ids: list
    length_km: float
    duration_min: float
    compute_ms: float
    ref_km: dict = field(default_factory=dict)

    def ref_share(self, ref: str) -> float:
        return self.ref_km.get(ref, 0.0) / self.length_km if self.length_km else 0.0


def shortest_path(corridor_id: int, source: int, target: int, blocked_section_ids=()) -> RouteResult | None:
    """Fastest path on the static network (ignores live status), or None when the target can't be reached."""
    started = time.perf_counter()
    path = dijkstra(edges_sql(corridor_id, blocked_section_ids=blocked_section_ids, use_status=False), source, target)
    compute_ms = (time.perf_counter() - started) * 1000
    if not path:
        return None
    edge_ids = [e for _, e in path]
    with connection.cursor() as cur:
        cur.execute(
            f"""WITH p AS (SELECT * FROM unnest(%s::bigint[], %s::bigint[]) AS t(node, edge))
                SELECT sum(e.length_m), sum(CASE WHEN p.node = e.source THEN e.cost_s ELSE e.reverse_cost_s END)
                FROM p JOIN {EDGE} e ON e.id = p.edge""",
            [[n for n, _ in path], edge_ids],
        )
        length_m, seconds = cur.fetchone()
        cur.execute(
            f"""SELECT r.ref, sum(e.length_m) FROM {EDGE} e
                CROSS JOIN LATERAL unnest(string_to_array(e.ref, ';')) AS r(ref)
                WHERE e.id = ANY(%s) AND e.ref <> '' GROUP BY r.ref""",
            [edge_ids],
        )
        ref_km = {ref: m / 1000 for ref, m in cur.fetchall()}
    return RouteResult(edge_ids, length_m / 1000, seconds / 60, compute_ms, ref_km)


# ---------------------------------------------------------------- routing service (in-memory graph engine)


@dataclass
class PlannedRoute:
    rank: int
    distance_km: float
    eta_min: float
    geometry: dict
    segments: list
    refs: dict
    warnings: list
    edge_ids: list = field(repr=False)
    nodes: list = field(repr=False)


@dataclass
class RoutePlan:
    status: str  # OK | ISOLATED | NOT_FOUND
    corridor: str
    vehicle: str
    origin: dict | None
    destination: dict | None
    routes: list
    compute_ms: float
    staging_point: dict | None = None
    blocked_sections: list = field(default_factory=list)
    message: str = ""

    def as_dict(self, include_edges=False) -> dict:
        data = asdict(self)
        for route in data["routes"]:
            route.pop("nodes")
            if not include_edges:
                route.pop("edge_ids")
        return data


def describe(g, ov, nodes, arcs, *, rank: int, weight_t: float) -> PlannedRoute:
    """Turn a path on the in-memory graph into the API's route description (no database round trips)."""
    edges = g.arc_edge[arcs]
    seconds = float(np.sum(ov.cost[arcs]))
    distance_m = float(np.sum(g.edge_length[edges]))
    refs = {}
    for e in edges:
        for ref in filter(None, g.edge_refs[e].split(";")):
            refs[ref] = refs.get(ref, 0) + g.edge_length[e] / 1000

    segments, warnings = [], []
    for e in edges:
        idx = int(g.edge_section[e])
        if idx == g.no_section:
            continue
        if segments and segments[-1]["_idx"] == idx:
            segments[-1]["distance_km"] += g.edge_length[e] / 1000
            continue
        section = g.sections[idx]
        status = ov.section_status.get(idx)
        segments.append({"_idx": idx, "section_id": section.id, "slug": section.slug, "name": section.name,
                         "route_ref": section.route_ref, "status": status[0] if status else RoadStatus.OPEN,
                         "distance_km": g.edge_length[e] / 1000})
        if status and status[0] == RoadStatus.RESTRICTED:
            what = "one-lane traffic" if status[2] else "restricted"
            warnings.append(f"{section.route_ref} {section.name}: {what}" + (f" ({status[3]})" if status[3] else ""))
    for seg in segments:
        seg.pop("_idx")
        seg["distance_km"] = round(seg["distance_km"], 2)
    tight = sorted({g.bridge_names[b] or "unnamed bridge" for b in set(g.edge_bridge[edges].tolist())
                    if b != g.no_bridge and ov.bridge_limit[b] < weight_t * 1.2})
    warnings += [f"Bridge near its load limit: {name}" for name in tight]

    return PlannedRoute(
        rank=rank,
        distance_km=round(distance_m / 1000, 2),
        eta_min=round(seconds / 60, 1),
        geometry=g.geometry(arcs),
        segments=segments,
        refs={k: round(v, 1) for k, v in sorted(refs.items(), key=lambda kv: -kv[1])},
        warnings=warnings,
        edge_ids=[int(g.edge_ids[e]) for e in edges],
        nodes=[int(g.node_ids[n]) for n in nodes[:-1]],
    )


def plan_route(
    corridor,
    origin,
    destination,
    *,
    vehicle: str = DEFAULT_VEHICLE,
    alternatives: int = 1,
    extra_blocked_section_ids=(),
    from_vertex: int | None = None,
) -> RoutePlan:
    """Plan up to `alternatives` routes between two (lon, lat) points for a vehicle under current road status."""
    started = time.perf_counter()
    if vehicle not in VEHICLES:
        raise ValueError(f"Unknown vehicle {vehicle!r}; choose from {', '.join(VEHICLES)}")
    weight = VEHICLES[vehicle]["weight_t"]
    g = graph_for(corridor)
    ov = g.overlay(weight, extra_blocked_section_ids)
    extra = {g.section_index.get(int(s)) for s in extra_blocked_section_ids}
    blocked_names = [g.sections[i].name for i in range(g.no_section)
                     if (ov.section_status.get(i, ("",))[0] == RoadStatus.BLOCKED) or i in extra]

    def done(status, **kwargs):
        return RoutePlan(status=status, corridor=corridor.slug, vehicle=vehicle, blocked_sections=blocked_names,
                         compute_ms=round((time.perf_counter() - started) * 1000, 1), **kwargs)

    # The origin may move to the nearest point with an open road (a truck at a junction takes the open branch);
    # the destination may not: if it is only reachable over blocked roads, that is an isolation, not a re-snap.
    if from_vertex is not None:
        o = (g.index_of(int(from_vertex)), 0.0)
        o = o if o[0] is not None else None
    else:
        o = g.nearest(*origin, SNAP_MAX_M, open_nodes=g.open_nodes(ov))
    d = g.nearest(*destination, SNAP_MAX_M)
    if not o or not d:
        return done("NOT_FOUND", origin=None, destination=None, routes=[],
                    message="Origin or destination is more than 5 km from the corridor network")
    ends = dict(origin={"lon": origin[0], "lat": origin[1], "snapped_m": round(o[1])},
                destination={"lon": destination[0], "lat": destination[1], "snapped_m": round(d[1])})
    if o[0] == d[0]:
        return done("OK", routes=[], **ends, message="Origin and destination are the same point")

    found, dist = g.shortest(ov, o[0], d[0])
    if not found:
        reachable = np.flatnonzero(np.isfinite(dist))
        staging = None
        if len(reachable):
            metres = g.metres(destination[0], destination[1], reachable)
            best = int(reachable[int(np.argmin(metres))])
            staging = {"lon": round(float(g.node_lon[best]), 5), "lat": round(float(g.node_lat[best]), 5),
                       "km_from_destination": round(float(metres.min()) / 1000, 1),
                       "near": _nearest_section_name(corridor.id, g.node_lon[best], g.node_lat[best])}
        return done("ISOLATED", routes=[], **ends, staging_point=staging,
                    message="No open road reaches the destination for this vehicle")

    nodes, arcs, _ = found
    routes = [describe(g, ov, nodes, arcs, rank=1, weight_t=weight)]
    used = {int(g.arc_edge[a]) for a in arcs}
    for _ in range(max(0, alternatives - 1) * 2):
        if len(routes) >= alternatives:
            break
        alt, _ = g.shortest(g.penalized(ov, used, ALT_PENALTY), o[0], d[0])
        if not alt:
            break
        alt_nodes, alt_arcs, _ = alt
        used |= {int(g.arc_edge[a]) for a in alt_arcs}
        candidate = describe(g, ov, alt_nodes, alt_arcs, rank=len(routes) + 1, weight_t=weight)
        if candidate.eta_min > routes[0].eta_min * ALT_MAX_ETA_RATIO:
            break
        if any(_overlap(g, candidate, r) > ALT_MAX_OVERLAP for r in routes):
            continue
        routes.append(candidate)
    return done("OK", routes=routes, **ends)


def path_seconds(corridor, from_vertex_ids, edge_ids, *, vehicle: str = DEFAULT_VEHICLE) -> float:
    """Travel time of an existing path under current road status for this vehicle (inf if it is now unusable)."""
    g = graph_for(corridor)
    return g.path_cost(g.overlay(VEHICLES[vehicle]["weight_t"]), from_vertex_ids, edge_ids)


def _overlap(g, a: PlannedRoute, b: PlannedRoute) -> float:
    shared = set(a.edge_ids) & set(b.edge_ids)
    if not shared or not a.distance_km:
        return 0.0
    shared_m = sum(g.edge_length[g.edge_pos[e]] for e in shared)
    return shared_m / 1000 / a.distance_km


def _nearest_section_name(corridor_id: int, lon: float, lat: float) -> str:
    with connection.cursor() as cur:
        cur.execute(
            f"""SELECT name, route_ref FROM {SECTION} WHERE corridor_id = %s
                ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326) LIMIT 1""",
            [corridor_id, float(lon), float(lat)],
        )
        row = cur.fetchone()
    return f"{row[1]} {row[0]}" if row else ""
