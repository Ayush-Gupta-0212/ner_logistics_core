"""Overpass API downloads, cached under data/osm/<corridor>/ so rebuilds work offline and give identical results."""

import json
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from django.conf import settings

from .tools import PipelineError

USER_AGENT = "ner-logistics-pipeline/0.1 (SIH26002 hackathon prototype)"
RETRY_HTTP_CODES = {429, 502, 503, 504}


def fetch(query: str, out_path: Path, *, refresh: bool = False, attempts: int = 4, start_server: int = 0, log=print) -> Path:
    """Run an Overpass query and save the raw response. Reuses the cached file unless refresh=True.

    Each retry moves to the next server in settings.OVERPASS_URLS, starting from `start_server`.
    """
    if out_path.exists() and not refresh:
        log(f"  using cached {out_path.name} ({out_path.stat().st_size / 1e6:.1f} MB)")
        return out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".part")
    body = urllib.parse.urlencode({"data": query}).encode()
    urls = settings.OVERPASS_URLS
    last_error = None
    for attempt in range(1, attempts + 1):
        url = urls[(start_server + attempt - 1) % len(urls)]
        try:
            log(f"  downloading {out_path.name} from {urllib.parse.urlsplit(url).netloc} (attempt {attempt})...")
            req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=900) as resp, tmp.open("wb") as fh:
                shutil.copyfileobj(resp, fh)
            _raise_on_overpass_error(tmp)
            tmp.replace(out_path)
            log(f"  saved {out_path.name} ({out_path.stat().st_size / 1e6:.1f} MB)")
            return out_path
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in RETRY_HTTP_CODES:
                raise PipelineError(f"Overpass returned HTTP {exc.code}: {exc.read()[:300]!r}") from exc
        except (urllib.error.URLError, TimeoutError, OSError, OverpassRuntimeError) as exc:
            last_error = exc
        if attempt == attempts:
            break
        wait = 10 * attempt
        log(f"  Overpass busy or failed ({last_error}); trying again in {wait}s")
        time.sleep(wait)
    raise PipelineError(f"Overpass download failed after {attempts} attempts: {last_error}")


class OverpassRuntimeError(Exception):
    pass


def _raise_on_overpass_error(path: Path):
    """Overpass reports timeouts/out-of-memory inside a 200 response; treat those as failures."""
    with path.open("rb") as fh:
        head = fh.read(4096)
        fh.seek(max(0, path.stat().st_size - 4096))
        tail = fh.read()
    for chunk in (head, tail):
        if b"runtime error" in chunk or b"runtime remark" in chunk:
            text = chunk.decode("utf-8", "replace")
            raise OverpassRuntimeError(text[text.find("runtime") :][:200])


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def merge_osm(parts: list[Path], out_path: Path) -> dict:
    """Merge Overpass XML tiles into one file for osm2pgrouting: all nodes, then all ways, each once, by id.

    Overpass returns a way whole (with all its nodes) in each tile it touches, so de-duplicating by id gives
    the same data a single big query would. The output must be in ascending id order: osm2pgrouting looks
    nodes up assuming sorted ids, and silently drops ways whose nodes it "can't find" otherwise.
    """
    tmp = out_path.with_name(out_path.name + ".part")
    counts = {}
    with tmp.open("w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="ner-logistics tile merge">\n')
        for kind in ("node", "way"):
            elements: dict[int, str] = {}
            for part in parts:
                context = ET.iterparse(part, events=("start", "end"))
                _, root = next(context)
                for event, elem in context:
                    if event != "end" or elem.tag not in ("node", "way", "relation"):
                        continue
                    if elem.tag == kind and (osm_id := int(elem.get("id"))) not in elements:
                        elem.tail = "\n"
                        elements[osm_id] = ET.tostring(elem, encoding="unicode")
                    root.clear()
            for osm_id in sorted(elements):
                fh.write(elements[osm_id])
            counts[kind + "s"] = len(elements)
            del elements
        fh.write("</osm>\n")
    tmp.replace(out_path)
    return counts
