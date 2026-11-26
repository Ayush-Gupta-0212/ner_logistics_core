import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

# Initialise Django before importing anything that touches models.
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from config.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter(websocket_urlpatterns))),
    }
)

# Load the corridor routing graphs in the background so the first route request doesn't pay for it (~2 s).
from django.conf import settings  # noqa: E402

if settings.ROUTING_WARMUP:
    import threading  # noqa: E402

    from apps.gis_network.graph_engine import warm_all  # noqa: E402

    threading.Thread(target=warm_all, name="routing-warmup", daemon=True).start()
