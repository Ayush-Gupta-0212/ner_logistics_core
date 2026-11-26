"""REST endpoints for corridors, sections, road status and routing (contract: docs/contracts/README.md)."""

import json
from functools import lru_cache

from django.db import connection
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.permissions import IsControlRoom
from apps.core.realtime import current_seq

from .models import Corridor, CorridorSection, RoadStatus, SectionStatus, StatusEvent
from .network_build.spec import load_spec
from .routing import DEFAULT_VEHICLE, VEHICLES, plan_route
from .services import apply_status_event


@lru_cache(maxsize=16)
def _landmarks(slug: str) -> list:
    try:
        spec = load_spec(slug)
    except (FileNotFoundError, ValueError):
        return []
    seen, out = set(), []
    for route in spec.routes:
        for lm in route.landmarks:
            if lm.name not in seen:
                seen.add(lm.name)
                out.append({"name": lm.name, "lon": lm.lon, "lat": lm.lat, "route": route.key})
    return out


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def corridors(request):
    """Built corridors with their extent and named landmarks (for route pickers)."""
    out = []
    for c in Corridor.objects.exclude(built_at=None).order_by("slug"):
        extent = c.clip_area.extent if c.clip_area else None
        out.append({
            "slug": c.slug,
            "name": c.name,
            "extent": extent,
            "built_at": c.built_at,
            "sections": c.sections.count(),
            "total_length_km": c.build_info.get("total_length_km"),
            "landmarks": _landmarks(c.slug),
        })
    return Response(out)


SECTION_SQL = f"""
    SELECT s.id, s.slug, s.name, s.route, s.route_ref, s.role, s.seq, s.chainage_from_km, s.chainage_to_km,
           s.length_km, c.slug, COALESCE(st.status, '{RoadStatus.OPEN}'), st.max_weight_t, COALESCE(st.one_lane, false),
           COALESCE(st.reason, ''), st.source, st.captured_at, ST_AsGeoJSON(s.geom, 5)
    FROM {CorridorSection._meta.db_table} s
    JOIN {Corridor._meta.db_table} c ON c.id = s.corridor_id
    LEFT JOIN {SectionStatus._meta.db_table} st ON st.section_id = s.id
"""
SECTION_FIELDS = ["id", "slug", "name", "route", "route_ref", "role", "seq", "chainage_from_km", "chainage_to_km",
                  "length_km", "corridor", "status", "max_weight_t", "one_lane", "reason", "source", "captured_at"]


def section_features(corridor_slug: str | None = None, section_id: int | None = None) -> list[dict]:
    where, params = [], []
    if corridor_slug:
        where.append("c.slug = %s")
        params.append(corridor_slug)
    if section_id:
        where.append("s.id = %s")
        params.append(section_id)
    sql = SECTION_SQL + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY c.slug, s.role DESC, s.route, s.seq"
    with connection.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    features = []
    for row in rows:
        props = dict(zip(SECTION_FIELDS, row[:-1]))
        if props["captured_at"]:
            props["captured_at"] = props["captured_at"].isoformat()
        features.append({"type": "Feature", "id": props["id"], "geometry": json.loads(row[-1]), "properties": props})
    from apps.risk_engine.services import attach_risk  # Phase 3: risk joins on section id

    attach_risk(features)
    return features


@extend_schema(parameters=[OpenApiParameter("corridor", str, description="Corridor slug, e.g. nh10")], responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def sections(request):
    """Sections as a GeoJSON FeatureCollection with current status (and risk), plus the realtime seq."""
    return Response({
        "type": "FeatureCollection",
        "seq": current_seq(),
        "features": section_features(request.query_params.get("corridor")),
    })


class StatusInput(serializers.Serializer):
    status = serializers.ChoiceField(choices=RoadStatus.choices)
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    max_weight_t = serializers.FloatField(required=False, allow_null=True, min_value=0.5, max_value=100)
    one_lane = serializers.BooleanField(required=False, default=False)
    captured_at = serializers.DateTimeField(required=False)


@extend_schema(request=StatusInput, responses=dict)
@api_view(["POST"])
@permission_classes([IsControlRoom])
def set_section_status(request, pk: int):
    """Control-room status change for one section (recorded as a StatusEvent)."""
    section = get_object_or_404(CorridorSection.objects.select_related("corridor"), pk=pk)
    data = StatusInput(data=request.data)
    data.is_valid(raise_exception=True)
    v = data.validated_data
    _, changed = apply_status_event(
        section, v["status"], source=StatusEvent.Source.CONTROL_ROOM, captured_at=v.get("captured_at"),
        reason=v.get("reason", ""), max_weight_t=v.get("max_weight_t"), one_lane=v.get("one_lane", False),
        actor=request.user,
    )
    return Response({"changed": changed, "section": section_features(section_id=section.id)[0]})


def _point(value: str, name: str) -> tuple[float, float]:
    try:
        lon, lat = (float(x) for x in value.split(","))
    except (AttributeError, ValueError):
        raise ValidationError({name: "Use lon,lat, e.g. 88.47,26.90"})
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValidationError({name: "Out of range"})
    return lon, lat


@extend_schema(
    parameters=[
        OpenApiParameter("corridor", str, required=True),
        OpenApiParameter("from", str, required=True, description="lon,lat"),
        OpenApiParameter("to", str, required=True, description="lon,lat"),
        OpenApiParameter("vehicle", str, enum=list(VEHICLES)),
        OpenApiParameter("alternatives", int, description="1-3"),
    ],
    responses=dict,
)
@api_view(["GET"])
@permission_classes([AllowAny])
def routes(request):
    """Route(s) under current road status for a vehicle, or an ISOLATED result with a staging point."""
    q = request.query_params
    corridor = get_object_or_404(Corridor, slug=q.get("corridor", ""))
    vehicle = q.get("vehicle", DEFAULT_VEHICLE)
    if vehicle not in VEHICLES:
        raise ValidationError({"vehicle": f"Choose from {', '.join(VEHICLES)}"})
    try:
        alternatives = max(1, min(3, int(q.get("alternatives", 1))))
    except ValueError:
        raise ValidationError({"alternatives": "Must be 1, 2 or 3"})
    plan = plan_route(corridor, _point(q.get("from"), "from"), _point(q.get("to"), "to"),
                      vehicle=vehicle, alternatives=alternatives)
    return Response(plan.as_dict())


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def vehicles(request):
    return Response([{"key": k, **v} for k, v in VEHICLES.items()])


@extend_schema(parameters=[OpenApiParameter("corridor", str)], responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def snapshot(request):
    """Everything a client needs before applying WebSocket deltas with seq > snapshot.seq."""
    from apps.telemetry.state import trips_snapshot  # Phase 4: live fleet state

    seq = current_seq()
    corridor = request.query_params.get("corridor")
    feats = section_features(corridor)
    return Response({
        "seq": seq,
        "sections": [{k: f["properties"][k] for k in ("id", "status", "max_weight_t", "one_lane", "reason",
                                                      "risk_score", "risk_level")} for f in feats],
        "trips": trips_snapshot(corridor),
    })
