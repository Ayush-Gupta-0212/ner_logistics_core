import os
import re
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_DIR = BASE_DIR.parent
PIPELINE_DIR = REPO_DIR / "pipeline"  # corridor specs and import config (committed)
DATA_DIR = REPO_DIR / "data"  # downloads, DEM clips and seed dumps (git-ignored)

# The repo-root .env is shared with Vite. Variables already set in the real environment win.
load_dotenv(BASE_DIR.parent / ".env")


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


def _osgeo4w_libraries():
    """Locate GDAL/GEOS DLLs in an OSGeo4W install so Windows setups need no PATH edits."""
    root = Path(os.environ.get("OSGEO4W_ROOT") or r"C:\OSGeo4W")
    bin_dir = root / "bin"
    if not bin_dir.is_dir():
        return None, None
    # GDAL and PROJ look up their data folders through these variables (same values as OSGeo4W's etc\ini\*.bat).
    gdal_data = next((d for d in (root / "apps" / "gdal" / "share" / "gdal", root / "share" / "gdal") if d.is_dir()), None)
    if gdal_data:
        os.environ.setdefault("GDAL_DATA", str(gdal_data))
    os.environ.setdefault("PROJ_DATA", str(root / "share" / "proj"))
    os.environ.setdefault("PROJ_LIB", str(root / "share" / "proj"))
    gdal = sorted(bin_dir.glob("gdal[0-9]*.dll"), key=lambda p: int(re.sub(r"\D", "", p.stem)))
    geos = bin_dir / "geos_c.dll"
    return (str(gdal[-1]) if gdal else None), (str(geos) if geos.exists() else None)


GDAL_LIBRARY_PATH = os.environ.get("GDAL_LIBRARY_PATH") or None
GEOS_LIBRARY_PATH = os.environ.get("GEOS_LIBRARY_PATH") or None
if os.name == "nt" and not (GDAL_LIBRARY_PATH and GEOS_LIBRARY_PATH):
    _gdal_dll, _geos_dll = _osgeo4w_libraries()
    GDAL_LIBRARY_PATH = GDAL_LIBRARY_PATH or _gdal_dll
    GEOS_LIBRARY_PATH = GEOS_LIBRARY_PATH or _geos_dll


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "django.contrib.postgres",
    # Third party
    "rest_framework",
    "rest_framework_gis",
    "drf_spectacular",
    "corsheaders",
    "channels",
    # Project
    "apps.core",
    "apps.accounts",
    "apps.gis_network",
    "apps.telemetry",
    "apps.incidents",
    "apps.risk_engine",
    "apps.accessibility",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": os.environ.get("POSTGRES_DB", "ner_logistics"),
        "USER": os.environ.get("POSTGRES_USER", "ner"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("DATABASE_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DATABASE_PORT", "5432"),
        # Reuse connections between requests: opening one costs ~200 ms on Windows.
        "CONN_MAX_AGE": 300,
        "CONN_HEALTH_CHECKS": True,
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# --- Redis: db 0 = channels, 1 = celery, 2 = cache ---
# 127.0.0.1, not localhost: on Windows "localhost" tries IPv6 first and Memurai listens on IPv4 only, which
# costs ~2 s per new connection (and Channels opens connections per publish from sync code).
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379")

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        # redis-py 8 defaults to a 5 s socket timeout, the same as channels-redis's 5 s blocking read for new
        # messages, so an idle WebSocket consumer could time out and drop its connection. Give reads more room.
        "CONFIG": {"hosts": [{"address": f"{REDIS_URL}/0", "socket_timeout": 30, "socket_connect_timeout": 5,
                              "socket_keepalive": True}]},
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": f"{REDIS_URL}/2",
    }
}

CELERY_BROKER_URL = f"{REDIS_URL}/1"
CELERY_RESULT_BACKEND = f"{REDIS_URL}/1"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_BEAT_SCHEDULE = {
    # Live rainfall + risk v0 re-score every hour (offline it re-scores the last known weather).
    "risk-refresh-hourly": {"task": "risk_engine.refresh", "schedule": 3600.0},
}

# --- API ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    # Long-lived so field devices can flush offline queues after days without signal.
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "NER Logistics Control Tower API",
    "DESCRIPTION": "SIH26002 – routing, road status, telemetry, incidents and disruption risk for the North Eastern Region.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")

# --- Road network pipeline (Phase 1) ---
PG_BIN = os.environ.get("PG_BIN") or ""  # folder with psql, pg_dump, pg_restore, osm2pgrouting
OSGEO4W_ROOT = os.environ.get("OSGEO4W_ROOT") or r"C:\OSGeo4W"  # gdal_translate / gdalbuildvrt for the DEM clip
# Public Overpass servers, tried in turn when one is overloaded (queries carry only map areas, no user data).
OVERPASS_URLS = env_list(
    "OVERPASS_URLS",
    "https://overpass-api.de/api/interpreter,"
    "https://overpass.private.coffee/api/interpreter,"
    "https://overpass.kumi.systems/api/interpreter",
)
# Copernicus GLO-30 DEM, 1-degree Cloud-Optimised GeoTIFF tiles (public AWS Open Data bucket, no key)
DEM_TILE_URL = os.environ.get("DEM_TILE_URL", "https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif")

# Routing: load corridor graphs into memory when the ASGI server starts (see apps.gis_network.graph_engine).
ROUTING_WARMUP = True
