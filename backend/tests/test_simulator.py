"""Phase 4 gate: the simulator reroutes exactly the affected trucks, holds when cut off, and handles dead zones."""

import pytest
from django.utils import timezone

from apps.gis_network.models import CorridorSection, RoadEdge, RoadStatus, StatusEvent
from apps.gis_network.services import apply_status_event
from apps.telemetry.models import Trip
from apps.telemetry.simulator import Simulator

from .conftest import needs_osm2pgrouting

A, B, C, D = [90.0, 25.0], [90.02, 25.0], [90.04, 25.0], [90.02, 25.02]


def fleet(**overrides):
    trips = [
        {"corridor": "mini", "label": "LIGHT-AC", "vehicle": "TRUCK_7T", "cargo": "Rice", "tonnes": 6, "from_point": A, "to_point": C},
        {"corridor": "mini", "label": "HEAVY-AC", "vehicle": "TRUCK_16T", "cargo": "Fuel", "tonnes": 15, "from_point": A, "to_point": C},
        {"corridor": "mini", "label": "LIGHT-CA", "vehicle": "TRUCK_7T", "cargo": "Medicine", "tonnes": 3, "from_point": C, "to_point": A},
    ]
    return {"scenario": "test", "speed": 1, "start_time": timezone.now().isoformat(), "trips": trips, **overrides}


@pytest.fixture
def sim(mini):
    s = Simulator(log_fn=lambda *a: None)
    s.events = []
    s.publish = lambda event_type, payload: s.events.append((event_type, payload))
    return s


def trip(sim, label):
    return next(t for t in sim.trips.values() if t.trip.label == label)


@needs_osm2pgrouting
def test_block_reroutes_only_affected_trucks(sim, mini):
    sim.load(fleet())
    light, heavy, back = trip(sim, "LIGHT-AC"), trip(sim, "HEAVY-AC"), trip(sim, "LIGHT-CA")
    bridge_edge = RoadEdge.objects.get(corridor=mini, osm_id=102).id
    assert bridge_edge in [l.edge_id for l in light.legs]       # 7 t crosses the 10 t bridge
    assert bridge_edge not in [l.edge_id for l in heavy.legs]   # 16 t already avoids it
    sim.advance(5)  # a few seconds in: everyone still on their first road

    bridge_section = CorridorSection.objects.get(corridor=mini, slug="nh99-s02")
    apply_status_event(bridge_section, RoadStatus.BLOCKED, source=StatusEvent.Source.CONTROL_ROOM)
    sim.check_status()

    rerouted = {p["label"] for t, p in sim.events if t == "trip.rerouted"}
    assert rerouted == {"LIGHT-AC", "LIGHT-CA"}
    assert bridge_edge not in [l.edge_id for l in light.legs[1:]]
    assert heavy.state == Trip.State.EN_ROUTE
    assert Trip.objects.get(pk=light.trip.pk).reroutes == 1
    assert any(t == "alert.raised" and "Rerouted 2 truck(s)" in p["text"] for t, p in sim.events)


@needs_osm2pgrouting
def test_reopened_road_brings_detoured_trucks_back(sim, mini):
    sim.load(fleet())
    light, heavy = trip(sim, "LIGHT-AC"), trip(sim, "HEAVY-AC")
    bridge_edge = RoadEdge.objects.get(corridor=mini, osm_id=102).id
    sim.advance(5)
    bridge_section = CorridorSection.objects.get(corridor=mini, slug="nh99-s02")
    apply_status_event(bridge_section, RoadStatus.BLOCKED, source=StatusEvent.Source.CONTROL_ROOM)
    sim.check_status()
    detour = next(p for t, p in sim.events if t == "trip.rerouted" and p["label"] == "LIGHT-AC")
    assert detour["kind"] == "detour" and detour["reason"] == bridge_section.name
    assert bridge_edge not in [l.edge_id for l in light.legs]

    sim.events.clear()
    apply_status_event(bridge_section, RoadStatus.OPEN, source=StatusEvent.Source.CONTROL_ROOM)
    sim.check_status()
    back = next(p for t, p in sim.events if t == "trip.rerouted" and p["label"] == "LIGHT-AC")
    assert back["kind"] == "faster" and back["delta_min"] < 0 and back["reason"] == bridge_section.name
    assert bridge_edge in [l.edge_id for l in light.legs]
    assert not any(t == "trip.rerouted" and p["label"] == "HEAVY-AC" for t, p in sim.events)  # 16 t: bridge still too weak
    assert heavy.state == Trip.State.EN_ROUTE
    assert any(t == "alert.raised" and "onto reopened roads" in p["text"] for t, p in sim.events)


