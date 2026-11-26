"""Corridor specs: the committed JSON files in pipeline/corridors/ that describe what to download and how to cut it."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

REF_RX = re.compile(r"^[A-Z]+[0-9]+[A-Z]*$")


def normalize_ref(value: str) -> str:
    """'NH 717A;nh10' -> 'NH717A;NH10': uppercase, no spaces, ';'-separated, order kept."""
    parts = [re.sub(r"\s+", "", p).upper() for p in (value or "").split(";")]
    return ";".join(p for p in parts if p)


def ref_like(ref: str) -> str:
    """LIKE pattern matching a normalized ref inside RoadEdge.ref ('NH10' also matches 'NH31;NH10')."""
    return f"%;{ref};%"


def overpass_ref_regex(refs) -> str:
    """Overpass regex matching any of the refs, tolerating 'NH 10' vs 'NH10' and ';'-lists."""
    alternatives = "|".join(re.sub(r"^([A-Z]+)(\d)", r"\1 ?\2", r) for r in refs)
    return f"^(.*;)? *({alternatives}) *(;.*)?$"


@dataclass(frozen=True)
class Landmark:
    name: str
    lon: float
    lat: float
    approximate: bool = False


@dataclass(frozen=True)
class Route:
    key: str
    ref: str
    role: str
    landmarks: tuple


@dataclass(frozen=True)
class Closure:
    name: str
    block_sections: tuple
    expect_ref: str


@dataclass(frozen=True)
class Checks:
    origin: Landmark
    destination: Landmark
    main_ref: str
    main_ref_share_min: float
    reference_km_min: float
    reference_km_max: float
    reference_note: str
    closures: tuple


@dataclass(frozen=True)
class CorridorSpec:
    slug: str
    name: str
    bbox: dict
    guide_refs: tuple
    buffer_km: float
    highway_classes: tuple
    routes: tuple
    checks: Checks | None
    path: Path


def _landmark(d) -> Landmark:
    return Landmark(d["name"], float(d["lon"]), float(d["lat"]), bool(d.get("approximate", False)))


def load_spec(slug_or_path) -> CorridorSpec:
    path = Path(slug_or_path)
    if not path.suffix:
        path = Path(settings.PIPELINE_DIR) / "corridors" / f"{slug_or_path}.json"
    if not path.exists():
        raise FileNotFoundError(f"No corridor spec at {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))

    refs = [normalize_ref(r) for r in raw["guide_refs"]]
    routes = []
    for r in raw["routes"]:
        ref = normalize_ref(r["ref"])
        if r["role"] not in ("MAIN", "ALTERNATE"):
            raise ValueError(f"{path.name}: route {r['key']} has unknown role {r['role']}")
        routes.append(Route(r["key"], ref, r["role"], tuple(_landmark(lm) for lm in r["landmarks"])))
    for ref in refs + [r.ref for r in routes]:
        if not REF_RX.match(ref):
            raise ValueError(f"{path.name}: unexpected ref format {ref!r}")

    checks = None
    if c := raw.get("checks"):
        checks = Checks(
            origin=_landmark(c["origin"]),
            destination=_landmark(c["destination"]),
            main_ref=normalize_ref(c["main_ref"]),
            main_ref_share_min=float(c.get("main_ref_share_min", 0.8)),
            reference_km_min=float(c["reference_km"]["min"]),
            reference_km_max=float(c["reference_km"]["max"]),
            reference_note=c["reference_km"].get("note", ""),
            closures=tuple(
                Closure(x["name"], tuple(x["block_sections"]), normalize_ref(x["expect_ref"]))
                for x in c.get("closures", [])
            ),
        )

    return CorridorSpec(
        slug=raw["slug"],
        name=raw["name"],
        bbox=raw["bbox"],
        guide_refs=tuple(refs),
        buffer_km=float(raw["buffer_km"]),
        highway_classes=tuple(raw["highway_classes"]),
        # Main routes first, so they claim shared stretches before alternates do.
        routes=tuple(sorted(routes, key=lambda r: r.role != "MAIN")),
        checks=checks,
        path=path,
    )
