"""Field reports -> disruptions -> road status (Phase 5).

ingest_reports() takes a batch synced from a device. Each report is created once per client_uuid (a replayed or
retried batch returns the existing records), its capture time is corrected for the device clock, and it is snapped
to the nearest highway section. Reports on the same section group into one open Disruption.

Governance (docs/MASTER_PLAN.md §5): one report never closes a road. A disruption changes road status only when
  - it is corroborated: at least AUTO_VERIFY_MIN_REPORTERS independent reporters and confidence of at least
    AUTO_VERIFY_CONFIDENCE (officers count more than drivers; a photo that passes its checks adds a little), or
  - a control-room user verifies it.
Reopening a road is always a control-room decision (clear()); field "road clear" reports are shown as evidence.

A report captured before newer, contradicting information about its section (e.g. a "blocked" report that syncs
after the road was cleared) is kept but marked superseded, and opens nothing. apply_status_event's
latest-captured_at rule is the second line of defence.
"""

import math
from datetime import timedelta, timezone as dt_timezone
from io import BytesIO

import numpy as np
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from PIL import Image, ImageOps
from scipy.fft import dctn

from apps.accounts.models import User
from apps.core.realtime import publish_on_commit
from apps.gis_network.models import CorridorSection, RoadEdge, RoadStatus, StatusEvent
from apps.gis_network.services import apply_status_event

from .models import Disruption, Impact, IncidentReport, IncidentType

SNAP_MAX_M = 500  # further than this from any highway section: recorded, but not on the network
CLOCK_CORRECT_S = 60  # device clocks off by more than this are corrected using the offset measured at sync
CLOCK_SUSPECT_S = 600  # ...and flagged when off by more than 10 minutes
ROLE_WEIGHT = {User.Role.FIELD_OFFICER: 0.5, User.Role.CONTROL_ROOM_ADMIN: 0.6, User.Role.DRIVER: 0.3}
PHOTO_BONUS = 0.1
AUTO_VERIFY_MIN_REPORTERS = 2
AUTO_VERIFY_CONFIDENCE = 0.75
PHOTO_MAX_PX = 1600
PHOTO_TIME_TOLERANCE_MIN = 30
PHOTO_GPS_TOLERANCE_M = 1000
DUPLICATE_HAMMING = 6  # perceptual hashes this close are the same picture

IMPLIED_STATUS = {Impact.BLOCKED: RoadStatus.BLOCKED, Impact.ONE_LANE: RoadStatus.RESTRICTED, Impact.OPEN: RoadStatus.OPEN}
SEVERITY = {Impact.BLOCKED: 2, Impact.ONE_LANE: 1, Impact.OPEN: 0}


def active_scenario() -> str:
    from apps.telemetry.state import SCENARIO_KEY  # avoid an import cycle with the scenario engine

    state = cache.get(SCENARIO_KEY)
    return state["name"] if state else ""


# ---------------------------------------------------------------- snapping


def snap(lon: float, lat: float) -> tuple[CorridorSection | None, int | None, float | None]:
    """Nearest highway section (via its road edges) within SNAP_MAX_M: (section, edge_id, metres)."""
    point = "ST_SetSRID(ST_MakePoint(%s, %s), 4326)"
    with connection.cursor() as cur:
        cur.execute(
            f"""WITH cand AS (
                    SELECT e.id, e.section_id, e.geom FROM {RoadEdge._meta.db_table} e
                    WHERE e.section_id IS NOT NULL AND e.geom && ST_Expand({point}, 0.01)
                    ORDER BY e.geom <-> {point} LIMIT 16)
                SELECT id, section_id, ST_Distance(geom::geography, {point}::geography) AS d
                FROM cand ORDER BY d LIMIT 1""",
            [lon, lat, lon, lat, lon, lat],
        )
        row = cur.fetchone()
    if not row:
        return None, None, None
    edge_id, section_id, metres = row
    if metres > SNAP_MAX_M:
        return None, edge_id, metres
    return CorridorSection.objects.select_related("corridor").get(pk=section_id), edge_id, metres


