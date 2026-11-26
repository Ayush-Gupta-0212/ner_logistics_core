from django.contrib.gis import admin

from .models import Disruption, IncidentReport


class ReportInline(admin.TabularInline):
    model = IncidentReport
    fields = ("captured_at", "reporter_label", "type", "impact", "note", "superseded", "photo")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True


@admin.register(Disruption)
class DisruptionAdmin(admin.GISModelAdmin):
    """Read-mostly: verify, clear and dismiss go through the Control Tower so road status follows."""

    list_display = ("id", "type", "section", "status", "confidence", "opened_at", "verified_via", "scenario")
    list_filter = ("status", "type", "section__corridor")
    readonly_fields = ("status", "confidence", "verified_at", "verified_via", "verified_by", "closed_at", "closed_by")
    inlines = [ReportInline]


@admin.register(IncidentReport)
class IncidentReportAdmin(admin.GISModelAdmin):
    list_display = ("id", "captured_at", "reporter_label", "type", "impact", "section", "disruption", "superseded",
                    "clock_suspect")
    list_filter = ("type", "impact", "superseded", "simulated")
    search_fields = ("client_uuid", "reporter_label", "note")
    readonly_fields = ("client_uuid", "received_at", "clock_offset_s", "photo_hash", "photo_checks")
