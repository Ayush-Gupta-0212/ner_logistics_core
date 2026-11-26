from django.contrib import admin

from .models import Bridge, Corridor, CorridorSection, SectionStatus, StatusEvent
from .services import apply_status_event


@admin.register(Corridor)
class CorridorAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "built_at")
    readonly_fields = ("slug", "built_at", "build_info")
    exclude = ("clip_area",)


@admin.register(CorridorSection)
class CorridorSectionAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "route_ref", "role", "chainage_from_km", "length_km", "current")
    list_filter = ("corridor", "route", "role")
    search_fields = ("slug", "name")
    readonly_fields = ("corridor", "slug", "route", "route_ref", "role", "seq", "chainage_from_km", "chainage_to_km", "length_km")
    exclude = ("geom",)

    @admin.display(description="Status")
    def current(self, obj):
        st = getattr(obj, "current_status", None)
        return st.status if st else "OPEN"


@admin.register(StatusEvent)
class StatusEventAdmin(admin.ModelAdmin):
    """Adding an event here goes through the status service, so map and routing update and clients are notified."""

    list_display = ("section", "status", "source", "captured_at", "received_at", "actor")
    list_filter = ("status", "source", "section__corridor")
    autocomplete_fields = ("section",)
    readonly_fields = ("received_at",)
    fields = ("section", "status", "max_weight_t", "one_lane", "reason", "source", "captured_at", "actor")

    def has_change_permission(self, request, obj=None):
        return False  # the log is append-only

    def save_model(self, request, obj, form, change):
        event, _ = apply_status_event(
            obj.section, obj.status, source=obj.source, captured_at=obj.captured_at, reason=obj.reason,
            max_weight_t=obj.max_weight_t, one_lane=obj.one_lane, actor=obj.actor or request.user,
        )
        obj.pk = event.pk


@admin.register(SectionStatus)
class SectionStatusAdmin(admin.ModelAdmin):
    list_display = ("section", "status", "max_weight_t", "one_lane", "source", "captured_at")
    list_filter = ("status", "section__corridor")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Bridge)
class BridgeAdmin(admin.ModelAdmin):
    list_display = ("__str__", "corridor", "ref", "load_limit_t", "health", "last_inspected", "length_m")
    list_filter = ("corridor", "health")
    search_fields = ("name", "ref", "osm_id")
    readonly_fields = ("corridor", "osm_id", "length_m")
    exclude = ("geom",)
