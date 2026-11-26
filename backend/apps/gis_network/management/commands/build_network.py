"""Build a corridor's routable road network from OpenStreetMap.

    python manage.py build_network --corridor nh10
    python manage.py build_network --all --refresh     (re-download OSM and the DEM)

Downloads are cached in data/, so re-running without --refresh is offline and gives identical results.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.gis_network.network_build.builder import NetworkBuilder
from apps.gis_network.network_build.spec import load_spec
from apps.gis_network.network_build.tools import PipelineError


class Command(BaseCommand):
    help = "Download, import and prepare a corridor's road network (Phase 1)."

    def add_arguments(self, parser):
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--corridor", action="append", help="Corridor slug from pipeline/corridors/ (repeatable)")
        target.add_argument("--all", action="store_true", help="Every spec in pipeline/corridors/")
        parser.add_argument("--refresh", action="store_true", help="Re-download OSM data and the DEM")
        parser.add_argument("--skip-dem", action="store_true", help="Skip elevations and grades")

    def handle(self, *args, **opts):
        slugs = opts["corridor"] or sorted(p.stem for p in (Path(settings.PIPELINE_DIR) / "corridors").glob("*.json"))
        for slug in slugs:
            try:
                spec = load_spec(slug)
                NetworkBuilder(spec, refresh=opts["refresh"], with_dem=not opts["skip_dem"], log=self.stdout.write).build()
            except (PipelineError, FileNotFoundError, ValueError) as exc:
                raise CommandError(f"{slug}: {exc}") from exc
