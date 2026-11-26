"""Put the demo back to a clean start: every road open, no incidents, baseline traffic.

    python manage.py demo_reset

Removes ALL road status events (including manual control-room changes), all field reports and disruptions, the
scenario rainfall/risk overrides, then reloads the baseline fleet. Meant for the demo
database; real deployments would not run this.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.realtime import publish
from apps.gis_network.models import CorridorSection, SectionStatus, StatusEvent
from apps.incidents.models import Disruption, IncidentReport
from apps.risk_engine.models import SectionRisk, WeatherSample
from apps.telemetry import scenarios


class Command(BaseCommand):
    help = "Reset the demo: all roads open, no incidents, baseline traffic."

    def handle(self, *args, **opts):
        state = scenarios.active()
        with transaction.atomic():
            for report in IncidentReport.objects.exclude(photo=""):
                report.photo.delete(save=False)
            reports, _ = IncidentReport.objects.all().delete()
            disruptions, _ = Disruption.objects.all().delete()
            events, _ = StatusEvent.objects.all().delete()
            SectionStatus.objects.all().delete()
            WeatherSample.objects.exclude(scenario="").delete()
            SectionRisk.objects.exclude(scenario="").delete()
        if state:
            scenarios.reset(state["name"], reload_baseline=False)
        scenarios.load_baseline()
        publish("network.refresh", {"reason": "demo reset"})
        publish("scenario.tick", {"scenario": state["name"] if state else "", "step": -1, "of_steps": 0,
                                  "active": False, "step_title": "Reset"})
        self.stdout.write(self.style.SUCCESS(
            f"Demo reset: {events} status event(s), {disruptions} disruption(s), {reports} report(s) removed; "
            f"{CorridorSection.objects.count()} sections open; baseline traffic reloading."))
