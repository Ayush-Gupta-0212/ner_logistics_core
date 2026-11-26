"""Phase 0 gate: verify GDAL/GEOS, PostGIS, pgRouting, Redis, Celery worker and the channel layer in one go.

    python manage.py check_stack      (run from backend\\, with the worker tab running)
"""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.management.base import BaseCommand, CommandError

from apps.core.checks import database_status, redis_status
from apps.core.tasks import ping


class Command(BaseCommand):
    help = "Check every infrastructure dependency the platform needs."

    def handle(self, *args, **options):
        failures = []

        def check(label, fn, hint):
            try:
                result = fn()
                self.stdout.write(self.style.SUCCESS(f"[ok]   {label}: {result}"))
            except Exception as exc:
                failures.append(label)
                self.stdout.write(self.style.ERROR(f"[fail] {label}: {exc}"))
                self.stdout.write(f"       hint: {hint}")

        def geo_libraries():
            from django.contrib.gis.gdal import gdal_version
            from django.contrib.gis.geos import geos_version

            def text(value):
                return value.decode() if isinstance(value, bytes) else value

            return {"gdal": text(gdal_version()), "geos": text(geos_version())}

        def pgrouting():
            status = database_status()
            if not status["pgrouting"]:
                raise RuntimeError("pgrouting extension missing (run migrate)")
            return status

        check("gdal + geos", geo_libraries, "Install OSGeo4W (GDAL), or set GDAL_LIBRARY_PATH/GEOS_LIBRARY_PATH in .env")
        check("database (postgis + pgrouting)", pgrouting, "Is the PostgreSQL service running, and has migrate been run?")
        check("redis", redis_status, "Is the Memurai service running? (it stops every 10 days until restarted)")
        check(
            "celery worker round-trip",
            lambda: ping.delay().get(timeout=10),
            "Start the worker tab: scripts\\start-dev.cmd",
        )
        check("channel layer round-trip", self._channel_layer_roundtrip, "Needs Memurai, same as the redis check")

        if failures:
            raise CommandError(f"{len(failures)} check(s) failed: {', '.join(failures)}")

    @staticmethod
    def _channel_layer_roundtrip():
        layer = get_channel_layer()

        async def roundtrip():
            channel = await layer.new_channel()
            await layer.send(channel, {"type": "check.ping"})
            return (await layer.receive(channel))["type"]

        return async_to_sync(roundtrip)()
