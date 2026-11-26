"""Score disruption risk for every section (risk v0).

    python manage.py compute_risk            (fetch live rainfall from Open-Meteo, then score)
    python manage.py compute_risk --offline  (score with the last stored rainfall)
"""

from django.core.management.base import BaseCommand

from apps.gis_network.models import CorridorSection
from apps.risk_engine.services import compute_risk, fetch_open_meteo


class Command(BaseCommand):
    help = "Fetch rainfall and score section disruption risk."

    def add_arguments(self, parser):
        parser.add_argument("--offline", action="store_true", help="Don't call Open-Meteo")

    def handle(self, *args, **opts):
        if not opts["offline"]:
            try:
                fetch_open_meteo(CorridorSection.objects.all(), log=self.stdout.write)
            except Exception as exc:
                self.stdout.write(self.style.WARNING(f"Open-Meteo unavailable ({exc}); scoring with stored weather"))
        risks = compute_risk(log=self.stdout.write)
        for r in sorted(risks, key=lambda r: -r.score)[:8]:
            self.stdout.write(f"  {r.score:.2f} {r.level:<6} {r.section.corridor.slug} {r.section.name}: {', '.join(r.factors)}")
