"""Phase 7: settlements cut off from hospitals, longer trips, and isochrones, on the synthetic grid network."""

import pytest

from apps.accessibility.models import Place
from apps.accessibility.services import analyse, isochrone
from apps.gis_network.models import CorridorSection, RoadStatus, RoadVertex, StatusEvent
from apps.gis_network.services import apply_status_event

from .conftest import build_grid

CONTROL = StatusEvent.Source.CONTROL_ROOM


@pytest.fixture
def grid(transactional_db):
    corridor = build_grid()
    v = {x.id: x for x in RoadVertex.objects.filter(corridor=corridor)}
    off = corridor.id_offset

    def place(kind, name, i, j, population=0):
        vertex = v[off + i * 6 + j]
        return Place.objects.create(corridor=corridor, osm_type="node", osm_id=off + i * 6 + j, kind=kind, name=name,
                                    place_type="village" if kind == Place.Kind.SETTLEMENT else "hospital",
                                    population=population, point=vertex.geom, vertex_id=vertex.id, snap_m=0)

    place(Place.Kind.HOSPITAL, "District Hospital", 0, 0)
    place(Place.Kind.SETTLEMENT, "Far Village", 5, 5, 600)
    place(Place.Kind.SETTLEMENT, "Near Village", 0, 1, 300)
    return corridor


def statuses(summary):
    return {p["name"]: p["status"] for p in summary["places"]}


def test_everyone_reaches_a_hospital_on_the_normal_network(grid):
    a = analyse(grid)
    assert a["cut_off"]["count"] == 0 and a["longer"]["count"] == 0
    assert statuses(a)["Far Village"] == "OK" and a["hospitals"] == 1 and a["settlements"] == 2
    far = next(p for p in a["places"] if p["name"] == "Far Village")
    assert far["before_min"] == far["now_min"] > 0


def test_closing_every_road_cuts_villages_off(grid):
    for s in CorridorSection.objects.filter(corridor=grid):
        apply_status_event(s, RoadStatus.BLOCKED, source=CONTROL)
    a = analyse(grid)
    assert statuses(a) == {"District Hospital": "OK", "Far Village": "CUT_OFF", "Near Village": "CUT_OFF"}
    assert a["cut_off"]["count"] == 2 and a["cut_off"]["population"] == 900
    assert a["cut_off"]["names"][0] == "Far Village"  # most people first


def test_isochrone_shrinks_when_roads_close(grid):
    hospital = Place.objects.get(name="District Hospital")
    open_iso = isochrone(hospital, 240)
    assert open_iso["before"]["settlements"] == open_iso["now"]["settlements"] == 2
    assert open_iso["now"]["area"]["type"] in ("Polygon", "MultiPolygon")
    for s in CorridorSection.objects.filter(corridor=grid):
        apply_status_event(s, RoadStatus.BLOCKED, source=CONTROL)
    closed = isochrone(hospital, 240)
    assert closed["before"]["settlements"] == 2 and closed["now"]["settlements"] == 0 and closed["now"]["area"] is None
