"""Phase 1: the network pipeline (tag parsing, osm2pgrouting import, islands, bridges, sections, rebuilds)."""

import re
from pathlib import Path

import pytest

from apps.gis_network.models import Bridge, CorridorSection, RoadEdge
from apps.gis_network.network_build.builder import NetworkBuilder
from apps.gis_network.network_build.osm_tags import parse_maxspeed, parse_maxweight
from apps.gis_network.network_build.spec import load_spec, normalize_ref, overpass_ref_regex
from apps.gis_network.network_build.tools import PipelineError, pg_tool
from apps.gis_network.routing import nearest_vertex, shortest_path

FIXTURES = Path(__file__).parent / "fixtures"


def _has_osm2pgrouting():
    try:
        pg_tool("osm2pgrouting")
        return True
    except PipelineError:
        return False


needs_osm2pgrouting = pytest.mark.skipif(not _has_osm2pgrouting(), reason="osm2pgrouting is not installed")


# ---------------------------------------------------------------- unit tests


def test_normalize_ref_handles_spaces_case_and_lists():
    assert normalize_ref("NH 717A; nh10") == "NH717A;NH10"
    assert normalize_ref("") == ""


@pytest.mark.parametrize(
    "value, tonnes", [("10", 10), ("10 t", 10), ("18T", 18), ("7.5 tonnes", 7.5), ("5 st", None), ("", None), (None, None)]
)
def test_parse_maxweight(value, tonnes):
    assert parse_maxweight(value) == tonnes


def test_parse_maxspeed():
    assert parse_maxspeed("40 km/h") == 40
    assert parse_maxspeed("30 mph") == pytest.approx(48.3)
    assert parse_maxspeed("walk") is None


def test_overpass_ref_regex_matches_osm_spellings_only():
    rx = re.compile(overpass_ref_regex(["NH10", "NH717A"]))
    for ok in ("NH10", "NH 10", "NH31;NH10", "NH 717A", "NH10; NH31"):
        assert rx.search(ok), ok
    for bad in ("NH100", "NH110", "SH10", "NH717"):
        assert not rx.search(bad), bad


# ---------------------------------------------------------------- pipeline integration


def _build():
    spec = load_spec(FIXTURES / "mini_corridor.json")
    return NetworkBuilder(spec, with_dem=False, osm_file=FIXTURES / "mini.osm", log=lambda *a: None).build()


@needs_osm2pgrouting
@pytest.mark.django_db(transaction=True)
def test_mini_corridor_build_routing_and_rebuild():
    corridor = _build()
    edges = RoadEdge.objects.filter(corridor=corridor)

    # osm2pgrouting splits way 103 at D; the island way 105 is dropped.
    assert sorted(edges.values_list("osm_id", flat=True)) == [101, 102, 103, 103, 104]
    assert corridor.build_info["dropped_island_edges"] == 1
    assert corridor.build_info["connectivity_share"] < 1

    # Tags osm2pgrouting drops come back from the .osm file.
    bridge_edge = edges.get(osm_id=102)
    assert (bridge_edge.ref, bridge_edge.is_bridge, bridge_edge.maxweight_t) == ("NH99", True, 10)
    bridge = Bridge.objects.get(corridor=corridor, osm_id=102)
    assert (bridge.name, bridge.load_limit_t) == ("Test Bridge", 10)
    assert bridge_edge.bridge_id == bridge.id

    oneway = edges.get(osm_id=104)
    assert oneway.oneway == 1 and oneway.cost_s > 0 and oneway.reverse_cost_s == -1

    sections = {s.slug: s for s in CorridorSection.objects.filter(corridor=corridor)}
    assert set(sections) == {"nh99-s01", "nh99-s02", "nh98-s01"}
    assert list(edges.filter(section=sections["nh99-s02"]).values_list("osm_id", flat=True)) == [102]
    assert sections["nh99-s02"].chainage_from_km == pytest.approx(2.0, abs=0.1)
    assert sections["nh98-s01"].length_km == pytest.approx(6.0, abs=0.2)

    a = nearest_vertex(corridor.id, 90.0, 25.0)[0]
    c = nearest_vertex(corridor.id, 90.04, 25.0)[0]
    d = nearest_vertex(corridor.id, 90.02, 25.02)[0]
    b = nearest_vertex(corridor.id, 90.02, 25.0)[0]
    route = shortest_path(corridor.id, a, c)
    assert route.ref_share("NH99") == pytest.approx(1.0)
    assert route.length_km == pytest.approx(4.04, abs=0.05)

    # Closing the bridge section sends traffic over NH98.
    detour = shortest_path(corridor.id, a, c, blocked_section_ids=[sections["nh99-s02"].id])
    assert detour.ref_share("NH98") == pytest.approx(1.0)
    assert bridge_edge.id not in detour.edge_ids

    # The one-way can't be driven backwards: D -> B goes round by A.
    back = shortest_path(corridor.id, d, b)
    assert oneway.id not in back.edge_ids

    # Rebuild: same edges, same section ids, and inspection data on bridges survives.
    Bridge.objects.filter(pk=bridge.pk).update(health=Bridge.Health.WATCH, load_limit_t=8)
    edge_ids = sorted(edges.values_list("id", flat=True))
    section_ids = {slug: s.id for slug, s in sections.items()}

    corridor = _build()
    assert sorted(RoadEdge.objects.filter(corridor=corridor).values_list("id", flat=True)) == edge_ids
    assert {s.slug: s.id for s in CorridorSection.objects.filter(corridor=corridor)} == section_ids
    bridge.refresh_from_db()
    assert (bridge.health, bridge.load_limit_t) == (Bridge.Health.WATCH, 8)