def section_point(section: CorridorSection) -> tuple[float, float]:
    """A point on the section's road near its middle (for scripted reports)."""
    with connection.cursor() as cur:
        cur.execute(f"SELECT ST_X(p), ST_Y(p) FROM (SELECT ST_ClosestPoint(geom, ST_Centroid(geom)) AS p "
                    f"FROM {CorridorSection._meta.db_table} WHERE id = %s) q", [section.id])
        return cur.fetchone()


# ---------------------------------------------------------------- ingest


def _reporter_label(user) -> str:
    if not user:
        return "Unknown reporter"
    role = {User.Role.FIELD_OFFICER: "Field officer", User.Role.DRIVER: "Driver",
            User.Role.CONTROL_ROOM_ADMIN: "Control room"}.get(user.role, "Reporter")
    name = user.get_full_name() or user.username
    return f"{role} · {name}"


def ingest_reports(user, items: list[dict], device_now=None) -> list[dict]:
    """Create each report once (by client_uuid) and route it into a disruption. Returns one result per item."""
    offset = (timezone.now() - device_now).total_seconds() if device_now else 0.0
    results = []
    for item in items:
        report, created = create_report(user, item, clock_offset_s=offset)
        results.append({"client_uuid": str(report.client_uuid), "created": created, **report_payload(report)})
    return results


def create_report(user, item: dict, *, clock_offset_s: float = 0.0, scenario: str = "", simulated: bool = False,
                  reporter_role: str | None = None, reporter_label: str | None = None) -> tuple[IncidentReport, bool]:
    existing = IncidentReport.objects.filter(client_uuid=item["client_uuid"]).first()
    if existing:
        return existing, False
    now = timezone.now()
    device_time = item["captured_at"]
    corrected = device_time + timedelta(seconds=clock_offset_s) if abs(clock_offset_s) > CLOCK_CORRECT_S else device_time
    corrected = min(corrected, now)  # an observation can't come from the future
    impact = Impact.OPEN if item["type"] == IncidentType.CLEARED else item.get("impact", Impact.BLOCKED)
    section, edge_id, metres = snap(item["lon"], item["lat"])
    try:
        with transaction.atomic():
            report = IncidentReport.objects.create(
                client_uuid=item["client_uuid"], reporter=user,
                reporter_role=reporter_role or (user.role if user else ""),
                reporter_label=reporter_label or _reporter_label(user),
                type=item["type"], impact=impact, note=item.get("note", "")[:500], lang=item.get("lang", "en")[:8],
                point=Point(item["lon"], item["lat"], srid=4326), accuracy_m=item.get("accuracy_m"),
                location_source=item.get("location_source", "gps")[:8],
                captured_at=corrected, device_captured_at=device_time, clock_offset_s=round(clock_offset_s, 1),
                clock_suspect=abs(clock_offset_s) > CLOCK_SUSPECT_S,
                section=section, edge_id=edge_id, snap_distance_m=metres,
                scenario=scenario, simulated=simulated,
            )
            route_report(report)
    except IntegrityError:  # the same report arriving twice at once: the other request created it
        return IncidentReport.objects.get(client_uuid=item["client_uuid"]), False
    return report, True


def route_report(report: IncidentReport):
    """Attach a new report to its section's open disruption (or open one), unless newer information supersedes it."""
    if report.section is None:
        publish_on_commit("incident.reported", report_payload(report))
        return
    latest = StatusEvent.objects.filter(section=report.section).order_by("-captured_at", "-id").first()
    implied = IMPLIED_STATUS[report.impact]
    if latest and latest.captured_at > report.captured_at and latest.status != implied:
        report.superseded = True
        report.save(update_fields=["superseded"])
        publish_on_commit("incident.reported", report_payload(report))
        return

    disruption = (Disruption.objects.select_for_update()
                  .filter(section=report.section, status__in=[Disruption.Status.REPORTED, Disruption.Status.VERIFIED])
                  .order_by("-last_report_at").first())
    if disruption is None:
        if report.impact == Impact.OPEN:  # "road clear" with nothing open on that section: just a record
            publish_on_commit("incident.reported", report_payload(report))
            return
        disruption = Disruption.objects.create(
            section=report.section, type=report.type, impact=report.impact, point=report.point,
            opened_at=report.captured_at, last_report_at=report.captured_at,
            scenario=report.scenario or active_scenario(),
        )
        event = "disruption.opened"
    else:
        event = "disruption.updated"
    report.disruption = disruption
    report.save(update_fields=["disruption"])
    refresh_disruption(disruption, event)


