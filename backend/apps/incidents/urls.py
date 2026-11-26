from django.urls import path

from . import api

urlpatterns = [
    path("incidents/", api.sync_reports, name="incidents-sync"),
    path("incidents/mine/", api.my_reports, name="incidents-mine"),
    path("incidents/<uuid:client_uuid>/photo/", api.upload_photo, name="incidents-photo"),
    path("disruptions/", api.disruptions, name="disruptions"),
    path("disruptions/<int:pk>/<str:action>/", api.disruption_action, name="disruption-action"),
    path("me/", api.me, name="me"),
]
