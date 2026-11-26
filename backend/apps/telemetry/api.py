"""Fleet and scenario endpoints (Phase 4)."""

from django.core.cache import cache
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.permissions import IsControlRoom

from . import scenarios
from .state import ROUTE_KEY, send_command, sim_clock, trips_snapshot


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def trips(request):
    return Response({"clock": sim_clock(), "trips": trips_snapshot(request.query_params.get("corridor"))})


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def trip_route(request, pk: int):
    route = cache.get(ROUTE_KEY.format(trip_id=pk))
    if not route:
        raise NotFound("No live route for this trip")
    return Response(route)


@extend_schema(responses=dict)
@api_view(["POST"])
@permission_classes([IsControlRoom])
def set_speed(request):
    try:
        speed = float(request.data.get("speed"))
    except (TypeError, ValueError):
        raise ValidationError({"speed": "Simulated seconds per real second, e.g. 60"})
    if not 1 <= speed <= 600:
        raise ValidationError({"speed": "Between 1 and 600"})
    send_command("speed", speed=speed)
    return Response({"speed": speed})


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def scenario_list(request):
    return Response({"scenarios": scenarios.list_scenarios(), "active": scenarios.active()})


@extend_schema(responses=dict)
@api_view(["POST"])
@permission_classes([IsControlRoom])
def scenario_action(request, name: str, action: str):
    try:
        if action == "start":
            return Response(scenarios.start(name, actor=request.user))
        if action == "step":
            return Response(scenarios.step(name, actor=request.user))
        if action == "reset":
            return Response({"removed_events": scenarios.reset(name)})
    except FileNotFoundError as exc:
        raise NotFound(str(exc))
    except ValueError as exc:
        raise ValidationError(str(exc))
    raise NotFound(f"Unknown action {action!r}")