# ---------------------------------------------------------------- confidence and verification


def reporter_key(report: IncidentReport) -> str:
    return f"user:{report.reporter_id}" if report.reporter_id else f"label:{report.reporter_label or report.client_uuid}"


def weigh(reports) -> tuple[float, int]:
    """Confidence that the road really is disrupted, from independent reporters: 1 - prod(1 - w)."""
    best: dict[str, float] = {}
    for r in reports:
        if r.superseded or r.impact == Impact.OPEN or r.photo_checks.get("duplicate_of_other_reporter"):
            continue  # a forwarded copy of someone else's photo is not an independent report
        w = ROLE_WEIGHT.get(r.reporter_role, 0.3) + (PHOTO_BONUS if r.photo and r.photo_checks.get("ok") else 0)
        key = reporter_key(r)
        best[key] = max(best.get(key, 0.0), w)
    confidence = 1 - math.prod(1 - w for w in best.values()) if best else 0.0
    return round(confidence, 2), len(best)


def refresh_disruption(disruption: Disruption, event: str = "disruption.updated"):
    reports = list(disruption.reports.all())
    blocking = [r for r in reports if r.impact != Impact.OPEN and not r.superseded]
    disruption.confidence, independent = weigh(reports)
    if blocking:
        disruption.impact = max((r.impact for r in blocking), key=lambda i: SEVERITY[i])
        disruption.opened_at = min(r.captured_at for r in blocking)
        disruption.last_report_at = max(r.captured_at for r in reports)
        xs, ys = [r.point.x for r in blocking], [r.point.y for r in blocking]
        disruption.point = Point(sum(xs) / len(xs), sum(ys) / len(ys), srid=4326)
    disruption.save()
    if (disruption.status == Disruption.Status.REPORTED and independent >= AUTO_VERIFY_MIN_REPORTERS
            and disruption.confidence >= AUTO_VERIFY_CONFIDENCE):
        verify(disruption, via=Disruption.VerifiedBy.CORROBORATION)
        return
    publish_on_commit(event, disruption_payload(disruption))


@transaction.atomic
def verify(disruption: Disruption, *, user=None, via=Disruption.VerifiedBy.CONTROL_ROOM, impact: str | None = None):
    """Mark verified and apply the road status it implies (BLOCKED, or RESTRICTED one-lane)."""
    reports = [r for r in disruption.reports.all() if r.impact != Impact.OPEN and not r.superseded]
    disruption.status = Disruption.Status.VERIFIED
    disruption.verified_at = timezone.now()
    disruption.verified_via = via
    disruption.verified_by = user
    if impact:
        disruption.impact = impact
    disruption.save()
    status = RoadStatus.BLOCKED if disruption.impact == Impact.BLOCKED else RoadStatus.RESTRICTED
    n = len({reporter_key(r) for r in reports})
    how = "corroborated" if via == Disruption.VerifiedBy.CORROBORATION else "verified by control room"
    reason = f"{disruption.get_type_display()} ({n} field report{'s' if n != 1 else ''}, {how})"
    apply_status_event(
        disruption.section, status, source=StatusEvent.Source.FIELD,
        captured_at=max((r.captured_at for r in reports), default=timezone.now()),
        reason=reason, one_lane=status == RoadStatus.RESTRICTED, actor=user, scenario=disruption.scenario,
    )
    publish_on_commit("disruption.verified", disruption_payload(disruption))


