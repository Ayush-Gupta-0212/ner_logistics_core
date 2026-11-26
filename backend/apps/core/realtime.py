"""Publishing realtime events to WebSocket clients (contract: docs/contracts/ws-events.md).

Every event gets the next value of the realtime_event_seq sequence, so clients can spot gaps and resync from
GET /api/snapshot/. Publish from inside a transaction with transaction.on_commit(...) so clients that refetch
after an event always see the committed data.
"""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import connection
from django.utils import timezone

CONTROL_TOWER_GROUP = "control_tower"
VERSION = 1


def driver_group(trip_id: int) -> str:
    return f"driver_{int(trip_id)}"


def next_seq() -> int:
    with connection.cursor() as cur:
        cur.execute("SELECT nextval('realtime_event_seq')")
        return cur.fetchone()[0]


def current_seq() -> int:
    with connection.cursor() as cur:
        cur.execute("SELECT CASE WHEN is_called THEN last_value ELSE 0 END FROM realtime_event_seq")
        return cur.fetchone()[0]


def envelope(event_type: str, payload: dict, *, seq: int, sim_ts=None) -> dict:
    return {
        "v": VERSION,
        "type": event_type,
        "seq": seq,
        "ts": timezone.now().isoformat(),
        "sim_ts": sim_ts,
        "payload": payload,
    }


def publish(event_type: str, payload: dict, *, sim_ts=None, group: str = CONTROL_TOWER_GROUP) -> dict:
    """Send an event to every client in `group` (synchronous code)."""
    message = envelope(event_type, payload, seq=next_seq(), sim_ts=sim_ts)
    async_to_sync(get_channel_layer().group_send)(group, {"type": "broadcast", "message": message})
    return message


def publish_on_commit(event_type: str, payload: dict, **kwargs):
    from django.db import transaction

    transaction.on_commit(lambda: publish(event_type, payload, **kwargs))
