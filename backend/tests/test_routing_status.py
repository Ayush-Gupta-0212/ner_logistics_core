"""Phase 2 gate: status events, status-aware routing, vehicle rules, isolation, API and realtime publish."""

from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import connection
from django.utils import timezone
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from apps.accounts.models import User
from apps.core.realtime import CONTROL_TOWER_GROUP
from apps.gis_network.models import CorridorSection, RoadEdge, RoadStatus, SectionStatus, StatusEvent
from apps.gis_network.graph_engine import graph_for
from apps.gis_network.routing import VEHICLES, edges_sql, nearest_vertex, plan_route, shortest_path
from apps.gis_network.services import apply_status_event, reset_scenario_events

from .conftest import build_grid, needs_osm2pgrouting

A, C = (90.0, 25.0), (90.04, 25.0)
CONTROL = StatusEvent.Source.CONTROL_ROOM


def section(corridor, slug):
    return CorridorSection.objects.select_related("corridor").get(corridor=corridor, slug=slug)


@needs_osm2pgrouting
def test_blocking_reroutes_and_clearing_restores(mini):
    base = plan_route(mini, A, C, vehicle="TRUCK_7T")
    assert base.status == "OK" and set(base.routes[0].refs) == {"NH99"}

    bridge_section = section(mini, "nh99-s02")
    apply_status_event(bridge_section, RoadStatus.BLOCKED, source=CONTROL, reason="test")
    detour = plan_route(mini, A, C, vehicle="TRUCK_7T")
    assert detour.status == "OK"
    assert "nh99-s02" not in {s["slug"] for s in detour.routes[0].segments}
    assert set(detour.routes[0].refs) == {"NH98"}

    apply_status_event(bridge_section, RoadStatus.OPEN, source=CONTROL)
    assert plan_route(mini, A, C, vehicle="TRUCK_7T").routes[0].edge_ids == base.routes[0].edge_ids


@needs_osm2pgrouting
def test_blocking_every_path_isolates_with_staging_point(mini):
    for slug in ("nh99-s01", "nh99-s02", "nh98-s01"):
        apply_status_event(section(mini, slug), RoadStatus.BLOCKED, source=CONTROL)
    plan = plan_route(mini, A, C)
    assert plan.status == "ISOLATED"
    assert plan.routes == []
    assert plan.staging_point and plan.staging_point["km_from_destination"] > 0
    assert len(plan.blocked_sections) == 3


@needs_osm2pgrouting
def test_heavy_truck_avoids_weak_bridge_light_truck_uses_it(mini):
    bridge_edge = RoadEdge.objects.get(corridor=mini, osm_id=102)  # 10 t limit in the fixture
    light = plan_route(mini, A, C, vehicle="TRUCK_7T")
    heavy = plan_route(mini, A, C, vehicle="TRUCK_16T")
    assert bridge_edge.id in light.routes[0].edge_ids
    assert bridge_edge.id not in heavy.routes[0].edge_ids
    assert set(heavy.routes[0].refs) == {"NH98"}


@needs_osm2pgrouting
def test_restriction_slows_and_weight_limit_excludes(mini):
    base = plan_route(mini, A, C, vehicle="CAR").routes[0]
    s1 = section(mini, "nh99-s01")
    apply_status_event(s1, RoadStatus.RESTRICTED, source=CONTROL, one_lane=True, reason="slip")
    slowed = plan_route(mini, A, C, vehicle="CAR").routes[0]
    assert slowed.eta_min > base.eta_min
    assert any("one-lane" in w for w in slowed.warnings)

    apply_status_event(s1, RoadStatus.RESTRICTED, source=CONTROL, max_weight_t=5)
    car = plan_route(mini, A, C, vehicle="CAR").routes[0]
    truck = plan_route(mini, A, C, vehicle="TRUCK_7T").routes[0]
    assert "nh99-s01" in {s["slug"] for s in car.segments}
    assert "nh99-s01" not in {s["slug"] for s in truck.segments}


@needs_osm2pgrouting
def test_late_older_event_does_not_override_newer_status(mini):
    s = section(mini, "nh99-s02")
    now = timezone.now()
    apply_status_event(s, RoadStatus.BLOCKED, source=StatusEvent.Source.FIELD, captured_at=now)
    _, changed = apply_status_event(s, RoadStatus.OPEN, source=StatusEvent.Source.FIELD, captured_at=now - timedelta(hours=2))
    assert changed is False
    assert SectionStatus.objects.get(section=s).status == RoadStatus.BLOCKED
    assert StatusEvent.objects.filter(section=s).count() == 2

    _, changed = apply_status_event(s, RoadStatus.OPEN, source=StatusEvent.Source.FIELD, captured_at=now + timedelta(minutes=1))
    assert changed is True
    assert SectionStatus.objects.get(section=s).status == RoadStatus.OPEN


@needs_osm2pgrouting
def test_scenario_reset_removes_only_its_events(mini):
    s1, s2 = section(mini, "nh99-s01"), section(mini, "nh99-s02")
    apply_status_event(s1, RoadStatus.BLOCKED, source=CONTROL)
    apply_status_event(s2, RoadStatus.BLOCKED, source=StatusEvent.Source.SCENARIO, scenario="demo")
    assert reset_scenario_events("demo") == 1
    assert SectionStatus.objects.get(section=s1).status == RoadStatus.BLOCKED
    assert not SectionStatus.objects.filter(section=s2).exists()


