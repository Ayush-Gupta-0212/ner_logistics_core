"""Basemap cache (Phase 8): the map works at a venue with no internet.

The browser asks for map style, tiles, sprites, fonts and terrain through /basemap/<source>/<path> (the frontend
rewrites the upstream URLs, see frontend/src/basemap.ts). Each file is fetched from upstream once and kept in
data/basemap/, then served from disk. `manage.py warm_basemap` fills the cache for the corridors ahead of a demo.
"""

import mimetypes
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse

UPSTREAMS = {
    "ofm": "https://tiles.openfreemap.org/",
    "terrain": "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/",
}
USER_AGENT = "ner-logistics/0.1 (SIH26002 prototype; basemap cache)"
TYPES = {".pbf": "application/x-protobuf", ".json": "application/json", ".png": "image/png", ".webp": "image/webp"}


def cache_root() -> Path:
    return Path(settings.DATA_DIR) / "basemap"


def cache_path(source: str, path: str) -> Path:
    root = (cache_root() / source).resolve()
    target = (root / (path.strip("/") or "index")).resolve()
    if root not in target.parents and target != root:
        raise Http404("Bad path")
    # Extensionless upstream resources (style, TileJSON) are JSON; give them a name that can also be a directory.
    return target if target.suffix else target.with_name(target.name + ".__json")


def get(source: str, path: str, *, timeout: float = 15) -> tuple[bytes, str] | None:
    """The file's bytes and content type, from the cache or (once) from upstream. None if unavailable."""
    if source not in UPSTREAMS:
        raise Http404("Unknown basemap source")
    file = cache_path(source, path)
    if file.exists():
        kind = TYPES.get(file.suffix) or ("application/json" if file.suffix == ".__json" else mimetypes.guess_type(file.name)[0])
        return file.read_bytes(), kind or "application/octet-stream"
    url = UPSTREAMS[source] + urllib.parse.quote(path.lstrip("/"), safe="/@,")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body, kind = resp.read(), resp.headers.get_content_type()
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(body)
    return body, kind


def basemap(request, source: str, path: str):
    hit = get(source, path)
    if hit is None:
        return HttpResponse(status=204)  # offline and not cached: an empty tile, the rest of the map still draws
    body, kind = hit
    file = cache_path(source, path)
    response = FileResponse(open(file, "rb"), content_type=kind) if file.exists() else HttpResponse(body, content_type=kind)
    response["Cache-Control"] = "public, max-age=86400"
    response["Access-Control-Allow-Origin"] = "*"
    return response