@transaction.atomic
def close(disruption: Disruption, *, user=None, dismiss: bool = False, reason: str = ""):
    """Clear (road open again) or dismiss (not real) a disruption. Reopens the road if this disruption closed it."""
    was_verified = disruption.status == Disruption.Status.VERIFIED
    disruption.status = Disruption.Status.DISMISSED if dismiss else Disruption.Status.CLEARED
    disruption.closed_at = timezone.now()
    disruption.closed_by = user
    disruption.save()
    if was_verified:
        apply_status_event(
            disruption.section, RoadStatus.OPEN, source=StatusEvent.Source.CONTROL_ROOM,
            reason=reason or ("Report dismissed" if dismiss else f"{disruption.get_type_display()} cleared"),
            actor=user, scenario=disruption.scenario,
        )
    publish_on_commit("disruption.dismissed" if dismiss else "disruption.cleared", disruption_payload(disruption))


# ---------------------------------------------------------------- photos


def perceptual_hash(image: Image.Image) -> str:
    """64-bit DCT perceptual hash (pHash): robust to resizing and recompression, not to a different scene."""
    pixels = np.asarray(image.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float64)
    low = dctn(pixels, norm="ortho")[:8, :8].flatten()
    bits = low > np.median(low[1:])
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _exif_metadata(image: Image.Image) -> dict:
    """DateTimeOriginal and GPS from the file itself, when the camera's EXIF survived."""
    out = {}
    try:
        exif = image.getexif()
        sub = exif.get_ifd(0x8769)
        if when := sub.get(0x9003) or exif.get(0x0132):
            out["time"] = str(when)
        gps = exif.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            def deg(v):
                d, m, s = (float(x) for x in v)
                return d + m / 60 + s / 3600

            lat, lon = deg(gps[2]), deg(gps[4])
            out["lat"] = -lat if gps.get(1) == "S" else lat
            out["lon"] = -lon if gps.get(3) == "W" else lon
    except Exception:  # unreadable EXIF is just "no metadata"
        pass
    return out


