from django.urls import path

from . import api

urlpatterns = [
    path("accessibility/", api.summary, name="accessibility"),
    path("accessibility/isochrone/<int:pk>/", api.isochrone, name="accessibility-isochrone"),
]
