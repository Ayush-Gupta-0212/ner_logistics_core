"""Corridor network build: guide roads -> clip area -> OSM roads -> osm2pgrouting -> project tables.

Re-running with the same cached downloads gives the same result. Vertices and edges are replaced; sections and
bridges are updated in place so anything attached to them later (status history, inspections) survives.
"""

import hashlib
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from datetime import timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Polygon
from django.db import connection, transaction
from django.utils import timezone

from ..models import Bridge, Corridor, CorridorSection, RoadEdge, RoadVertex
from . import dem, overpass
from .costs import cost_update_sql
from .osm_tags import read_way_tags
from .spec import CorridorSpec, overpass_ref_regex, ref_like
from .tools import PipelineError, db_params, pg_tool, run

STAGING_SCHEMA = "osm_staging"
SNAP_TOLERANCE_M = 5000
CLIP_EDGE_M = 200  # islands closer than this to the clip boundary are clipping artifacts
TILE_DEG = 0.5  # Overpass download tile size
MAX_SPLIT_DEPTH = 2  # a failing tile is split into quarters at most twice (0.5° -> 0.125°)
PARALLEL_TILES = 3
OFF_ROUTE_PENALTY = 5  # section paths prefer edges carrying the route's ref

EDGE = RoadEdge._meta.db_table
VERTEX = RoadVertex._meta.db_table
SECTION = CorridorSection._meta.db_table
BRIDGE = Bridge._meta.db_table


def cell_pieces(area, x, y, size) -> list:
    """The polygons of `area` that fall inside the grid cell with lower-left corner (x, y)."""
    cell = Polygon.from_bbox((x, y, x + size, y + size))
    cell.srid = 4326
    piece = area.intersection(cell)
    if piece.empty:
        return []
    geoms = list(piece) if piece.geom_type in ("MultiPolygon", "GeometryCollection") else [piece]
    return [g for g in geoms if g.geom_type == "Polygon" and not g.empty]


