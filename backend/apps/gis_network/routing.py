"""Routing on a corridor graph with pgRouting.

plan_route() is the routing service used by the API and the fleet simulator:
- current road status from SectionStatus: BLOCKED sections are removed; RESTRICTED ones are slower
  (x1.5, or x2 for one-lane) and closed to vehicles over their weight limit;
- vehicle weight vs bridge load limits (Bridge.load_limit_t, OSM maxweight);
- a bounding-box edge filter around origin and destination for speed, falling back to the whole corridor;
- distinct alternatives by penalising edges already used (k-shortest paths tend to differ by a few metres);
- when nothing gets through, an ISOLATED result with the furthest reachable staging point.

shortest_path() is the plain static version used by the Phase 1 network checks.
"""

import json
import time
from dataclasses import asdict, dataclass, field

from django.db import connection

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
RESTRICTED_FACTOR, ONE_LANE_FACTOR = 1.5, 2.0
ALT_PENALTY = 1.6  # cost multiplier on edges of routes already found
ALT_MAX_ETA_RATIO = 1.6  # alternatives slower than this x the best are not offered
ALT_MAX_OVERLAP = 0.8  # alternatives sharing more than this share of length with a found route are skipped
SNAP_MAX_M = 5000
# Long trips (ends more than LONG_TRIP_DEG apart) use only national/state highways (road_rank 0) between
# the local zones at their ends; shorter trips also use secondary and tertiary roads (road_rank 1).
LONG_TRIP_DEG = 0.5
LOCAL_RADIUS_DEG = 0.03  # ~3 km: minor roads allowed this close to the trip's ends


# ---------------------------------------------------------------- SQL building blocks


def status_factor_sql() -> str:
    return (f"(CASE WHEN st.status = '{RoadStatus.RESTRICTED}' THEN "
            f"(CASE WHEN st.one_lane THEN {ONE_LANE_FACTOR} ELSE {RESTRICTED_FACTOR} END) ELSE 1 END)")


def edges_sql(
    corridor_id: int,
    *,
    weight_t: float | None = None,
    blocked_section_ids=(),
    penalized_edge_ids=(),
    bbox=None,
    use_status: bool = True,
    local_around=(),
    max_rank: int = 1,
) -> str:
    """pgRouting edge query. Edges that can't be used get cost -1, which pgRouting treats as absent.

    local_around: (lon, lat) points. When given, only roads with road_rank <= max_rank are used, except within
    LOCAL_RADIUS_DEG of those points where every road is. That cuts the graph several-fold (most edges are
    village streets) and is how long-haul trucks actually drive. Filters use plain numeric columns
    (road_rank, mid_lon, mid_lat) so they come from btree indexes without decoding geometries.
    """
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
    if pids := ",".join(str(int(i)) for i in penalized_edge_ids):
        factor += f" * (CASE WHEN e.id IN ({pids}) THEN {ALT_PENALTY} ELSE 1 END)"
    where = f"e.corridor_id = {int(corridor_id)}"
    box = ""
    if bbox:
        xmin, ymin, xmax, ymax = (float(v) for v in bbox)
        box = f"e.mid_lon BETWEEN {xmin} AND {xmax} AND e.mid_lat BETWEEN {ymin} AND {ymax}"
    if local_around:
        r = LOCAL_RADIUS_DEG
        major = f"(e.road_rank <= {int(max_rank)}" + (f" AND {box})" if box else ")")
        near = " OR ".join(
            f"(e.mid_lon BETWEEN {float(x) - r} AND {float(x) + r} AND e.mid_lat BETWEEN {float(y) - r} AND {float(y) + r})"
            for x, y in local_around
        )
        where += f" AND ({major} OR {near})"
    elif box:
        where += f" AND {box}"
    return (
        f"SELECT e.id, e.source, e.target, "
        f"CASE WHEN {block} THEN -1 ELSE e.cost_s * {factor} END AS cost, "
        f"CASE WHEN {block} THEN -1 ELSE e.reverse_cost_s * {factor} END AS reverse_cost "
        f"FROM {EDGE} e{joins} WHERE {where}"
    )


