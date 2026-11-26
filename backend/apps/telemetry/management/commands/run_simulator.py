"""Run the fleet simulator (keep it running alongside the backend; start-dev.cmd opens it in its own tab).

    python manage.py run_simulator

Starts with the baseline fleet, or with the active scenario's fleet if one is running.
"""

import logging

from django.core.management.base import BaseCommand

from apps.telemetry import scenarios
from apps.telemetry.simulator import Simulator


class Command(BaseCommand):
    help = "Simulate truck fleets on the corridor networks and publish live positions."

    def handle(self, *args, **opts):
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        state = scenarios.active()
        name = state["name"] if state else scenarios.BASELINE
        fleet = scenarios.fleet_spec(scenarios.load_scenario(name))
        Simulator(log_fn=self.stdout.write).run(fleet)