@needs_osm2pgrouting
def test_cut_off_truck_holds_then_resumes(sim, mini):
    sim.load(fleet())
    sim.advance(5)
    sections = {s.slug: s for s in CorridorSection.objects.filter(corridor=mini)}
    for slug in ("nh99-s02", "nh98-s01"):
        apply_status_event(sections[slug], RoadStatus.BLOCKED, source=StatusEvent.Source.CONTROL_ROOM)
    sim.check_status()
    light = trip(sim, "LIGHT-AC")
    assert light.state == Trip.State.HOLDING
    assert any(t == "trip.stranded" and p["label"] == "LIGHT-AC" for t, p in sim.events)

    apply_status_event(sections["nh98-s01"], RoadStatus.OPEN, source=StatusEvent.Source.CONTROL_ROOM)
    sim.check_status()
    assert light.state == Trip.State.REROUTED
    resumed = [p for t, p in sim.events if t == "trip.rerouted" and p["label"] == "LIGHT-AC"]
    assert resumed[-1]["kind"] == "resumed"


@needs_osm2pgrouting
def test_truck_inside_closed_section_backs_out_to_its_entry(sim, mini):
    sim.load(fleet())
    heavy = trip(sim, "HEAVY-AC")  # 16 t: A -> D -> C on NH98 (one section, two road segments)
    sim.advance(320)  # past D, on the second segment of the NH98 section
    assert heavy.leg_idx == 1
    entry_node = heavy.legs[0].node  # A, where it entered the section
    nh98 = CorridorSection.objects.get(corridor=mini, slug="nh98-s01")
    apply_status_event(nh98, RoadStatus.BLOCKED, source=StatusEvent.Source.CONTROL_ROOM)
    sim.check_status()
    # Its only other road crosses the 10 t bridge, so it backs out to A and holds there.
    assert heavy.state == Trip.State.HOLDING
    assert len(heavy.legs) == 2 and heavy.legs[-1].next_node == entry_node


@needs_osm2pgrouting
def test_dead_zone_hides_position_then_flushes(sim, mini):
    zone = [[90.005, 24.99], [90.03, 24.99], [90.03, 25.01], [90.005, 25.01]]  # over the A-B-C road
    sim.load(fleet(dead_zones=[{"name": "test gap", "polygon": zone}]))
    light = trip(sim, "LIGHT-AC")
    sim.advance(5)
    assert sim.fix_for(light)["online"] is True
    while sim.fix_for(light)["online"]:  # drive into the zone
        sim.advance(10)
    inside = sim.fix_for(light)
    assert inside["dead_zone"] == "test gap" and inside["last_fix"] is not None
    for _ in range(200):  # and out again
        sim.advance(10)
        out = sim.fix_for(light)
        if out["online"]:
            break
    assert out["online"] and out["flushed"] > 0


@needs_osm2pgrouting
def test_reload_gives_identical_start(sim, mini):
    sim.load(fleet())
    first = sorted((t.trip.label, round(t.remaining_secs())) for t in sim.trips.values())
    sim.advance(120)
    sim.load(fleet())
    assert sorted((t.trip.label, round(t.remaining_secs())) for t in sim.trips.values()) == first
    assert Trip.objects.filter(scenario="test").count() == 3
