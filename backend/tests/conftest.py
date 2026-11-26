from pathlib import Path

import pytest
from django.contrib.gis.geos import LineString, MultiLineString, Point
from django.utils import timezone

from apps.gis_network.models import Corridor, CorridorSection, RoadEdge, RoadVertex
from apps.gis_network.network_build.builder import NetworkBuilder
from apps.gis_network.network_build.spec import load_spec
from apps.gis_network.network_build.tools import PipelineError, pg_tool

FIXTURES = Path(__file__).parent / "fixtures"


def has_osm2pgrouting() -> bool:
    try:
        pg_tool("osm2pgrouting")
        return True
    except PipelineError:
        return False


needs_osm2pgrouting = pytest.mark.skipif(not has_osm2pgrouting(), reason="osm2pgrouting is not installed")


def build_mini():
    """The tiny fixture network through the real pipeline (see fixtures/mini.osm for the layout)."""
    spec = load_spec(FIXTURES / "mini_corridor.json")
    return NetworkBuilder(spec, with_dem=False, osm_file=FIXTURES / "mini.osm", log=lambda *a: None).build()


@pytest.fixture
def mini(transactional_db):
    return build_mini()


def build_grid(n: int = 6, n_sections: int = 6) -> Corridor:
    """An n x n grid of 1 km roads written straight to the tables; every edge belongs to one of n_sections."""
    corridor = Corridor.objects.create(slug="grid", name="Grid", built_at=timezone.now(), build_info={})
    off = corridor.id_offset
    sections = [
        CorridorSection.objects.create(
            corridor=corridor, slug=f"g-s{i:02d}", name=f"Grid {i}", route="g", route_ref="G1", role="MAIN", seq=i,
            chainage_from_km=i, chainage_to_km=i + 1, length_km=1,
            geom=MultiLineString(LineString((90, 25), (90.01, 25)), srid=4326),
        )
        for i in range(n_sections)
    ]

    def vid(i, j):
        return off + i * n + j

    def xy(i, j):
        return (90 + j * 0.01, 25 + i * 0.01)

    RoadVertex.objects.bulk_create(
        RoadVertex(id=vid(i, j), corridor=corridor, geom=Point(*xy(i, j), srid=4326)) for i in range(n) for j in range(n)
    )
    edges, eid = [], off
    for i in range(n):
        for j in range(n):
            for di, dj, horizontal in ((0, 1, 1), (1, 0, 0)):
                if i + di >= n or j + dj >= n:
                    continue
                eid += 1
                (x1, y1), (x2, y2) = xy(i, j), xy(i + di, j + dj)
                edges.append(RoadEdge(
                    id=eid, corridor=corridor, osm_id=eid, source=vid(i, j), target=vid(i + di, j + dj),
                    highway="primary", ref="G1", length_m=1000, cost_s=100 + (i * 7 + j * 3) % 11, reverse_cost_s=100,
                    section=sections[(i * 7 + j * 3 + horizontal * 5) % n_sections],
                    road_rank=0, mid_lon=(x1 + x2) / 2, mid_lat=(y1 + y2) / 2,
                    geom=LineString((x1, y1), (x2, y2), srid=4326),
                ))
    RoadEdge.objects.bulk_create(edges)
    return corridor
