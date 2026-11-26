from django.urls import path

from . import api

urlpatterns = [
    path("corridors/", api.corridors, name="corridors"),
    path("network/sections/", api.sections, name="sections"),
    path("network/sections/<int:pk>/status/", api.set_section_status, name="section-status"),
    path("routes/", api.routes, name="routes"),
    path("vehicles/", api.vehicles, name="vehicles"),
    path("snapshot/", api.snapshot, name="snapshot"),
]
