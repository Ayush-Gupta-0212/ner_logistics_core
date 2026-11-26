"""Download the basemap for the corridors so the demo map works without internet.

    python manage.py warm_basemap [--maxzoom 13] [--terrain-maxzoom 12]

Fetches the dark style, its sprites and fonts, the vector tiles covering every built corridor (zoom 0 to
--maxzoom) and the terrain tiles for hillshading / 3D, into data\\basemap. Already-cached files are skipped, so a
second run is quick. Roughly 30-80 MB for both corridors.
"""

import json
import math
from concurrent.futures import ThreadPoolExecutor

from django.core.management.base import BaseCommand, CommandError

from apps.core import basemap
from apps.gis_network.models import Corridor

STYLE = "styles/dark"
GLYPH_RANGES = ["0-255", "256-511", "512-767", "768-1023", "1024-1279", "2304-2559", "8192-8447"]


def tiles_for(extent, zmin, zmax):
    w, s, e, n = extent
    for z in range(zmin, zmax + 1):
        def tx(lon):
            return int((lon + 180) / 360 * 2 ** z)

        def ty(lat):
            r = math.radians(lat)
            return int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * 2 ** z)

        for x in range(tx(w), tx(e) + 1):
            for y in range(ty(n), ty(s) + 1):
                yield z, x, y


class Command(BaseCommand):
    help = "Cache the map style, fonts and tiles for the corridors (offline demo)."

    def fetch(self, job) -> bool:
        try:
            return basemap.get(*job) is not None
        except Exception as e:  # one bad file must not stop the rest
            self.stderr.write(f"  skipped {job}: {e}")
            return False

    def add_arguments(self, parser):
        parser.add_argument("--maxzoom", type=int, default=13)
        parser.add_argument("--terrain-maxzoom", type=int, default=12)
        parser.add_argument("--pad", type=float, default=0.15, help="Degrees added around each corridor")

    def handle(self, *args, **opts):
        style_hit = basemap.get("ofm", STYLE)
        if style_hit is None:
            raise CommandError("Can't reach tiles.openfreemap.org (and the style isn't cached yet)")
        style = json.loads(style_hit[0])
        jobs = []

        # Sprites and fonts named by the style.
        sprite = style.get("sprite", "")
        if isinstance(sprite, str) and sprite.startswith(basemap.UPSTREAMS["ofm"]):
            rel = sprite[len(basemap.UPSTREAMS["ofm"]):]
            jobs += [("ofm", rel + suffix) for suffix in (".json", ".png", "@2x.json", "@2x.png")]
        fonts = set()
        for layer in style.get("layers", []):
            font = layer.get("layout", {}).get("text-font")
            if isinstance(font, list) and all(isinstance(f, str) for f in font):
                fonts.add(",".join(font))
        glyphs = style.get("glyphs", "")
        if glyphs.startswith(basemap.UPSTREAMS["ofm"]):
            template = glyphs[len(basemap.UPSTREAMS["ofm"]):]
            jobs += [("ofm", template.replace("{fontstack}", f).replace("{range}", r)) for f in fonts for r in GLYPH_RANGES]

        # Vector tiles: the source's TileJSON gives the (versioned) tile URL template.
        templates = []
        for src in style.get("sources", {}).values():
            if src.get("type") == "vector" and str(src.get("url", "")).startswith(basemap.UPSTREAMS["ofm"]):
                tj = basemap.get("ofm", src["url"][len(basemap.UPSTREAMS["ofm"]):])
                if tj:
                    templates += [t[len(basemap.UPSTREAMS["ofm"]):] for t in json.loads(tj[0]).get("tiles", [])]
        corridors = list(Corridor.objects.exclude(clip_area=None))
        pad = opts["pad"]
        for c in corridors:
            w, s, e, n = c.clip_area.extent
            box = (w - pad, s - pad, e + pad, n + pad)
            for z, x, y in tiles_for(box, 0, opts["maxzoom"]):
                jobs += [("ofm", t.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))) for t in templates[:1]]
            for z, x, y in tiles_for(box, 0, opts["terrain_maxzoom"]):
                jobs.append(("terrain", f"{z}/{x}/{y}.png"))
        jobs = sorted(set(jobs))
        self.stdout.write(f"{len(jobs)} files for {len(corridors)} corridor(s) (vector z0-{opts['maxzoom']}, "
                          f"terrain z0-{opts['terrain_maxzoom']}, {len(fonts)} font stacks)")

        before = sum(1 for _ in basemap.cache_root().rglob("*") if _.is_file()) if basemap.cache_root().exists() else 0
        failed = 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            for i, ok in enumerate(pool.map(self.fetch, jobs), 1):
                failed += not ok
                if i % 500 == 0:
                    self.stdout.write(f"  {i}/{len(jobs)}")
        files = [p for p in basemap.cache_root().rglob("*") if p.is_file()]
        size = sum(p.stat().st_size for p in files) / 1e6
        self.stdout.write(self.style.SUCCESS(
            f"Basemap cache: {len(files)} files ({len(files) - before} new), {size:.0f} MB; {failed} not available"))
