from django.contrib.gis import admin

from .models import Place


@admin.register(Place)
class PlaceAdmin(admin.GISModelAdmin):
    list_display = ("name", "kind", "place_type", "population", "population_estimated", "corridor", "snap_m")
    list_filter = ("kind", "corridor", "place_type")
    search_fields = ("name",)
