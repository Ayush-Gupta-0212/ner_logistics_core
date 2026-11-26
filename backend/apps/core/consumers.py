from channels.generic.websocket import AsyncJsonWebsocketConsumer

# Every realtime message uses this envelope: {"type": str, "v": int, "payload": ...}
MESSAGE_VERSION = 1


class EchoConsumer(AsyncJsonWebsocketConsumer):
    """Smoke-test consumer: proves the ASGI/Channels path works end to end."""

    async def connect(self):
        await self.accept()

    async def receive_json(self, content, **kwargs):
        await self.send_json({"type": "echo", "v": MESSAGE_VERSION, "payload": content})
