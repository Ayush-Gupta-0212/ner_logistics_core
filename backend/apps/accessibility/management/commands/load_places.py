"""Load settlements and health facilities for each built corridor from OpenStreetMap (Overpass).

    python manage.py load_places [--corridor nh10] [--refresh]

Keeps named places inside the corridor's area and snaps each to the nearest road-graph vertex within 2 km
(farther ones are kept but not analysed). Downloads are cached in data\\osm\\places-<corridor>.json.
"""

from pathlib import Path

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accessibility.models import Place
from apps.accessibility.services import TYPICAL_POPULATION
from apps.gis_network.graph_engine import graph_for
from apps.gis_network.models import Corridor
from apps.gis_network.network_build import overpass

SNAP_MAX_M = 2000
QUERY = """[out:json][timeout:120];
(
  node["place"~"^(city|town|village|hamlet)$"]["name"]({s},{w},{n},{e});
  nwr["amenity"~"^(hospital|clinic|doctors)$"]({s},{w},{n},{e});
  nwr["healthcare"~"^(hospital|clinic|centre)$"]({s},{w},{n},{e});
);
out center tags;"""


def classify(tags: dict) -> tuple[str, str] | None:
    health = tags.get("amenity") or tags.get("healthcare") or ""
    if health == "hospital":
        return Place.Kind.HOSPITAL, "hospital"
    if health in ("clinic", "doctors", "centre"):
        return Place.Kind.CLINIC, health
    if tags.get("place") in TYPICAL_POPULATION:
        return Place.Kind.SETTLEMENT, tags["place"]
    return None


def population(tags: dict, place_type: str) -> tuple[int, bool]:
    raw = (tags.get("population") or "").replace(",", "").split(";")[0].strip()
    if raw.isdigit():
        return int(raw), False
    return TYPICAL_POPULATION.get(place_type, 0), True


class Command(BaseCommand):
    help = "Load settlements and health facilities near each corridor from OpenStreetMap."

    def add_arguments(self, parser):
        parser.add_argument("--corridor", action="append")
        parser.add_argument("--refresh", action="store_true", help="Download again instead of using the cache")

    def handle(self, *args, **opts):
        corridors = Corridor.objects.exclude(built_at=None).exclude(clip_area=None)
        if opts["corridor"]:
            corridors = corridors.filter(slug__in=opts["corridor"])
        if not corridors:
            raise CommandError("No built corridors")
        for corridor in corridors:
            w, s, e, n = corridor.clip_area.extent
            path = Path(settings.DATA_DIR) / "osm" / f"places-{corridor.slug}.json"
            overpass.fetch(QUERY.format(s=s, w=w, n=n, e=e), path, refresh=opts["refresh"], log=self.stdout.write)
            elements = overpass.load_json(path).get("elements", [])
            g = graph_for(corridor)
            kept = []
            for el in elements:
                tags = el.get("tags", {})
                kind = classify(tags)
                lon, lat = (el.get("lon"), el.get("lat")) if el["type"] == "node" else (el.get("center", {}).get("lon"), el.get("center", {}).get("lat"))
                if not kind or lon is None:
                    continue
                point = Point(lon, lat, srid=4326)
                if not corridor.clip_area.contains(point):
                    continue
                name = tags.get("name:en") or tags.get("name") or ("Health centre" if kind[0] != Place.Kind.SETTLEMENT else "")
                if not name:
                    continue
                pop, estimated = population(tags, kind[1]) if kind[0] == Place.Kind.SETTLEMENT else (0, False)
                snap = g.nearest(lon, lat, SNAP_MAX_M)
                kept.append(Place(
                    corridor=corridor, osm_type=el["type"], osm_id=el["id"], kind=kind[0], name=name[:200],
                    place_type=kind[1], population=pop, population_estimated=estimated, point=point,
                    vertex_id=int(g.node_ids[snap[0]]) if snap else None, snap_m=round(snap[1], 1) if snap else None,
                ))
            with transaction.atomic():
                Place.objects.filter(corridor=corridor).delete()
                Place.objects.bulk_create(kept)
            snapped = [p for p in kept if p.vertex_id]
            count = lambda k: sum(1 for p in snapped if p.kind == k)  # noqa: E731
            self.stdout.write(self.style.SUCCESS(
                f"{corridor.slug}: {len(kept)} places ({len(snapped)} within {SNAP_MAX_M} m of a road): "
                f"{count(Place.Kind.SETTLEMENT)} settlements, {count(Place.Kind.HOSPITAL)} hospitals, "
                f"{count(Place.Kind.CLINIC)} clinics"))
