"""Save every built corridor network to data/seed/network.dump (pg_dump custom format).

    python manage.py dump_network [--file path]
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.gis_network.network_build import seed
from apps.gis_network.network_build.tools import PipelineError


class Command(BaseCommand):
    help = "Dump the built road networks to a seed file."

    def add_arguments(self, parser):
        parser.add_argument("--file", type=Path, default=seed.DEFAULT_PATH)

    def handle(self, *args, **opts):
        try:
            info = seed.dump(opts["file"])
        except PipelineError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Wrote {info['path']} ({info['mb']} MB) in {info['seconds']} s"))
