"""Accessibility endpoints (Phase 7).

GET /api/accessibility/?corridor=nh10                    who is cut off from a hospital, or facing a longer trip
GET /api/accessibility/isochrone/<place_id>/?minutes=90   area reachable from a facility, normal network vs now
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.gis_network.models import Corridor

from . import services
from .models import Place


@extend_schema(parameters=[OpenApiParameter("corridor", str, required=True)], responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def summary(request):
    corridor = get_object_or_404(Corridor, slug=request.query_params.get("corridor", ""))
    return Response(services.analyse(corridor))


@extend_schema(parameters=[OpenApiParameter("minutes", int, description="15-240, default 90")], responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def isochrone(request, pk: int):
    place = get_object_or_404(Place.objects.select_related("corridor"), pk=pk)
    try:
        minutes = int(request.query_params.get("minutes", 90))
    except ValueError:
        raise ValidationError({"minutes": "A whole number of minutes"})
    if not 15 <= minutes <= 240:
        raise ValidationError({"minutes": "Between 15 and 240"})
    return Response(services.isochrone(place, minutes))
