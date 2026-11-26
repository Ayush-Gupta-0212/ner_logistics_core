"""Field incident reports (synced from offline devices) and the disruptions they add up to (Phase 5).

A report is one observation from one device, created idempotently by its client_uuid, so a retried or replayed
sync never makes a duplicate. Reports on the same section group into a Disruption. A single report never closes
a road: the disruption is verified either by corroboration (enough independent, credible reports) or by a
control-room user, and only then does it change road status, through gis_network.services.apply_status_event.
"""

import uuid

from django.conf import settings
from django.contrib.gis.db import models


class IncidentType(models.TextChoices):
    LANDSLIDE = "LANDSLIDE", "Landslide"
    FLOOD = "FLOOD", "Flooding"
    WASHOUT = "WASHOUT", "Road washed out"
    BRIDGE_DAMAGE = "BRIDGE_DAMAGE", "Bridge damage"
    ACCIDENT = "ACCIDENT", "Accident / breakdown"
    CLEARED = "CLEARED", "Road clear again"
    OTHER = "OTHER", "Other"


class Impact(models.TextChoices):
    BLOCKED = "BLOCKED", "Road blocked"
    ONE_LANE = "ONE_LANE", "One lane passable"
    OPEN = "OPEN", "Passable / clear"


class Disruption(models.Model):
    class Status(models.TextChoices):
        REPORTED = "REPORTED", "Reported, not yet verified"
        VERIFIED = "VERIFIED", "Verified"
        CLEARED = "CLEARED", "Cleared"
        DISMISSED = "DISMISSED", "Dismissed"

    class VerifiedBy(models.TextChoices):
        CORROBORATION = "CORROBORATION", "Corroborated by independent reports"
        CONTROL_ROOM = "CONTROL_ROOM", "Control room"

    section = models.ForeignKey("gis_network.CorridorSection", on_delete=models.CASCADE, related_name="disruptions")
    type = models.CharField(max_length=16, choices=IncidentType.choices)
    impact = models.CharField(max_length=16, choices=Impact.choices, default=Impact.BLOCKED)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REPORTED)
    confidence = models.FloatField(default=0)
    point = models.PointField(srid=4326, help_text="Where the reports are (mean of report points)")
    opened_at = models.DateTimeField(help_text="Earliest report's capture time")
    last_report_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_via = models.CharField(max_length=16, choices=VerifiedBy.choices, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True, help_text="Cleared or dismissed")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    scenario = models.CharField(max_length=64, blank=True, help_text="Demo scenario running when it opened (for reset)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_report_at"]
        indexes = [models.Index(fields=["section", "status"])]

    def __str__(self):
        return f"{self.get_type_display()} on {self.section} ({self.status})"

    @property
    def is_open(self) -> bool:
        return self.status in (self.Status.REPORTED, self.Status.VERIFIED)


def photo_path(report, filename):
    return f"incidents/{report.captured_at:%Y/%m}/{report.client_uuid}.jpg"


class IncidentReport(models.Model):
    client_uuid = models.UUIDField(unique=True, default=uuid.uuid4, help_text="Made on the device; the idempotency key")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="incident_reports")
    reporter_role = models.CharField(max_length=32, blank=True)
    reporter_label = models.CharField(max_length=80, blank=True, help_text="Shown on screen (e.g. 'Officer, Melli')")
    type = models.CharField(max_length=16, choices=IncidentType.choices)
    impact = models.CharField(max_length=16, choices=Impact.choices, default=Impact.BLOCKED)
    note = models.CharField(max_length=500, blank=True)
    lang = models.CharField(max_length=8, default="en")
    point = models.PointField(srid=4326)
    accuracy_m = models.FloatField(null=True, blank=True)
    location_source = models.CharField(max_length=8, default="gps", help_text="gps or map (picked by hand)")

    # Time: the device clock can be wrong. captured_at is corrected by the offset measured at sync time.
    captured_at = models.DateTimeField(help_text="When it was observed (corrected for the device clock)")
    device_captured_at = models.DateTimeField(help_text="As the device recorded it")
    clock_offset_s = models.FloatField(default=0, help_text="Server time minus device time at sync")
    clock_suspect = models.BooleanField(default=False, help_text="Device clock off by more than 10 minutes")
    received_at = models.DateTimeField(auto_now_add=True)

    # Where it lands on the network.
    section = models.ForeignKey("gis_network.CorridorSection", null=True, blank=True, on_delete=models.SET_NULL, related_name="incident_reports")
    edge_id = models.BigIntegerField(null=True, blank=True)
    snap_distance_m = models.FloatField(null=True, blank=True)
    disruption = models.ForeignKey(Disruption, null=True, blank=True, on_delete=models.CASCADE, related_name="reports")
    superseded = models.BooleanField(default=False, help_text="Arrived after newer information about the section")

    photo = models.ImageField(upload_to=photo_path, null=True, blank=True)
    photo_hash = models.CharField(max_length=16, blank=True, help_text="Perceptual hash (64-bit hex)")
    photo_checks = models.JSONField(default=dict, blank=True)

    scenario = models.CharField(max_length=64, blank=True, help_text="Created by a demo scenario (for reset)")
    simulated = models.BooleanField(default=False)

    class Meta:
        ordering = ["-captured_at"]

    def __str__(self):
        return f"{self.get_type_display()} by {self.reporter_label or self.reporter} @ {self.captured_at:%Y-%m-%d %H:%M}"