class NetworkBuilder:
    def __init__(self, spec: CorridorSpec, *, refresh=False, with_dem=True, osm_file: Path | None = None, log=print):
        self.spec = spec
        self.refresh = refresh
        self.with_dem = with_dem
        self.osm_file_override = osm_file
        self.log = log
        self.data_dir = Path(settings.DATA_DIR) / "osm" / spec.slug
        self.stats = {}

    # ------------------------------------------------------------------ orchestration
    def build(self) -> Corridor:
        spec = self.spec
        self.log(f"== {spec.name} ({spec.slug}) ==")
        corridor, _ = Corridor.objects.update_or_create(slug=spec.slug, defaults={"name": spec.name})

        if self.osm_file_override:
            osm_file, clip = self.osm_file_override, None
        else:
            clip = self.clip_area()
            osm_file = self.download_roads(clip)

        self.import_staging(osm_file)
        tags = list(read_way_tags(osm_file))
        self.log(f"  read tags for {len(tags)} ways")

        dem_path = None
        if self.with_dem:
            extent = clip.extent if clip else None
            dem_path = dem.ensure_dem(spec.slug, extent or self._bbox_extent(), refresh=self.refresh, log=self.log)

        with transaction.atomic():
            with connection.cursor() as cur:
                self.load_graph(cur, corridor)
                self.apply_tags(cur, corridor, tags)
                self.prune_islands(cur, corridor, clip)
                if dem_path:
                    self.stats["dem"] = dem.apply_elevations(cur, corridor, dem_path, log=self.log)
                self.compute_bendiness(cur, corridor)
                cur.execute(cost_update_sql(EDGE), [corridor.id])
                self.build_bridges(cur, corridor)
                self.build_sections(cur, corridor)
                self.collect_stats(cur, corridor)
            corridor.clip_area = clip
            corridor.built_at = timezone.now()
            corridor.build_info = {
                **self.stats,
                "osm_file": str(osm_file),
                "osm_file_mtime": datetime.fromtimestamp(osm_file.stat().st_mtime, tz=dt_timezone.utc).isoformat(),
                "spec": str(spec.path),
            }
            corridor.save()
        self.log(f"  done: {self.stats['edges']} edges, {self.stats['total_length_km']:.0f} km, "
                 f"{self.stats['sections']} sections, {self.stats['bridges']} bridges")
        return corridor

    def _bbox_extent(self):
        b = self.spec.bbox
        return (b["west"], b["south"], b["east"], b["north"])

    # ------------------------------------------------------------------ download
    def clip_area(self) -> GEOSGeometry:
        """Buffer around the guide highways (the corridor's national highways), simplified for Overpass."""
        b, spec = self.spec.bbox, self.spec
        query = (
            f'[out:json][timeout:600];way["highway"]["ref"~"{overpass_ref_regex(spec.guide_refs)}"]'
            f'({b["south"]},{b["west"]},{b["north"]},{b["east"]});out geom;'
        )
        guide = overpass.load_json(overpass.fetch(query, self.data_dir / "guide.json", refresh=self.refresh, log=self.log))
        lines = [
            "(" + ",".join(f"{p['lon']} {p['lat']}" for p in el["geometry"]) + ")"
            for el in guide["elements"]
            if el.get("type") == "way" and len(el.get("geometry", [])) >= 2
        ]
        if not lines:
            raise PipelineError(f"No guide roads with refs {spec.guide_refs} found in the bbox")
        self.stats["guide_ways"] = len(lines)
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT ST_AsText(ST_Multi(ST_SimplifyPreserveTopology(
                    ST_Buffer(ST_GeomFromText(%s, 4326)::geography, %s)::geometry, 0.003)))
                """,
                ["MULTILINESTRING(" + ",".join(lines) + ")", spec.buffer_km * 1000],
            )
            clip = GEOSGeometry(cur.fetchone()[0], srid=4326)
        self.log(f"  clip area: {len(clip)} polygon(s), {clip.num_coords} points, from {len(lines)} guide ways")
        return clip

    def download_roads(self, clip) -> Path:
        """Fetch the roads tile by tile (big single queries time out on the public Overpass server), then merge.

        Tiles are cached under data/osm/<corridor>/tiles/, named by grid cell and query hash, so an interrupted
        download resumes and a changed spec re-fetches only what changed.
        """
        tiles = self.tiles(clip)
        # A few tiles at once, each starting on a different server (public servers allow ~2 queries per client).
        with ThreadPoolExecutor(max_workers=PARALLEL_TILES) as pool:
            futures = [
                pool.submit(self.fetch_tile, x, y, TILE_DEG, polygons, 0, i)
                for i, ((x, y), polygons) in enumerate(tiles)
            ]
            parts = [path for future in futures for path in future.result()]
        merged = self.data_dir / "roads.osm"
        if not merged.exists() or any(p.stat().st_mtime > merged.stat().st_mtime for p in parts) or self.refresh:
            counts = overpass.merge_osm(parts, merged)
            self.log(f"  merged {len(parts)} tile(s): {counts['nodes']} nodes, {counts['ways']} ways "
                     f"({merged.stat().st_size / 1e6:.1f} MB)")
        self.stats["download_tiles"] = len(parts)
        return merged

    def tile_query(self, x, y, depth, polygons) -> tuple[str, Path]:
        classes = "|".join(self.spec.highway_classes)
        statements = []
        for polygon in polygons:
            ring = " ".join(f"{lat:.5f} {lon:.5f}" for lon, lat in polygon.exterior_ring.coords)
            statements.append(f'way["highway"~"^({classes})(_link)?$"](poly:"{ring}");')
        # Modest declared limits: busy Overpass servers turn away queries that ask for more memory/time than they have.
        query = "[out:xml][timeout:300][maxsize:536870912];(" + "".join(statements) + ");(._;>;);out body;"
        digest = hashlib.sha1(query.encode()).hexdigest()[:8]
        name = f"roads_{x:.2f}_{y:.2f}_{digest}.osm" if depth == 0 else f"roads_{x:.3f}_{y:.3f}_d{depth}_{digest}.osm"
        return query, self.data_dir / "tiles" / name

    def quarters(self, x, y, size, polygons):
        half, area = size / 2, MultiPolygon(polygons, srid=4326)
        for dx in (0, half):
            for dy in (0, half):
                if pieces := cell_pieces(area, x + dx, y + dy, half):
                    yield x + dx, y + dy, half, pieces

    def cached(self, x, y, size, polygons, depth) -> bool:
        """True if this tile, or every one of its quarters (recursively), is already downloaded."""
        if self.refresh:
            return False
        if self.tile_query(x, y, depth, polygons)[1].exists():
            return True
        return depth < MAX_SPLIT_DEPTH and all(
            self.cached(qx, qy, qs, qp, depth + 1) for qx, qy, qs, qp in self.quarters(x, y, size, polygons)
        )

    def fetch_tile(self, x, y, size, polygons, depth=0, server=0) -> list[Path]:
        """Download one tile; if Overpass keeps failing on it, split it into quarters (down to MAX_SPLIT_DEPTH).

        A tile that was split on an earlier run goes straight to its cached quarters.
        """
        query, path = self.tile_query(x, y, depth, polygons)
        last_level = depth >= MAX_SPLIT_DEPTH
        if not path.exists() and not last_level and self.cached(x, y, size, polygons, depth):
            return [p for qx, qy, qs, qp in self.quarters(x, y, size, polygons)
                    for p in self.fetch_tile(qx, qy, qs, qp, depth + 1, server)]
        try:
            return [overpass.fetch(query, path, refresh=self.refresh, attempts=6 if last_level else 3,
                                   start_server=server, log=self.log)]
        except PipelineError:
            if last_level:
                raise
        self.log(f"  tile {x:.3f},{y:.3f} is too heavy for Overpass right now; splitting it into 4")
        parts = []
        for i, (qx, qy, qs, qp) in enumerate(self.quarters(x, y, size, polygons), start=1):
            parts += self.fetch_tile(qx, qy, qs, qp, depth + 1, server + i)
        return parts

    def tiles(self, clip):
        """Grid cells of TILE_DEG covering the clip area, each with its piece of the clip polygon."""
        xmin, ymin, xmax, ymax = clip.extent
        cells = []
        x = math.floor(xmin / TILE_DEG) * TILE_DEG
        while x < xmax:
            y = math.floor(ymin / TILE_DEG) * TILE_DEG
            while y < ymax:
                if pieces := cell_pieces(clip, x, y, TILE_DEG):
                    cells.append(((round(x, 4), round(y, 4)), pieces))
                y += TILE_DEG
            x += TILE_DEG
        self.log(f"  {len(cells)} download tile(s) of {TILE_DEG}°")
        return cells

    # ------------------------------------------------------------------ osm2pgrouting
    def staging(self, table: str) -> str:
        # osm2pgrouting 3.0 prefixes ways / ways_vertices_pgr per corridor; its `configuration` table is shared.
        return f'{STAGING_SCHEMA}."{self.spec.slug}_{table}"'

    def import_staging(self, osm_file: Path):
        db = db_params()
        with connection.cursor() as cur:
            cur.execute(f"CREATE SCHEMA IF NOT EXISTS {STAGING_SCHEMA}")
        mapconfig = Path(settings.PIPELINE_DIR) / "osm2pgrouting" / "mapconfig.xml"
        self.log(f"  osm2pgrouting: importing {osm_file.name} into {STAGING_SCHEMA}")
        run([
            pg_tool("osm2pgrouting"), "--file", osm_file, "--conf", mapconfig,
            "--schema", STAGING_SCHEMA, "--prefix", f"{self.spec.slug}_", "--clean",
            "--dbname", db["name"], "--username", db["user"], "--password", db["password"],
            "--host", db["host"], "--port", db["port"],
        ])

    # ------------------------------------------------------------------ transform
    def load_graph(self, cur, corridor):
        off = corridor.id_offset
        cur.execute(f"DELETE FROM {EDGE} WHERE corridor_id = %s", [corridor.id])
        cur.execute(f"DELETE FROM {VERTEX} WHERE corridor_id = %s", [corridor.id])
        cur.execute(
            f"""INSERT INTO {VERTEX} (id, corridor_id, osm_id, elevation_m, geom)
                SELECT v.id + %s, %s, v.osm_id, NULL, v.geom FROM {self.staging('ways_vertices_pgr')} v""",
            [off, corridor.id],
        )
        cur.execute(
            f"""INSERT INTO {EDGE} (id, corridor_id, osm_id, source, target, highway, ref, name, oneway,
                                   maxspeed_kmh, is_bridge, maxweight_t, length_m, slope_pct, cost_s,
                                   reverse_cost_s, section_id, bridge_id, road_rank, mid_lon, mid_lat, geom)
                SELECT w.id + %s, %s, w.osm_id, w.source + %s, w.target + %s,
                       COALESCE(c.tag_value, 'unknown'), '', COALESCE(left(w.name, 200), ''),
                       CASE WHEN w.reverse_cost < 0 THEN 1 WHEN w.cost < 0 THEN -1 ELSE 0 END,
                       NULL, false, NULL, w.length_m, NULL, 0, 0, NULL, NULL,
                       -- class rank and midpoint as plain numbers for indexed road-class / bounding-box filters
                       CASE WHEN c.tag_value IN ('motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link') THEN 0
                            WHEN c.tag_value IN ('secondary', 'secondary_link', 'tertiary', 'tertiary_link') THEN 1
                            ELSE 2 END,
                       ST_X(ST_LineInterpolatePoint(w.geom, 0.5)), ST_Y(ST_LineInterpolatePoint(w.geom, 0.5)),
                       w.geom
                FROM {self.staging('ways')} w
                LEFT JOIN {STAGING_SCHEMA}.configuration c ON c.tag_id = w.tag_id""",
            [off, corridor.id, off, off],
        )
        self.log(f"  loaded {cur.rowcount} edges from staging")

    def apply_tags(self, cur, corridor, tags):
        cur.execute(
            """CREATE TEMP TABLE tmp_way_tags (osm_id bigint PRIMARY KEY, ref text, is_bridge boolean,
                   bridge_name text, maxweight_t double precision, maxspeed_kmh double precision) ON COMMIT DROP"""
        )
        cur.executemany(
            "INSERT INTO tmp_way_tags VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(t.osm_id, t.ref, t.is_bridge, t.bridge_name, t.maxweight_t, t.maxspeed_kmh) for t in tags],
        )
        cur.execute(
            f"""UPDATE {EDGE} e SET ref = left(t.ref, 64), is_bridge = t.is_bridge,
                       maxweight_t = t.maxweight_t, maxspeed_kmh = t.maxspeed_kmh
                FROM tmp_way_tags t WHERE e.corridor_id = %s AND e.osm_id = t.osm_id""",
            [corridor.id],
        )

    def prune_islands(self, cur, corridor, clip=None):
        """Keep the largest connected piece and drop the rest.

        Islands either touch the clip edge (roads whose connection lies outside the downloaded area: an artifact
        of clipping) or sit inside it (genuine gaps in the OSM data). Only interior islands count against
        connectivity_share, which is what the Phase 1 gate checks.
        """
        edges_sql = f"SELECT id, source, target, length_m AS cost, length_m AS reverse_cost FROM {EDGE} WHERE corridor_id = {int(corridor.id)}"
        cur.execute(
            f"""CREATE TEMP TABLE tmp_components ON COMMIT DROP AS
                SELECT node, component FROM pgr_connectedComponents(%s)""",
            [edges_sql],
        )
        cur.execute(
            f"""SELECT c.component, count(*), sum(e.length_m) FROM {EDGE} e
                JOIN tmp_components c ON c.node = e.source WHERE e.corridor_id = %s
                GROUP BY c.component ORDER BY sum(e.length_m) DESC""",
            [corridor.id],
        )
        rows = cur.fetchall()
        if not rows:
            raise PipelineError("The imported network is empty")
        total = sum(r[2] for r in rows)
        main_component, _, main_length = rows[0]
        edge_island_m = 0.0
        if clip is not None and len(rows) > 1:
            cur.execute(
                f"""SELECT COALESCE(sum(len), 0) FROM (
                        SELECT c.component, sum(e.length_m) AS len,
                               min(ST_Distance(e.geom::geography, ST_Boundary(ST_GeomFromText(%s, 4326))::geography)) AS d
                        FROM {EDGE} e JOIN tmp_components c ON c.node = e.source
                        WHERE e.corridor_id = %s AND c.component <> %s GROUP BY c.component) i
                    WHERE i.d < %s""",
                [clip.wkt, corridor.id, main_component, CLIP_EDGE_M],
            )
            edge_island_m = float(cur.fetchone()[0])
        interior_island_m = total - main_length - edge_island_m
        cur.execute(
            f"""DELETE FROM {EDGE} e USING tmp_components c
                WHERE e.corridor_id = %s AND c.node = e.source AND c.component <> %s""",
            [corridor.id, main_component],
        )
        dropped_edges = cur.rowcount
        # Two NOT EXISTS (one per indexed column) instead of one with OR, which can't use the indexes.
        cur.execute(
            f"""DELETE FROM {VERTEX} v WHERE v.corridor_id = %s
                  AND NOT EXISTS (SELECT 1 FROM {EDGE} e WHERE e.source = v.id)
                  AND NOT EXISTS (SELECT 1 FROM {EDGE} e WHERE e.target = v.id)""",
            [corridor.id],
        )
        connectivity = main_length / (main_length + interior_island_m)
        self.stats.update(
            components=len(rows),
            imported_length_km=round(total / 1000, 1),
            main_component_share=round(main_length / total, 4),
            connectivity_share=round(connectivity, 4),
            dropped_island_edges=dropped_edges,
            clip_edge_island_km=round(edge_island_m / 1000, 1),
            interior_island_km=round(interior_island_m / 1000, 1),
        )
        self.log(f"  components: {len(rows)}; main holds {main_length / total:.1%} of {total / 1000:.0f} km; "
                 f"connectivity {connectivity:.2%} (interior islands {interior_island_m / 1000:.1f} km, "
                 f"clip-edge islands {edge_island_m / 1000:.1f} km); dropped {dropped_edges} island edges")

    def compute_bendiness(self, cur, corridor):
        """Total heading change per km along each edge, measured in Web Mercator (which preserves angles).

        Unlike length / straight-line distance, this still sees hairpins when junctions split a road into short
        pieces. Edges under 100 m are skipped because one bend dominates them.
        """
        cur.execute(f"UPDATE {EDGE} SET turn_deg_per_km = NULL WHERE corridor_id = %s", [corridor.id])
        cur.execute(
            f"""WITH pts AS (
                    SELECT e.id, dp.path[1] AS i, dp.geom AS g
                    FROM {EDGE} e, LATERAL ST_DumpPoints(ST_Transform(e.geom, 3857)) dp
                    WHERE e.corridor_id = %s AND e.length_m >= 100),
                seg AS (SELECT id, i, ST_Azimuth(g, lead(g) OVER (PARTITION BY id ORDER BY i)) AS az FROM pts),
                turn AS (SELECT id, abs(az - lag(az) OVER (PARTITION BY id ORDER BY i)) AS d FROM seg WHERE az IS NOT NULL),
                per_edge AS (
                    SELECT id, COALESCE(sum(degrees(LEAST(d, 2 * pi() - d))), 0) AS deg FROM turn GROUP BY id)
                UPDATE {EDGE} e SET turn_deg_per_km = p.deg / (e.length_m / 1000)
                FROM per_edge p WHERE e.id = p.id""",
            [corridor.id],
        )

    def build_bridges(self, cur, corridor):
        cur.execute(
            f"""INSERT INTO {BRIDGE} (corridor_id, osm_id, name, ref, load_limit_t, health, last_inspected, length_m, geom)
                SELECT %s, e.osm_id,
                       left(COALESCE(NULLIF(max(t.bridge_name), ''), NULLIF(max(e.name), ''), ''), 200),
                       left(COALESCE(max(e.ref), ''), 64), max(e.maxweight_t), 'UNKNOWN', NULL, sum(e.length_m),
                       ST_Multi(ST_LineMerge(ST_Collect(e.geom)))
                FROM {EDGE} e LEFT JOIN tmp_way_tags t ON t.osm_id = e.osm_id
                WHERE e.corridor_id = %s AND e.is_bridge
                GROUP BY e.osm_id
                ON CONFLICT (corridor_id, osm_id) DO UPDATE SET
                    name = EXCLUDED.name, ref = EXCLUDED.ref, length_m = EXCLUDED.length_m, geom = EXCLUDED.geom,
                    load_limit_t = COALESCE({BRIDGE}.load_limit_t, EXCLUDED.load_limit_t)""",
            [corridor.id, corridor.id],
        )
        # Bridges gone from OSM are removed unless someone has recorded an inspection on them.
        cur.execute(
            f"""DELETE FROM {BRIDGE} b WHERE b.corridor_id = %s AND b.health = 'UNKNOWN' AND b.last_inspected IS NULL
                AND NOT EXISTS (SELECT 1 FROM {EDGE} e WHERE e.corridor_id = b.corridor_id AND e.is_bridge AND e.osm_id = b.osm_id)""",
            [corridor.id],
        )
        cur.execute(
            f"""UPDATE {EDGE} e SET bridge_id = b.id FROM {BRIDGE} b
                WHERE e.corridor_id = %s AND b.corridor_id = e.corridor_id AND e.is_bridge AND b.osm_id = e.osm_id""",
            [corridor.id],
        )

    # ------------------------------------------------------------------ sections
    def snap_to_route(self, cur, corridor, landmark, ref) -> tuple[int, float]:
        point = "ST_SetSRID(ST_MakePoint(%s, %s), 4326)"
        # Candidates first (ends of edges carrying the ref), then nearest: avoids a per-vertex OR-EXISTS scan.
        cur.execute(
            f"""WITH cand AS (
                    SELECT source AS id FROM {EDGE} WHERE corridor_id = %s AND ';' || ref || ';' LIKE %s
                    UNION SELECT target FROM {EDGE} WHERE corridor_id = %s AND ';' || ref || ';' LIKE %s)
                SELECT v.id, ST_Distance(v.geom::geography, {point}::geography)
                FROM {VERTEX} v JOIN cand ON cand.id = v.id
                ORDER BY v.geom <-> {point} LIMIT 1""",
            [corridor.id, ref_like(ref), corridor.id, ref_like(ref), landmark.lon, landmark.lat, landmark.lon, landmark.lat],
        )
        row = cur.fetchone()
        if not row or row[1] > SNAP_TOLERANCE_M:
            where = f"{row[1] / 1000:.1f} km away" if row else "none at all"
            raise PipelineError(f"Landmark {landmark.name!r}: nearest {ref} vertex is {where}. Fix its coordinates in {self.spec.path.name}.")
        return row[0], row[1]

    def route_edges(self, cur, corridor, source, target, ref) -> list[int]:
        """Shortest path by distance that strongly prefers edges carrying `ref`."""
        weight = f"length_m * (CASE WHEN ';' || ref || ';' LIKE '{ref_like(ref)}' THEN 1 ELSE {OFF_ROUTE_PENALTY} END)"
        edges_sql = (
            f"SELECT id, source, target, CASE WHEN cost_s < 0 THEN -1 ELSE {weight} END AS cost, "
            f"CASE WHEN reverse_cost_s < 0 THEN -1 ELSE {weight} END AS reverse_cost "
            f"FROM {EDGE} WHERE corridor_id = {int(corridor.id)}"
        )
        cur.execute(
            "SELECT edge FROM pgr_dijkstra(%s, %s::bigint, %s::bigint, directed := true) WHERE edge <> -1 ORDER BY seq",
            [edges_sql, source, target],
        )
        return [r[0] for r in cur.fetchall()]

    def build_sections(self, cur, corridor):
        cur.execute(f"UPDATE {EDGE} SET section_id = NULL WHERE corridor_id = %s", [corridor.id])
        kept, snaps = [], []
        for route in self.spec.routes:
            chainage = 0.0
            vertices = []
            for lm in route.landmarks:
                vid, dist = self.snap_to_route(cur, corridor, lm, route.ref)
                vertices.append(vid)
                snaps.append({"route": route.key, "landmark": lm.name, "snap_m": round(dist)})
            for i, (a, b) in enumerate(zip(route.landmarks, route.landmarks[1:]), start=1):
                path = self.route_edges(cur, corridor, vertices[i - 1], vertices[i], route.ref)
                if not path:
                    raise PipelineError(f"No path between {a.name} and {b.name} on {route.key}")
                cur.execute(
                    f"""SELECT ST_AsText(ST_Multi(ST_SimplifyPreserveTopology(ST_LineMerge(ST_Collect(geom)), 0.00005))),
                               sum(length_m) FROM {EDGE} WHERE id = ANY(%s)""",
                    [path],
                )
                wkt, length_m = cur.fetchone()
                slug = f"{route.key}-s{i:02d}"
                section, _ = CorridorSection.objects.update_or_create(
                    corridor=corridor,
                    slug=slug,
                    defaults=dict(
                        name=f"{a.name} – {b.name}",
                        route=route.key,
                        route_ref=route.ref,
                        role=route.role,
                        seq=i,
                        chainage_from_km=round(chainage, 2),
                        chainage_to_km=round(chainage + length_m / 1000, 2),
                        length_km=round(length_m / 1000, 2),
                        geom=GEOSGeometry(wkt, srid=4326),
                    ),
                )
                chainage += length_m / 1000
                kept.append(slug)
                # Stretches shared with an earlier (main) route stay with that route's section.
                cur.execute(
                    f"UPDATE {EDGE} SET section_id = %s WHERE id = ANY(%s) AND section_id IS NULL",
                    [section.id, path],
                )
        CorridorSection.objects.filter(corridor=corridor).exclude(slug__in=kept).delete()
        self.stats["landmark_snaps"] = snaps

    # ------------------------------------------------------------------ stats
    def collect_stats(self, cur, corridor):
        cur.execute(
            f"""SELECT count(*), sum(length_m) / 1000, count(*) FILTER (WHERE section_id IS NOT NULL),
                       count(*) FILTER (WHERE is_bridge), count(*) FILTER (WHERE oneway <> 0),
                       count(*) FILTER (WHERE slope_pct IS NOT NULL)
                FROM {EDGE} WHERE corridor_id = %s""",
            [corridor.id],
        )
        edges, km, in_sections, bridge_edges, oneway, with_slope = cur.fetchone()
        cur.execute(f"SELECT count(*) FROM {VERTEX} WHERE corridor_id = %s", [corridor.id])
        vertices = cur.fetchone()[0]
        cur.execute(
            f"""SELECT r.ref, round((sum(e.length_m) / 1000)::numeric, 1)
                FROM {EDGE} e CROSS JOIN LATERAL unnest(string_to_array(e.ref, ';')) AS r(ref)
                WHERE e.corridor_id = %s AND e.ref <> '' GROUP BY r.ref ORDER BY 2 DESC LIMIT 15""",
            [corridor.id],
        )
        refs = {ref: float(km_) for ref, km_ in cur.fetchall()}
        self.stats.update(
            edges=edges, vertices=vertices, total_length_km=round(float(km), 1), edges_in_sections=in_sections,
            bridge_edges=bridge_edges, oneway_edges=oneway, edges_with_slope=with_slope,
            sections=CorridorSection.objects.filter(corridor=corridor).count(),
            bridges=Bridge.objects.filter(corridor=corridor).count(), ref_km=refs,
        )
