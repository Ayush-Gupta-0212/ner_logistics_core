"""Incident and disruption endpoints (Phase 5; contract: docs/contracts/README.md).

POST /api/incidents/                      batch sync from a field device, idempotent per client_uuid
PUT  /api/incidents/<client_uuid>/photo/  the report's photo, once (multipart), idempotent
GET  /api/incidents/mine/                 the signed-in reporter's reports with their disruption status
GET  /api/disruptions/                    open disruptions (or ?status=all)
POST /api/disruptions/<id>/verify|clear|dismiss/   control room
GET  /api/me/                             who is signed in, and their role
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import User
from apps.accounts.permissions import IsControlRoom

from . import services
from .models import Disruption, Impact, IncidentReport, IncidentType

MAX_BATCH = 50
MAX_PHOTO_BYTES = 8 * 1024 * 1024


class ReportInput(serializers.Serializer):
    client_uuid = serializers.UUIDField()
    type = serializers.ChoiceField(choices=IncidentType.choices)
    impact = serializers.ChoiceField(choices=Impact.choices, default=Impact.BLOCKED)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    lat = serializers.FloatField(min_value=-90, max_value=90)
    accuracy_m = serializers.FloatField(required=False, allow_null=True, min_value=0)
    location_source = serializers.ChoiceField(choices=["gps", "map"], default="gps")
    captured_at = serializers.DateTimeField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")
    lang = serializers.CharField(required=False, max_length=8, default="en")


class BatchInput(serializers.Serializer):
    device_now = serializers.DateTimeField(required=False, help_text="The device clock when it sent the batch")
    reports = ReportInput(many=True)

    def validate_reports(self, value):
        if not value:
            raise ValidationError("Send at least one report")
        if len(value) > MAX_BATCH:
            raise ValidationError(f"At most {MAX_BATCH} reports per batch")
        return value


@extend_schema(request=BatchInput, responses=dict)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def sync_reports(request):
    """Sync queued reports. Replaying a batch is safe: existing client_uuids come back with created=false."""
    data = BatchInput(data=request.data)
    data.is_valid(raise_exception=True)
    results = services.ingest_reports(request.user, data.validated_data["reports"], data.validated_data.get("device_now"))
    return Response({"results": results})


@extend_schema(responses=dict)
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def upload_photo(request, client_uuid):
    """Attach the report's photo (field `photo`) plus optional EXIF read on the device before compression:
    exif_time ("YYYY:MM:DD HH:MM:SS"), exif_lat, exif_lon, tz_offset_min. 201 when stored, 200 if it already was."""
    report = get_object_or_404(IncidentReport, client_uuid=client_uuid)
    user = request.user
    if report.reporter_id != user.id and not (user.is_superuser or user.role == User.Role.CONTROL_ROOM_ADMIN):
        raise PermissionDenied("Only the reporter can add this report's photo")
    upload = request.FILES.get("photo")
    if upload is None and not report.photo:
        raise ValidationError({"photo": "Attach an image file"})
    if upload is not None and upload.size > MAX_PHOTO_BYTES:
        raise ValidationError({"photo": "Photo is larger than 8 MB"})

    def num(name, cast=float):
        value = request.data.get(name)
        try:
            return cast(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            return None

    meta = {"time": request.data.get("exif_time") or None, "lat": num("exif_lat"), "lon": num("exif_lon"),
            "tz_offset_min": num("tz_offset_min", int)}
    if report.photo:
        return Response(services.report_payload(report), status=200)
    try:
        report, created = services.attach_photo(report, upload, meta)
    except OSError:
        raise ValidationError({"photo": "Not a readable image"})
    return Response(services.report_payload(report), status=201 if created else 200)


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_reports(request):
    reports = IncidentReport.objects.filter(reporter=request.user).select_related("section", "disruption")[:100]
    return Response([services.report_payload(r) for r in reports])


@extend_schema(parameters=[OpenApiParameter("status", str, description="open (default) or all"),
                           OpenApiParameter("corridor", str)], responses=dict)
@api_view(["GET"])
@permission_classes([AllowAny])
def disruptions(request):
    qs = Disruption.objects.select_related("section__corridor")
    if request.query_params.get("status", "open") != "all":
        qs = qs.filter(status__in=[Disruption.Status.REPORTED, Disruption.Status.VERIFIED])
    if corridor := request.query_params.get("corridor"):
        qs = qs.filter(section__corridor__slug=corridor)
    return Response([services.disruption_payload(d) for d in qs[:200]])


class VerifyInput(serializers.Serializer):
    impact = serializers.ChoiceField(choices=[Impact.BLOCKED, Impact.ONE_LANE], required=False)


@extend_schema(request=VerifyInput, responses=dict)
@api_view(["POST"])
@permission_classes([IsControlRoom])
def disruption_action(request, pk: int, action: str):
    disruption = get_object_or_404(Disruption.objects.select_related("section__corridor"), pk=pk)
    if action == "verify":
        if not disruption.is_open:
            raise ValidationError("This disruption is already closed")
        data = VerifyInput(data=request.data)
        data.is_valid(raise_exception=True)
        services.verify(disruption, user=request.user, impact=data.validated_data.get("impact"))
    elif action in ("clear", "dismiss"):
        if not disruption.is_open:
            raise ValidationError("This disruption is already closed")
        services.close(disruption, user=request.user, dismiss=action == "dismiss",
                       reason=str(request.data.get("reason", ""))[:200])
    else:
        raise ValidationError({"action": "verify, clear or dismiss"})
    disruption.refresh_from_db()
    return Response(services.disruption_payload(disruption))


@extend_schema(responses=dict)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    user = request.user
    return Response({"username": user.username, "name": user.get_full_name() or user.username, "role": user.role,
                     "control_room": user.is_superuser or user.role == User.Role.CONTROL_ROOM_ADMIN})
