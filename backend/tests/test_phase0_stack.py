"""Phase 0 gate: the spatial DB, routing extension, HTTP, WebSocket and Celery paths all work."""

import pytest
from channels.testing import WebsocketCommunicator
from django.db import connection

from apps.core.tasks import ping
from config.asgi import application


@pytest.mark.django_db
def test_health_reports_postgis_pgrouting_and_redis(client):
    response = client.get("/api/health/")

    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["database"]["postgis"]
    assert body["database"]["pgrouting"]
    assert body["redis"]["ping"] is True


@pytest.mark.django_db
def test_geography_distance_is_metric():
    # Guwahati -> Shillong is ~65 km as the crow flies.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT ST_Distance(ST_SetSRID(ST_MakePoint(91.7362, 26.1445), 4326)::geography,"
            "                   ST_SetSRID(ST_MakePoint(91.8933, 25.5788), 4326)::geography)"
        )
        metres = cursor.fetchone()[0]
    assert 55_000 < metres < 70_000


@pytest.mark.django_db
def test_pgr_dijkstra_avoids_negative_cost_edge():
    # 1 -> 2 -> 3 is cheap but edge 2 is "blocked" (cost -1); route must take 1 -> 4 -> 3.
    edges = """
        SELECT * FROM (VALUES
            (1, 1, 2,  1.0),
            (2, 2, 3, -1.0),
            (3, 1, 4,  2.0),
            (4, 4, 3,  2.0)
        ) AS e(id, source, target, cost)
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT edge FROM pgr_dijkstra(%s, 1, 3, directed := false) WHERE edge <> -1", [edges])
        path = [row[0] for row in cursor.fetchall()]
    assert path == [3, 4]


@pytest.mark.django_db(transaction=True)
async def test_websocket_echo_roundtrip():
    communicator = WebsocketCommunicator(application, "/ws/echo/", headers=[(b"origin", b"http://localhost")])
    connected, _ = await communicator.connect()
    assert connected

    await communicator.send_json_to({"hello": "NER"})
    message = await communicator.receive_json_from()
    assert message == {"type": "echo", "v": 1, "payload": {"hello": "NER"}}

    await communicator.disconnect()


def test_celery_ping_task():
    assert ping.delay().get(timeout=5) == "pong"
