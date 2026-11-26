from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .checks import database_status, redis_status


@extend_schema(responses={200: dict, 503: dict})
@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    body = {"status": "ok"}
    for name, probe in (("database", database_status), ("redis", redis_status)):
        try:
            body[name] = probe()
        except Exception as exc:  # report every failing dependency, not just the first
            body[name] = {"error": str(exc)}
            body["status"] = "degraded"
    return Response(body, status=200 if body["status"] == "ok" else 503)
