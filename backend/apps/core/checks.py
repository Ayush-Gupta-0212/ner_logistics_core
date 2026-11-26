"""Infrastructure probes shared by the health endpoint and the check_stack command."""

import redis
from django.conf import settings
from django.db import connection


def database_status():
    with connection.cursor() as cursor:
        cursor.execute("SELECT postgis_lib_version()")
        postgis = cursor.fetchone()[0]
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'pgrouting'")
        row = cursor.fetchone()
    return {"postgis": postgis, "pgrouting": row[0] if row else None}


def redis_status():
    client = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
    try:
        return {"ping": client.ping(), "version": client.info("server")["redis_version"]}
    finally:
        client.close()