def _parse_exif_time(value: str, tz_offset_min: int | None):
    from datetime import datetime

    try:
        naive = datetime.strptime(value.strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    # EXIF time is the camera's local time; the device sends its UTC offset (JS getTimezoneOffset, minutes).
    offset = -(tz_offset_min if tz_offset_min is not None else -330)
    return naive.replace(tzinfo=dt_timezone(timedelta(minutes=offset)))


def check_photo(report: IncidentReport, image: Image.Image, meta: dict) -> dict:
    """EXIF time/GPS consistency with the report, and duplicate detection against other reports' photos."""
    checks: dict = {"warnings": []}
    exif = {**_exif_metadata(image), **{k: v for k, v in meta.items() if v not in (None, "")}}
    if exif.get("time"):
        taken = _parse_exif_time(str(exif["time"]), meta.get("tz_offset_min"))
        if taken:
            minutes = (report.device_captured_at - taken).total_seconds() / 60
            checks["time_diff_min"] = round(minutes, 1)
            if abs(minutes) > PHOTO_TIME_TOLERANCE_MIN:
                checks["warnings"].append("photo taken long before or after the report" if minutes > 0 else
                                          "photo time is after the report")
    else:
        checks["no_exif_time"] = True
    if exif.get("lat") is not None and exif.get("lon") is not None:
        p = Point(float(exif["lon"]), float(exif["lat"]), srid=4326)
        metres = _metres(p, report.point)
        checks["gps_diff_m"] = round(metres)
        if metres > PHOTO_GPS_TOLERANCE_M:
            checks["warnings"].append(f"photo location is {metres / 1000:.1f} km from the report")
    report.photo_hash = perceptual_hash(image)
    for other in IncidentReport.objects.exclude(pk=report.pk).exclude(photo_hash="").only("id", "photo_hash", "reporter_id", "reporter_label"):
        if hamming(other.photo_hash, report.photo_hash) <= DUPLICATE_HAMMING:
            checks["duplicate_of"] = other.id
            if reporter_key(other) != reporter_key(report):
                checks["duplicate_of_other_reporter"] = True
                checks["warnings"].append("same photo as another reporter's report")
            break
    checks["ok"] = not checks["warnings"]
    return checks


def _metres(a: Point, b: Point) -> float:
    dx = (a.x - b.x) * 111_320 * math.cos(math.radians((a.y + b.y) / 2))
    dy = (a.y - b.y) * 110_540
    return math.hypot(dx, dy)


@transaction.atomic
def attach_photo(report: IncidentReport, upload, meta: dict) -> tuple[IncidentReport, bool]:
    """Store the report's photo once (re-encoded without metadata, at most PHOTO_MAX_PX). Returns (report, created)."""
    report = IncidentReport.objects.select_for_update().get(pk=report.pk)
    if report.photo:
        return report, False
    image = Image.open(upload)
    image.load()
    checks = check_photo(report, image, meta)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((PHOTO_MAX_PX, PHOTO_MAX_PX))
    buf = BytesIO()
    image.save(buf, "JPEG", quality=82, optimize=True)  # drops EXIF (location privacy) after the checks above
    report.photo_checks = checks
    report.photo.save(f"{report.client_uuid}.jpg", ContentFile(buf.getvalue()), save=False)
    report.save(update_fields=["photo", "photo_hash", "photo_checks"])
    if report.disruption_id:
        refresh_disruption(Disruption.objects.select_for_update().get(pk=report.disruption_id))
    return report, True


# ---------------------------------------------------------------- payloads


def _photo_url(report: IncidentReport) -> str | None:
    return report.photo.url if report.photo else None


def report_payload(report: IncidentReport) -> dict:
    d = report.disruption
    return {
        "id": report.id,
        "client_uuid": str(report.client_uuid),
        "type": report.type,
        "impact": report.impact,
        "note": report.note,
        "lon": round(report.point.x, 6),
        "lat": round(report.point.y, 6),
        "accuracy_m": report.accuracy_m,
        "captured_at": report.captured_at.isoformat(),
        "received_at": report.received_at.isoformat() if report.received_at else None,
        "clock_suspect": report.clock_suspect,
        "reporter": report.reporter_label,
        "reporter_role": report.reporter_role,
        "section_id": report.section_id,
        "section_name": report.section.name if report.section_id else None,
        "snap_distance_m": round(report.snap_distance_m) if report.snap_distance_m is not None else None,
        "superseded": report.superseded,
        "disruption_id": report.disruption_id,
        "disruption_status": d.status if d else None,
        "photo_url": _photo_url(report),
        "photo_checks": report.photo_checks,
        "simulated": report.simulated,
    }


def disruption_payload(disruption: Disruption) -> dict:
    reports = list(disruption.reports.select_related("section").order_by("captured_at"))
    section = disruption.section
    return {
        "id": disruption.id,
        "section_id": section.id,
        "section_name": section.name,
        "route_ref": section.route_ref,
        "corridor": section.corridor.slug,
        "type": disruption.type,
        "type_label": disruption.get_type_display(),
        "impact": disruption.impact,
        "status": disruption.status,
        "confidence": disruption.confidence,
        "auto_verify_at": AUTO_VERIFY_CONFIDENCE,
        "lon": round(disruption.point.x, 6),
        "lat": round(disruption.point.y, 6),
        "opened_at": disruption.opened_at.isoformat(),
        "last_report_at": disruption.last_report_at.isoformat(),
        "verified_via": disruption.verified_via or None,
        "closed_at": disruption.closed_at.isoformat() if disruption.closed_at else None,
        "reporters": len({reporter_key(r) for r in reports if r.impact != Impact.OPEN and not r.superseded}),
        "clear_reports": sum(1 for r in reports if r.impact == Impact.OPEN),
        "reports": [report_payload(r) for r in reports],
        "scenario": disruption.scenario or None,
    }


# ---------------------------------------------------------------- demo reset


def reset_scenario_incidents(scenario: str) -> int:
    """Remove a scenario's disruptions (with every report attached to them) and its scripted reports."""
    removed = 0
    for disruption in Disruption.objects.filter(scenario=scenario):
        for report in disruption.reports.exclude(photo=""):
            report.photo.delete(save=False)
        disruption.delete()
        removed += 1
    IncidentReport.objects.filter(scenario=scenario).delete()
    return removed
