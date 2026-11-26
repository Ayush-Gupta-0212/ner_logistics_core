"""Load dated landslides for North-East India from the NASA Global Landslide Catalog export.

    python manage.py load_landslides [--csv ..\\data\\landslides\\glc_export.csv] [--download]

The export (CSV, about 8 MB, events 2007-2017) is at
https://data.nasa.gov/docs/legacy/Global_Landslide_Catalog_Export/Global_Landslide_Catalog_Export_rows.csv
Cite: Kirschbaum et al. (2010) Natural Hazards 52; Kirschbaum, Stanley & Zhou (2015) Geomorphology 249.
"""

import csv
import urllib.request
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError

from apps.risk_engine.models import LandslideEvent

URL = "https://data.nasa.gov/docs/legacy/Global_Landslide_Catalog_Export/Global_Landslide_Catalog_Export_rows.csv"
BOX = (87.5, 23.0, 95.5, 29.0)  # lon/lat box around the North-East corridors
ACCURACY_KM = {"exact": 0.0, "1km": 1.0, "5km": 5.0, "10km": 10.0, "25km": 25.0, "50km": 50.0, "100km": 100.0}


class Command(BaseCommand):
    help = "Load NASA Global Landslide Catalog events for North-East India (risk v1 labels)."

    def add_arguments(self, parser):
        parser.add_argument("--csv", type=Path, default=Path(settings.DATA_DIR) / "landslides" / "glc_export.csv")
        parser.add_argument("--download", action="store_true", help="Download the export first")

    def handle(self, *args, **opts):
        path: Path = opts["csv"]
        if opts["download"] or not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            self.stdout.write(f"Downloading {URL}")
            req = urllib.request.Request(URL, headers={"User-Agent": "ner-logistics/0.1 (SIH26002 prototype)"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                path.write_bytes(resp.read())
        if not path.exists():
            raise CommandError(f"No catalog at {path}")
        created = updated = 0
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                try:
                    lon, lat = float(row["longitude"]), float(row["latitude"])
                except (TypeError, ValueError):
                    continue
                if not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]):
                    continue
                when = datetime.strptime(row["event_date"][:10], "%m/%d/%Y").date()
                fatalities = row.get("fatality_count") or ""
                _, was_created = LandslideEvent.objects.update_or_create(
                    source="NASA GLC", source_id=row["event_id"],
                    defaults={
                        "date": when, "point": Point(lon, lat, srid=4326),
                        "location_accuracy_km": ACCURACY_KM.get(row.get("location_accuracy", ""), None),
                        "category": row.get("landslide_category", "")[:32], "trigger": row.get("landslide_trigger", "")[:32],
                        "title": (row.get("event_title") or "")[:300],
                        "fatalities": int(float(fatalities)) if fatalities.strip() else None,
                    },
                )
                created += was_created
                updated += not was_created
        self.stdout.write(self.style.SUCCESS(f"Landslides: {created} new, {updated} updated (North-East India box {BOX})"))
