from django.urls import path

from . import api

urlpatterns = [
    path("fleet/trips/", api.trips, name="fleet-trips"),
    path("fleet/trips/<int:pk>/route/", api.trip_route, name="fleet-trip-route"),
    path("fleet/speed/", api.set_speed, name="fleet-speed"),
    path("scenarios/", api.scenario_list, name="scenarios"),
    path("scenarios/<slug:name>/<str:action>/", api.scenario_action, name="scenario-action"),
]
