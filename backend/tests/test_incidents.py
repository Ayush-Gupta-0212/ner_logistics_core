"""Phase 5 gate (backend): idempotent sync, governance (one report never closes a road), corroboration,
late-report safety, device clocks, photos, and control-room actions."""

import io
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.gis_network.models import CorridorSection, RoadStatus, SectionStatus, StatusEvent
from apps.gis_network.routing import plan_route
from apps.gis_network.services import apply_status_event
from apps.incidents import services
from apps.incidents.models import Disruption, IncidentReport

from .conftest import needs_osm2pgrouting

A, C = (90.0, 25.0), (90.04, 25.0)


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def user(name, role=User.Role.FIELD_OFFICER):
    return User.objects.create_user(name, password="x", role=role)


def client_for(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def report(section, *, captured_at=None, impact="BLOCKED", type_="LANDSLIDE", **extra):
    lon, lat = services.section_point(section)
    return {"client_uuid": str(uuid.uuid4()), "type": type_, "impact": impact, "lon": lon, "lat": lat,
            "accuracy_m": 10, "captured_at": (captured_at or timezone.now()).isoformat(), **extra}


def sync(c, *reports, device_now=None):
    body = {"reports": list(reports)}
    if device_now:
        body["device_now"] = device_now.isoformat()
    resp = c.post("/api/incidents/", body, format="json")
    assert resp.status_code == 200, resp.content
    return resp.json()["results"]


def section(corridor, slug):
    return CorridorSection.objects.select_related("corridor").get(corridor=corridor, slug=slug)


def status_of(s):
    st = SectionStatus.objects.filter(section=s).first()
    return st.status if st else RoadStatus.OPEN


@needs_osm2pgrouting
def test_replayed_batch_creates_nothing_new(mini):
    s = section(mini, "nh99-s02")
    c = client_for(user("officer"))
    batch = [report(s), report(s, note="second")]
    first = sync(c, *batch)
    again = sync(c, *batch)
    assert [r["created"] for r in first] == [True, True]
    assert [r["created"] for r in again] == [False, False]
    assert {r["id"] for r in first} == {r["id"] for r in again}
    assert IncidentReport.objects.count() == 2


@needs_osm2pgrouting
def test_one_report_does_not_close_a_road_two_officers_do(mini):
    s = section(mini, "nh99-s02")
    r1 = sync(client_for(user("officer1")), report(s))[0]
    assert r1["section_id"] == s.id and r1["disruption_status"] == "REPORTED"
    assert status_of(s) == RoadStatus.OPEN  # governance: a single report never closes the road

    sync(client_for(user("officer1b")), report(s))
    d = Disruption.objects.get()
    assert d.status == Disruption.Status.VERIFIED and d.verified_via == Disruption.VerifiedBy.CORROBORATION
    assert d.confidence >= services.AUTO_VERIFY_CONFIDENCE
    assert status_of(s) == RoadStatus.BLOCKED
    plan = plan_route(mini, A, C, vehicle="TRUCK_7T")
    assert "nh99-s02" not in {seg["slug"] for seg in plan.routes[0].segments}


@needs_osm2pgrouting
def test_same_reporter_twice_is_not_corroboration(mini):
    s = section(mini, "nh99-s02")
    c = client_for(user("officer"))
    sync(c, report(s), report(s))
    assert Disruption.objects.get().status == Disruption.Status.REPORTED
    assert status_of(s) == RoadStatus.OPEN


@needs_osm2pgrouting
def test_old_blocked_report_does_not_reblock_a_cleared_road(mini):
    s = section(mini, "nh99-s02")
    apply_status_event(s, RoadStatus.OPEN, source=StatusEvent.Source.CONTROL_ROOM, reason="cleared")
    late = sync(client_for(user("officer")), report(s, captured_at=timezone.now() - timedelta(hours=2)))[0]
    assert late["superseded"] is True and late["disruption_id"] is None
    assert status_of(s) == RoadStatus.OPEN


@needs_osm2pgrouting
def test_wrong_device_clock_is_corrected_and_flagged(mini):
    s = section(mini, "nh99-s02")
    device_now = timezone.now() - timedelta(hours=1)  # the phone is an hour behind
    r = sync(client_for(user("officer")), report(s, captured_at=device_now - timedelta(minutes=5)), device_now=device_now)[0]
    saved = IncidentReport.objects.get(pk=r["id"])
    assert saved.clock_suspect
    assert abs((saved.captured_at - (timezone.now() - timedelta(minutes=5))).total_seconds()) < 60


@needs_osm2pgrouting
def test_report_far_from_the_network_is_kept_but_not_routed(mini):
    s = section(mini, "nh99-s02")
    far = report(s)
    far["lon"], far["lat"] = 91.5, 26.5
    r = sync(client_for(user("officer")), far)[0]
    assert r["section_id"] is None and r["disruption_id"] is None
    assert Disruption.objects.count() == 0


def jpeg(color=(120, 90, 60), size=(640, 480)) -> io.BytesIO:
    img = Image.new("RGB", size, color)
    for x in range(0, size[0], 40):  # some structure so the perceptual hash means something
        for y in range(0, size[1], 40):
            img.putpixel((x, y), (255, 255, 255))
    img.paste((30, 160, 90), (100, 100, 300, 250))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    buf.seek(0)
    buf.name = "photo.jpg"
    return buf


@needs_osm2pgrouting
def test_photo_upload_is_idempotent_and_copies_are_caught(mini, media):
    s = section(mini, "nh99-s02")
    a, b = user("officer-a"), user("driver-b", User.Role.DRIVER)
    ra = sync(client_for(a), report(s))[0]
    url = f"/api/incidents/{ra['client_uuid']}/photo/"
    first = client_for(a).put(url, {"photo": jpeg(), "tz_offset_min": "-330"}, format="multipart")
    assert first.status_code == 201 and first.json()["photo_url"]
    assert first.json()["photo_checks"]["ok"] is True
    assert client_for(a).put(url, {"photo": jpeg((1, 2, 3))}, format="multipart").status_code == 200  # kept, not replaced
    assert client_for(b).put(url, {"photo": jpeg()}, format="multipart").status_code == 403  # not their report

    # Driver B "corroborates" with a forwarded copy of A's photo: flagged, and it doesn't count as independent.
    # (With an original photo a driver would tip it over: 1 - 0.4 * 0.6 = 0.76.)
    rb = sync(client_for(b), report(s))[0]
    resp = client_for(b).put(f"/api/incidents/{rb['client_uuid']}/photo/", {"photo": jpeg()}, format="multipart")
    checks = resp.json()["photo_checks"]
    assert checks["duplicate_of_other_reporter"] is True and checks["ok"] is False
    assert Disruption.objects.get().status == Disruption.Status.REPORTED
    assert status_of(s) == RoadStatus.OPEN


@needs_osm2pgrouting
def test_control_room_verifies_and_clears(mini):
    s = section(mini, "nh99-s02")
    officer = user("officer")
    sync(client_for(officer), report(s, impact="ONE_LANE"))
    d = Disruption.objects.get()
    url = f"/api/disruptions/{d.id}/"
    assert client_for(officer).post(url + "verify/").status_code == 403

    control = client_for(user("control", User.Role.CONTROL_ROOM_ADMIN))
    resp = control.post(url + "verify/", {"impact": "BLOCKED"}, format="json")
    assert resp.status_code == 200 and resp.json()["status"] == "VERIFIED"
    assert status_of(s) == RoadStatus.BLOCKED

    # A field "road clear" report is evidence for the control room, not an automatic reopening.
    sync(client_for(officer), report(s, type_="CLEARED"))
    d.refresh_from_db()
    assert d.status == Disruption.Status.VERIFIED and status_of(s) == RoadStatus.BLOCKED
    assert client_for(officer).get("/api/disruptions/").json()[0]["clear_reports"] == 1

    assert control.post(url + "clear/").json()["status"] == "CLEARED"
    assert status_of(s) == RoadStatus.OPEN
    assert control.post(url + "clear/").status_code == 400  # already closed


@needs_osm2pgrouting
def test_my_reports_show_server_status(mini):
    s = section(mini, "nh99-s02")
    officer = user("officer")
    sync(client_for(officer), report(s))
    mine = client_for(officer).get("/api/incidents/mine/").json()
    assert len(mine) == 1 and mine[0]["disruption_status"] == "REPORTED"
    assert client_for(user("other")).get("/api/incidents/mine/").json() == []
    assert APIClient().post("/api/incidents/", {"reports": []}, format="json").status_code in (401, 403)
