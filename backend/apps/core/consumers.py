from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .realtime import CONTROL_TOWER_GROUP, VERSION

MESSAGE_VERSION = VERSION


class EchoConsumer(AsyncJsonWebsocketConsumer):
    """Smoke-test consumer: proves the ASGI/Channels path works end to end."""

    async def connect(self):
        await self.accept()

    async def receive_json(self, content, **kwargs):
        await self.send_json({"type": "echo", "v": MESSAGE_VERSION, "payload": content})


class ControlTowerConsumer(AsyncJsonWebsocketConsumer):
    """Pushes every control-tower event (docs/contracts/ws-events.md). Clients resync via GET /api/snapshot/.

    Open on the local network for the prototype; the ticket auth in the contract is a later hardening step.
    """

    async def connect(self):
        await self.channel_layer.group_add(CONTROL_TOWER_GROUP, self.channel_name)
        await self.accept()
        await self.send_json({"v": VERSION, "type": "hello", "seq": None, "ts": None, "sim_ts": None,
                              "payload": {"group": CONTROL_TOWER_GROUP}})

    async def disconnect(self, code):
        await self.channel_layer.group_discard(CONTROL_TOWER_GROUP, self.channel_name)

    async def broadcast(self, event):
        await self.send_json(event["message"])
