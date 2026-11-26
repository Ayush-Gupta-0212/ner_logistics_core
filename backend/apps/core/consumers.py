from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .realtime import CONTROL_TOWER_GROUP, VERSION, driver_group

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


class DriverConsumer(AsyncJsonWebsocketConsumer):
    """One truck's driver room: route.updated and driver.alert events, with text as keys + params so the
    device shows them in the driver's language (docs/contracts/ws-events.md)."""

    async def connect(self):
        self.group = driver_group(self.scope["url_route"]["kwargs"]["trip_id"])
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def broadcast(self, event):
        await self.send_json(event["message"])
