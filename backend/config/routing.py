from django.urls import path

from apps.core.consumers import ControlTowerConsumer, DriverConsumer, EchoConsumer

websocket_urlpatterns = [
    path("ws/echo/", EchoConsumer.as_asgi()),
    path("ws/control-tower/", ControlTowerConsumer.as_asgi()),
    path("ws/driver/<int:trip_id>/", DriverConsumer.as_asgi()),
]
