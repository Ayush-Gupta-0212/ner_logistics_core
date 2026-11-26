"""Reads the OSM tags osm2pgrouting drops (ref, bridge, maxweight, maxspeed) straight from the downloaded .osm file."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .spec import normalize_ref

NUMBER_RX = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z/ ]*)\s*$")


@dataclass(frozen=True)
class WayTags:
    osm_id: int
    ref: str
    is_bridge: bool
    bridge_name: str
    maxweight_t: float | None
    maxspeed_kmh: float | None


def parse_maxweight(value: str | None) -> float | None:
    """'10', '10 t', '18T' -> tonnes. Other units (st, lbs, kg) are ignored rather than guessed."""
    if not value:
        return None
    m = NUMBER_RX.match(value)
    if not m:
        return None
    number, unit = float(m.group(1)), m.group(2).strip().lower()
    if unit in ("", "t", "tonne", "tonnes", "ton", "tons"):
        return number
    return None


def parse_maxspeed(value: str | None) -> float | None:
    """'40', '40 km/h' -> 40. 'mph' is converted; anything else is ignored."""
    if not value:
        return None
    m = NUMBER_RX.match(value)
    if not m:
        return None
    number, unit = float(m.group(1)), m.group(2).strip().lower()
    if unit in ("", "km/h", "kmh", "kph"):
        return number
    if unit == "mph":
        return round(number * 1.609, 1)
    return None


def read_way_tags(osm_file: Path):
    """Yield WayTags for every way in the file, streaming so large files don't fill memory."""
    context = ET.iterparse(osm_file, events=("start", "end"))
    _, root = next(context)
    for event, elem in context:
        if event != "end":
            continue
        if elem.tag == "way":
            tags = {t.get("k"): t.get("v") for t in elem.iter("tag")}
            bridge = tags.get("bridge")
            yield WayTags(
                osm_id=int(elem.get("id")),
                ref=normalize_ref(tags.get("ref", "")),
                is_bridge=bool(bridge) and bridge != "no",
                bridge_name=(tags.get("bridge:name") or "")[:200],
                maxweight_t=parse_maxweight(tags.get("maxweight")),
                maxspeed_kmh=parse_maxspeed(tags.get("maxspeed")),
            )
            root.clear()
        elif elem.tag in ("node", "relation"):
            root.clear()
