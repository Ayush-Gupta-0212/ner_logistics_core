"""Road status domain service: the only way status changes enter the system (API, admin, field reports, scenarios).

apply_status_event appends to the event log, re-derives the section's current status from the event with the
latest captured_at, and, if the current status changed, publishes `section.status_changed` after commit.
"""

from django.db import transaction
from django.utils import timezone

from apps.core.realtime import publish_on_commit

from .models import CorridorSection, RoadStatus, SectionStatus, StatusEvent


def status_payload(section: CorridorSection, current: SectionStatus | None, previous: str | None = None) -> dict:
    return {
        "section_id": section.id,
        "slug": section.slug,
        "corridor": section.corridor.slug,
        "name": section.name,
        "status": current.status if current else RoadStatus.OPEN,
        "max_weight_t": current.max_weight_t if current else None,
        "one_lane": current.one_lane if current else False,
        "reason": current.reason if current else "",
        "source": current.source if current else None,
        "captured_at": current.captured_at.isoformat() if current else None,
        "previous_status": previous,
    }


@transaction.atomic
def apply_status_event(
    section: CorridorSection,
    status: str,
    *,
    source: str,
    captured_at=None,
    reason: str = "",
    max_weight_t: float | None = None,
    one_lane: bool = False,
    actor=None,
    scenario: str = "",
) -> tuple[StatusEvent, bool]:
    """Record an observation. Returns (event, current_status_changed)."""
    if status not in RoadStatus.values:
        raise ValueError(f"Unknown status {status!r}")
    if status != RoadStatus.RESTRICTED:
        max_weight_t, one_lane = None, False
    event = StatusEvent.objects.create(
        section=section,
        status=status,
        max_weight_t=max_weight_t,
        one_lane=one_lane,
        reason=reason[:200],
        source=source,
        scenario=scenario,
        captured_at=captured_at or timezone.now(),
        actor=actor,
    )
    return event, recompute_section_status(section)


@transaction.atomic
def recompute_section_status(section: CorridorSection) -> bool:
    """Derive the current status from the event log. Returns True (and publishes) if it changed."""
    # Lock the section row so concurrent reports for the same section serialize here.
    CorridorSection.objects.select_for_update().filter(pk=section.pk).exists()
    latest = StatusEvent.objects.filter(section=section).order_by("-captured_at", "-id").first()
    current = SectionStatus.objects.filter(section=section).first()
    previous = current.status if current else RoadStatus.OPEN

    if latest is None:
        if current is None:
            return False
        current.delete()
        publish_on_commit("section.status_changed", status_payload(section, None, previous))
        return True

    fields = dict(
        status=latest.status,
        max_weight_t=latest.max_weight_t,
        one_lane=latest.one_lane,
        reason=latest.reason,
        source=latest.source,
        captured_at=latest.captured_at,
    )
    unchanged = current is not None and all(getattr(current, k) == v for k, v in fields.items())
    if unchanged:
        if current.event_id != latest.id:
            SectionStatus.objects.filter(pk=current.pk).update(event=latest)
        return False
    current, _ = SectionStatus.objects.update_or_create(section=section, defaults={**fields, "event": latest})
    publish_on_commit("section.status_changed", status_payload(section, current, previous))
    return True


@transaction.atomic
def reset_scenario_events(scenario: str) -> int:
    """Remove every status event a scenario created and re-derive the affected sections."""
    section_ids = list(StatusEvent.objects.filter(scenario=scenario).values_list("section_id", flat=True).distinct())
    deleted, _ = StatusEvent.objects.filter(scenario=scenario).delete()
    for section in CorridorSection.objects.filter(id__in=section_ids).select_related("corridor"):
        recompute_section_status(section)
    return deleted


def current_statuses(corridor_id: int | None = None) -> dict[int, SectionStatus]:
    qs = SectionStatus.objects.all()
    if corridor_id:
        qs = qs.filter(section__corridor_id=corridor_id)
    return {s.section_id: s for s in qs}
