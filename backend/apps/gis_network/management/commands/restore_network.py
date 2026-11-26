"""Replace the road networks in this database with a seed file (default data/seed/network.dump).

    python manage.py restore_network [--file path]

Takes seconds and needs no internet: the quickest way to set up a teammate's laptop or reset the demo.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.gis_network.network_build import seed
from apps.gis_network.network_build.tools import PipelineError


class Command(BaseCommand):
    help = "Restore the road networks from a seed file (replaces what is there)."

    def add_arguments(self, parser):
        parser.add_argument("--file", type=Path, default=seed.DEFAULT_PATH)

    def handle(self, *args, **opts):
        try:
            info = seed.restore(opts["file"])
        except PipelineError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(
            f"Restored {info['corridors']} corridor(s), {info['edges']} edges in {info['seconds']} s"
        ))