@needs_osm2pgrouting
def test_api_status_change_needs_control_room_and_publishes(mini, client):
    s = section(mini, "nh99-s02")
    url = f"/api/network/sections/{s.id}/status/"
    assert client.post(url, {"status": "BLOCKED"}, content_type="application/json").status_code in (401, 403)

    officer = User.objects.create_user("officer", password="x", role=User.Role.FIELD_OFFICER)
    client.force_login(officer)
    assert client.post(url, {"status": "BLOCKED"}, content_type="application/json").status_code == 403

    layer = get_channel_layer()
    channel = async_to_sync(layer.new_channel)()
    async_to_sync(layer.group_add)(CONTROL_TOWER_GROUP, channel)

    admin = User.objects.create_user("controller", password="x", role=User.Role.CONTROL_ROOM_ADMIN)
    client.force_login(admin)
    resp = client.post(url, {"status": "BLOCKED", "reason": "landslide"}, content_type="application/json")
    assert resp.status_code == 200 and resp.json()["changed"] is True
    message = async_to_sync(layer.receive)(channel)["message"]
    assert message["type"] == "section.status_changed"
    assert message["payload"]["section_id"] == s.id and message["payload"]["status"] == "BLOCKED"
    assert message["seq"] > 0

    fc = client.get("/api/network/sections/?corridor=mini").json()
    status_by_slug = {f["properties"]["slug"]: f["properties"]["status"] for f in fc["features"]}
    assert status_by_slug["nh99-s02"] == "BLOCKED"
    assert fc["seq"] >= message["seq"]

    route = client.get("/api/routes/?corridor=mini&from=90,25&to=90.04,25&vehicle=TRUCK_7T&alternatives=2").json()
    assert route["status"] == "OK" and route["routes"][0]["refs"] == {"NH98": pytest.approx(6.0, abs=0.2)}
    assert route["routes"][0]["geometry"]["type"] in ("LineString", "MultiLineString")


# ---------------------------------------------------------------- property-based: never route through a block


@pytest.fixture
def grid(transactional_db):
    return build_grid()


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(blocked=st.sets(st.integers(min_value=0, max_value=5)))
def test_route_never_uses_a_blocked_section(grid, blocked):
    StatusEvent.objects.all().delete()
    SectionStatus.objects.all().delete()
    sections = list(CorridorSection.objects.filter(corridor=grid).order_by("seq"))
    blocked_ids = {sections[i].id for i in blocked}
    for i in blocked:
        apply_status_event(sections[i], RoadStatus.BLOCKED, source=CONTROL)

    origin, destination = (90.0, 25.0), (90.05, 25.05)
    plan = plan_route(grid, origin, destination, vehicle="CAR", alternatives=2)
    if plan.status == "OK":
        for route in plan.routes:
            used = set(RoadEdge.objects.filter(id__in=route.edge_ids).values_list("section_id", flat=True))
            assert not used & blocked_ids
    elif plan.status == "ISOLATED":
        o = nearest_vertex(grid.id, *origin, max_m=5000, blocked_section_ids=blocked_ids)
        d = nearest_vertex(grid.id, *destination, max_m=5000)
        assert shortest_path(grid.id, o[0], d[0], blocked_section_ids=blocked_ids) is None
    else:
        assert plan.status == "NOT_FOUND" and blocked  # only when every road at the origin is closed

@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    statuses=st.dictionaries(st.integers(min_value=0, max_value=5), st.sampled_from(["BLOCKED", "SLOW", "ONE_LANE", "MAX_5T"])),
    vehicle=st.sampled_from(["CAR", "TRUCK_16T"]),
)
def test_engine_matches_pgrouting(grid, statuses, vehicle):
    """The in-memory engine finds routes exactly as fast as pgRouting's Dijkstra under the same rules."""
    StatusEvent.objects.all().delete()
    SectionStatus.objects.all().delete()
    sections = list(CorridorSection.objects.filter(corridor=grid).order_by("seq"))
    for i, kind in statuses.items():
        status = RoadStatus.BLOCKED if kind == "BLOCKED" else RoadStatus.RESTRICTED
        apply_status_event(sections[i], status, source=CONTROL, one_lane=kind == "ONE_LANE",
                           max_weight_t=5 if kind == "MAX_5T" else None)

    origin, destination = (90.0, 25.0), (90.05, 25.05)
    weight = VEHICLES[vehicle]["weight_t"]
    plan = plan_route(grid, origin, destination, vehicle=vehicle)
    g = graph_for(grid)
    ov = g.overlay(weight)
    o, d = g.nearest(*origin, 5000, g.open_nodes(ov)), g.nearest(*destination, 5000)
    if not o:
        assert plan.status == "NOT_FOUND"
        return
    with connection.cursor() as cur:
        cur.execute(
            "SELECT agg_cost FROM pgr_dijkstra(%s, %s::bigint, %s::bigint, directed := true) WHERE edge = -1",
            [edges_sql(grid.id, weight_t=weight), int(g.node_ids[o[0]]), int(g.node_ids[d[0]])],
        )
        row = cur.fetchone()
    if row is None:
        assert plan.status == "ISOLATED"
    else:
        assert plan.status == "OK"
        assert plan.routes[0].eta_min == pytest.approx(row[0] / 60, abs=0.051)