def blocked_section_ids(corridor_id: int) -> list[int]:
    return list(
        SectionStatus.objects.filter(section__corridor_id=corridor_id, status=RoadStatus.BLOCKED).values_list(
            "section_id", flat=True
        )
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


# ---------------------------------------------------------------- routing service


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


def _bbox(origin, destination):
    (x1, y1), (x2, y2) = origin, destination
    span = max(abs(x1 - x2), abs(y1 - y2))
    margin = max(0.12, 0.4 * span)
    return (min(x1, x2) - margin, min(y1, y2) - margin, max(x1, x2) + margin, max(y1, y2) + margin)


def describe_path(path, *, rank: int, weight_t: float) -> PlannedRoute:
    nodes, edges = [n for n, _ in path], [e for _, e in path]
    with connection.cursor() as cur:
        # One pass: per-edge rows plus (on every row, cheap to ignore) the merged display geometry.
        cur.execute(
            f"""WITH p AS (SELECT * FROM unnest(%s::bigint[], %s::bigint[]) WITH ORDINALITY AS t(node, edge, ord)),
                     r AS (
                        SELECT p.ord, e.id, e.length_m,
                               (CASE WHEN p.node = e.source THEN e.cost_s ELSE e.reverse_cost_s END) * {status_factor_sql()} AS secs,
                               e.section_id, e.ref, e.bridge_id, b.load_limit_t, b.name AS bridge_name,
                               ST_Simplify(CASE WHEN p.node = e.source THEN e.geom ELSE ST_Reverse(e.geom) END, 0.00004) AS g
                        FROM p JOIN {EDGE} e ON e.id = p.edge
                        LEFT JOIN {STATUS} st ON st.section_id = e.section_id
                        LEFT JOIN {BRIDGE} b ON b.id = e.bridge_id)
                SELECT ord, id, length_m, secs, section_id, ref, bridge_id, load_limit_t, bridge_name,
                       CASE WHEN ord = 1 THEN (SELECT ST_AsGeoJSON(ST_LineMerge(ST_Collect(g ORDER BY ord)), 5) FROM r) END
                FROM r ORDER BY ord""",
            [nodes, edges],
        )
        rows = cur.fetchall()
        geometry = rows[0][9]

    distance_m = sum(r[2] for r in rows)
    seconds = sum(r[3] for r in rows)
    refs = {}
    for r in rows:
        for ref in filter(None, (r[5] or "").split(";")):
            refs[ref] = refs.get(ref, 0) + r[2] / 1000

    # Consecutive edges in the same section become one segment.
    segments, warnings = [], []
    sections = {s.id: s for s in CorridorSection.objects.filter(id__in={r[4] for r in rows if r[4]})}
    statuses = {s.section_id: s for s in SectionStatus.objects.filter(section_id__in=sections)}
    for r in rows:
        sid = r[4]
        if sid and segments and segments[-1]["section_id"] == sid:
            segments[-1]["distance_km"] += r[2] / 1000
            continue
        if sid:
            section, st = sections[sid], statuses.get(sid)
            segments.append({
                "section_id": sid, "slug": section.slug, "name": section.name, "route_ref": section.route_ref,
                "status": st.status if st else RoadStatus.OPEN, "distance_km": r[2] / 1000,
            })
            if st and st.status == RoadStatus.RESTRICTED:
                what = "one-lane traffic" if st.one_lane else "restricted"
                warnings.append(f"{section.route_ref} {section.name}: {what}" + (f" ({st.reason})" if st.reason else ""))
    for seg in segments:
        seg["distance_km"] = round(seg["distance_km"], 2)
    tight = {r[8] or "unnamed bridge" for r in rows if r[7] is not None and r[7] < weight_t * 1.2}
    warnings += [f"Bridge near its load limit: {name}" for name in sorted(tight)]

    return PlannedRoute(
        rank=rank,
        distance_km=round(distance_m / 1000, 2),
        eta_min=round(seconds / 60, 1),
        geometry=json.loads(geometry),
        segments=segments,
        refs={k: round(v, 1) for k, v in sorted(refs.items(), key=lambda kv: -kv[1])},
        warnings=warnings,
        edge_ids=edges,
        nodes=nodes,
    )


def staging_point(corridor_id: int, source: int, destination, weight_t: float) -> dict | None:
    """The reachable vertex closest to the destination: where a cut-off truck should wait."""
    lon, lat = destination
    with connection.cursor() as cur:
        cur.execute(
            f"""SELECT ST_X(v.geom), ST_Y(v.geom),
                       ST_Distance(v.geom::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography)
                FROM pgr_drivingDistance(%s, %s::bigint, 1e9::float8, directed := true) dd
                JOIN {VERTEX} v ON v.id = dd.node
                ORDER BY 3 LIMIT 1""",
            [lon, lat, edges_sql(corridor_id, weight_t=weight_t), source],
        )
        row = cur.fetchone()
        if not row:
            return None
        cur.execute(
            f"""SELECT name, route_ref FROM {SECTION} WHERE corridor_id = %s
                ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326) LIMIT 1""",
            [corridor_id, row[0], row[1]],
        )
        near = cur.fetchone()
    return {
        "lon": round(row[0], 5), "lat": round(row[1], 5), "km_from_destination": round(row[2] / 1000, 1),
        "near": f"{near[1]} {near[0]}" if near else "",
    }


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
    blocked = blocked_section_ids(corridor.id) + [int(i) for i in extra_blocked_section_ids]
    blocked_names = list(CorridorSection.objects.filter(id__in=blocked).values_list("name", flat=True))

    def done(status, **kwargs):
        return RoutePlan(status=status, corridor=corridor.slug, vehicle=vehicle, blocked_sections=blocked_names,
                         compute_ms=round((time.perf_counter() - started) * 1000, 1), **kwargs)

    # The origin may move to the nearest point with an open road (a truck at a junction takes the open branch);
    # the destination may not: if it is only reachable over blocked roads, that is an isolation, not a re-snap.
    o = (from_vertex, 0.0) if from_vertex else nearest_vertex(corridor.id, *origin, max_m=SNAP_MAX_M, blocked_section_ids=blocked)
    d = nearest_vertex(corridor.id, *destination, max_m=SNAP_MAX_M)
    if not o or not d:
        return done("NOT_FOUND", origin=None, destination=None, routes=[],
                    message="Origin or destination is more than 5 km from the corridor network")
    ends = dict(origin={"lon": origin[0], "lat": origin[1], "snapped_m": round(o[1])},
                destination={"lon": destination[0], "lat": destination[1], "snapped_m": round(d[1])})

    long_trip = max(abs(origin[0] - destination[0]), abs(origin[1] - destination[1])) > LONG_TRIP_DEG

    def search(penalized=()):
        """Cheapest graph first, widening until a route is found (so a route is never missed, only sped up):
        long-haul roads in the bounding box -> main roads in the box -> main roads anywhere -> every road."""
        common = dict(weight_t=weight, blocked_section_ids=extra_blocked_section_ids, penalized_edge_ids=penalized)
        ends, box = (origin, destination), _bbox(origin, destination)
        attempts = []
        if long_trip:
            attempts.append(dict(bbox=box, local_around=ends, max_rank=0))
        attempts += [dict(bbox=box, local_around=ends, max_rank=1), dict(local_around=ends, max_rank=1), {}]
        for extra in attempts:
            if path := dijkstra(edges_sql(corridor.id, **extra, **common), o[0], d[0]):
                return path
        return []

    path = search()
    if not path:
        if o[0] == d[0]:
            return done("OK", routes=[], **ends, message="Origin and destination are the same point")
        return done("ISOLATED", routes=[], **ends, staging_point=staging_point(corridor.id, o[0], destination, weight),
                    message="No open road reaches the destination for this vehicle")

    routes = [describe_path(path, rank=1, weight_t=weight)]
    penalized = set(routes[0].edge_ids)
    for _ in range(max(0, alternatives - 1) * 2):
        if len(routes) >= alternatives:
            break
        alt = search(penalized)
        if not alt:
            break
        penalized |= {e for _, e in alt}
        candidate = describe_path(alt, rank=len(routes) + 1, weight_t=weight)
        if candidate.eta_min > routes[0].eta_min * ALT_MAX_ETA_RATIO:
            break
        if any(_overlap(candidate, r) > ALT_MAX_OVERLAP for r in routes):
            continue
        routes.append(candidate)
    return done("OK", routes=routes, **ends)


def _overlap(a: PlannedRoute, b: PlannedRoute) -> float:
    shared = set(a.edge_ids) & set(b.edge_ids)
    if not shared:
        return 0.0
    with connection.cursor() as cur:
        cur.execute(f"SELECT COALESCE(sum(length_m), 0) FROM {EDGE} WHERE id = ANY(%s)", [list(shared)])
        shared_m = cur.fetchone()[0]
    return shared_m / 1000 / a.distance_km if a.distance_km else 1.0
