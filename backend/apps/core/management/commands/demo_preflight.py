"""Check everything the live demo needs, in one go, with a fix for anything that isn't ready.

    python manage.py demo_preflight

Run it after scripts\\start-dev.cmd, a few minutes before presenting. Exit code 1 if something must be fixed.
"""

import time
import urllib.request

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Check the demo is ready: services, data, model, users, clean state and maps."

    def handle(self, *args, **opts):
        self.failures = 0
        self.probe("Database", self.database)
        self.probe("Redis cache and live events", self.redis)
        self.probe("Celery worker", self.celery, fix="start the worker tab (scripts\\start-dev.cmd)")
        self.probe("Fleet simulator", self.simulator, fix="start the simulator tab (scripts\\start-dev.cmd)")
        self.probe("Control Tower (frontend)", lambda: self.http("http://localhost:5173/", "the page"),
                   fix="start the frontend tab (npm run dev)")
        self.probe("Backend API", lambda: self.http("http://127.0.0.1:8000/api/health/", "health"),
                   fix="start the backend tab (uvicorn)")
        self.probe("Routing", self.routing, fix="manage.py restore_network")
        self.probe("Risk model", self.risk, warn_only=True)
        self.probe("Villages and hospitals", self.places, fix="manage.py load_places", warn_only=True)
        self.probe("Demo users", self.users, fix="manage.py seed_demo")
        self.probe("Clean starting state", self.clean, fix="manage.py demo_reset")
        self.probe("Map background", self.maps, fix="connect to the internet once and run manage.py warm_basemap",
                   warn_only=True)
        if self.failures:
            raise CommandError(f"{self.failures} check(s) failed: fix them before presenting")
        self.stdout.write(self.style.SUCCESS("Ready to present."))

    def probe(self, name, fn, fix="", warn_only=False):
        try:
            detail = fn()
            self.stdout.write(self.style.SUCCESS(f"  OK    {name}: {detail}"))
        except Exception as e:  # each check reports its own problem; keep going to show everything at once
            style = self.style.WARNING if warn_only else self.style.ERROR
            self.stdout.write(style(f"  {'WARN' if warn_only else 'FAIL'}  {name}: {e}" + (f"  ->  {fix}" if fix else "")))
            if not warn_only:
                self.failures += 1

    def database(self):
        from apps.gis_network.models import Corridor, CorridorSection

        with connection.cursor() as cur:
            cur.execute("SELECT postgis_lib_version(), pgr_version()")
            postgis, pgr = cur.fetchone()
        built = Corridor.objects.exclude(built_at=None).count()
        if not built:
            raise RuntimeError("no corridors built (manage.py restore_network)")
        return f"PostGIS {postgis}, pgRouting {pgr}; {built} corridors, {CorridorSection.objects.count()} sections"

    def redis(self):
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer

        cache.set("preflight", "ok", 10)
        if cache.get("preflight") != "ok":
            raise RuntimeError("cache round trip failed (is the Memurai service running?)")
        layer = get_channel_layer()
        channel = async_to_sync(layer.new_channel)()
        async_to_sync(layer.send)(channel, {"type": "preflight"})
        async_to_sync(layer.receive)(channel)
        return "cache and channel layer round trips ok"

    def celery(self):
        from apps.core.tasks import ping

        return f"ping -> {ping.delay().get(timeout=8)}"

    def simulator(self):
        from apps.telemetry.state import STATE_KEY

        state = cache.get(STATE_KEY) or {}
        age = time.time() - state.get("written_at", 0)
        if age > 5:
            raise RuntimeError("no heartbeat in the last 5 s")
        return f"{len(state.get('trips', []))} trucks live, x{state.get('speed')}"

    def http(self, url, what):
        with urllib.request.urlopen(url, timeout=5) as resp:
            return f"{what} answers ({resp.status})"

    def routing(self):
        from apps.gis_network.models import Corridor
        from apps.gis_network.routing import plan_route

        corridor = Corridor.objects.get(slug="nh10")
        plan_route(corridor, (88.4775, 26.8970), (88.6126, 27.3314))  # load the graph
        plan = plan_route(corridor, (88.4775, 26.8970), (88.6126, 27.3314))
        if plan.status != "OK":
            raise RuntimeError(f"Sevoke -> Gangtok gave {plan.status}")
        return f"Sevoke -> Gangtok {plan.routes[0].distance_km:.0f} km in {plan.compute_ms:.0f} ms"

    def risk(self):
        from apps.risk_engine import ml

        model = ml.shipped_model()
        if not model:
            raise RuntimeError("trained model not found or not shipped; the v0 heuristic will be used")
        return f"{model.version} (PR-AUC {model.meta['metrics']['v1']['pr_auc']} vs v0 {model.meta['metrics']['v0']['pr_auc']})"

    def places(self):
        from apps.accessibility.models import Place

        n = Place.objects.count()
        if not n:
            raise RuntimeError("none loaded; the accessibility KPI will be empty")
        return f"{n} places"

    def users(self):
        from apps.accounts.models import User

        missing = [u for u in ("officer1", "officer2", "driver1") if not User.objects.filter(username=u).exists()]
        if not User.objects.filter(role=User.Role.CONTROL_ROOM_ADMIN).exists():
            missing.insert(0, "a control-room user")
        if missing:
            raise RuntimeError("missing " + ", ".join(missing))
        return "control room, officer1, officer2, driver1"

    def clean(self):
        from apps.gis_network.models import SectionStatus
        from apps.incidents.models import Disruption
        from apps.telemetry import scenarios

        problems = []
        if n := SectionStatus.objects.exclude(status="OPEN").count():
            problems.append(f"{n} section(s) not open")
        if n := Disruption.objects.filter(status__in=["REPORTED", "VERIFIED"]).count():
            problems.append(f"{n} open disruption(s)")
        if state := scenarios.active():
            problems.append(f"scenario '{state['name']}' running at step {state['step'] + 1}")
        if problems:
            raise RuntimeError("; ".join(problems))
        return "all roads open, no incidents, no scenario running"

    def maps(self):
        from apps.core.basemap import cache_root

        cached = sum(1 for p in cache_root().rglob("*.pbf")) if cache_root().exists() else 0
        try:
            from apps.core.basemap import USER_AGENT

            req = urllib.request.Request("https://tiles.openfreemap.org/styles/dark", headers={"User-Agent": USER_AGENT})
            urllib.request.urlopen(req, timeout=8)
            online = True
        except Exception:
            online = False
        if not online and cached < 100:
            raise RuntimeError("no internet and no cached map tiles")
        return f"{'internet ok' if online else 'offline'}; {cached} map tiles cached for offline use"
