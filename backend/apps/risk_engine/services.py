"""Disruption risk v0: a transparent heuristic per corridor section (Phase 3).

score = sigmoid(-3.2 + 2.2*rain + 1.2*grade + 0.6*bends + 0.6*relief + 0.8*soil), where each term is a capped
ratio against a fixed reference (so scores don't shift when other sections change):
  rain   = (rain in the past 72 h + 0.7 x forecast for the next 24 h) / 150 mm      (cap 2)
  grade  = 90th-percentile edge grade in the section / 15 %                        (cap 1.5)
  bends  = length-weighted heading change / 400 deg per km                         (cap 1.5)
  relief = highest minus lowest point of the section / 800 m                       (cap 1.5)
  soil   = (top-soil moisture - 0.25) / 0.2 m3/m3                                  (0..1.5)
Levels: LOW < 0.3 <= MEDIUM < 0.7 <= HIGH. The weights are hand-set, not trained.

Risk v1 (Phase 6, apps/risk_engine/ml.py) is a trained model. compute_risk uses it when its artifact exists and it beat v0
on held-out years (pipeline/models/risk_v1.json says `shipped`); otherwise v0. See docs/model_card_risk_v1.md.
Risk is advisory: it raises alerts and can be shown on routes, but never changes road status by itself.
"""

import json
import math
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.db import connection, transaction
from django.utils import timezone

from apps.gis_network.models import CorridorSection, RoadEdge, RoadVertex

from .models import SectionRisk, WeatherSample

MODEL_VERSION = "v0-heuristic"
WEIGHTS = {"rain": 2.2, "grade": 1.2, "bends": 0.6, "relief": 0.6, "soil": 0.8}
BIAS = -3.2
LOW_MAX, MEDIUM_MAX = 0.3, 0.7
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


def level_for(score: float) -> str:
    if score < LOW_MAX:
        return SectionRisk.Level.LOW
    if score < MEDIUM_MAX:
        return SectionRisk.Level.MEDIUM
    return SectionRisk.Level.HIGH


# ---------------------------------------------------------------- inputs


def terrain_features(corridor_id: int | None = None) -> dict[int, dict]:
    """Per-section grade, bendiness and relief from the built network."""
    edge, vertex = RoadEdge._meta.db_table, RoadVertex._meta.db_table
    where = "WHERE e.section_id IS NOT NULL" + (" AND e.corridor_id = %s" if corridor_id else "")
    with connection.cursor() as cur:
        cur.execute(
            f"""SELECT e.section_id,
                       COALESCE(percentile_cont(0.9) WITHIN GROUP (ORDER BY e.slope_pct), 0),
                       COALESCE(sum(e.turn_deg_per_km * e.length_m) / NULLIF(sum(e.length_m) FILTER (WHERE e.turn_deg_per_km IS NOT NULL), 0), 0),
                       COALESCE(max(GREATEST(vs.elevation_m, vt.elevation_m)) - min(LEAST(vs.elevation_m, vt.elevation_m)), 0)
                FROM {edge} e
                LEFT JOIN {vertex} vs ON vs.id = e.source LEFT JOIN {vertex} vt ON vt.id = e.target
                {where} GROUP BY e.section_id""",
            [corridor_id] if corridor_id else [],
        )
        return {sid: {"grade_p90_pct": g, "bend_deg_per_km": b, "relief_m": r} for sid, g, b, r in cur.fetchall()}


def latest_weather(section_ids) -> dict[int, WeatherSample]:
    out = {}
    for w in WeatherSample.objects.filter(section_id__in=list(section_ids)).order_by("section_id", "-observed_at"):
        out.setdefault(w.section_id, w)
    return out


def fetch_open_meteo(sections, *, log=print) -> int:
    """Store live rainfall for each section's midpoint (one request per 50 sections). Returns samples stored."""
    sections = list(sections)
    stored = 0
    for start in range(0, len(sections), 50):
        batch = sections[start:start + 50]
        mids = [s.geom.point_on_surface for s in batch]
        params = {
            "latitude": ",".join(f"{p.y:.4f}" for p in mids),
            "longitude": ",".join(f"{p.x:.4f}" for p in mids),
            "hourly": "precipitation,soil_moisture_0_to_1cm",
            "past_days": 31,  # 30-day antecedent rain is a risk v1 input
            "forecast_days": 3,
            "timezone": "GMT",
        }
        url = OPEN_METEO_URL + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "ner-logistics/0.1 (SIH26002 prototype)"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        results = data if isinstance(data, list) else [data]
        now = timezone.now()
        for section, result in zip(batch, results):
            hourly = result["hourly"]
            times = [datetime.fromisoformat(t).replace(tzinfo=dt_timezone.utc) for t in hourly["time"]]
            rain = [r or 0.0 for r in hourly["precipitation"]]
            soil = hourly.get("soil_moisture_0_to_1cm") or []
            past = sum(r for t, r in zip(times, rain) if now - timedelta(hours=72) <= t <= now)
            next24 = sum(r for t, r in zip(times, rain) if now < t <= now + timedelta(hours=24))
            next72 = sum(r for t, r in zip(times, rain) if now < t <= now + timedelta(hours=72))
            past30 = sum(r for t, r in zip(times, rain) if now - timedelta(days=30) <= t <= now)
            current_soil = next((s for t, s in sorted(zip(times, soil), key=lambda x: abs((x[0] - now).total_seconds()))
                                 if s is not None), None)
            WeatherSample.objects.create(
                section=section, source=WeatherSample.Source.OPEN_METEO, observed_at=now,
                rain_past_72h_mm=round(past, 1), rain_next_24h_mm=round(next24, 1), rain_next_72h_mm=round(next72, 1),
                rain_past_30d_mm=round(past30, 1),
                soil_moisture=current_soil,
            )
            stored += 1
    log(f"  stored live rainfall for {stored} section(s) from Open-Meteo")
    return stored


# ---------------------------------------------------------------- scoring


def score_section(terrain: dict, weather: WeatherSample | None) -> tuple[float, list[str], dict]:
    rain_past = weather.rain_past_72h_mm if weather else 0.0
    rain_next = weather.rain_next_24h_mm if weather else 0.0
    soil = weather.soil_moisture if weather and weather.soil_moisture is not None else None
    terms = {
        "rain": min((rain_past + 0.7 * rain_next) / 150, 2.0),
        "grade": min(terrain["grade_p90_pct"] / 15, 1.5),
        "bends": min(terrain["bend_deg_per_km"] / 400, 1.5),
        "relief": min(terrain["relief_m"] / 800, 1.5),
        "soil": max(0.0, min((soil - 0.25) / 0.2, 1.5)) if soil is not None else 0.0,
    }
    logit = BIAS + sum(WEIGHTS[k] * v for k, v in terms.items())
    score = 1 / (1 + math.exp(-logit))
    phrases = {
        "rain": f"rain {rain_past:.0f} mm in 72 h" + (f" + {rain_next:.0f} mm forecast" if rain_next >= 1 else ""),
        "grade": f"steep grades (p90 {terrain['grade_p90_pct']:.0f}%)",
        "bends": f"winding road ({terrain['bend_deg_per_km']:.0f}°/km)",
        "relief": f"relief {terrain['relief_m']:.0f} m",
        "soil": f"saturated soil ({soil:.2f} m³/m³)" if soil is not None else "",
    }
    contributions = sorted(((WEIGHTS[k] * v, k) for k, v in terms.items() if v > 0.05), reverse=True)
    factors = [phrases[k] for _, k in contributions[:3] if phrases[k]]
    inputs = {**{k: round(v, 3) for k, v in terms.items()}, "rain_past_72h_mm": rain_past, "rain_next_24h_mm": rain_next,
              "soil_moisture": soil, **{k: round(v, 1) for k, v in terrain.items()}}
    return score, factors, inputs


def score_section_v1(model, terrain: dict, weather: WeatherSample | None, past_landslides: int):
    """Risk v1: percentile index (0..1) among monsoon section-days on record, level, and the top reasons."""
    from . import ml

    features = {
        "rain_past_72h_mm": weather.rain_past_72h_mm if weather else 0.0,
        "rain_next_24h_mm": weather.rain_next_24h_mm if weather else 0.0,
        "rain_past_30d_mm": weather.rain_past_30d_mm if weather else None,
        **terrain,
        "past_landslides": past_landslides,
    }
    prob, index, contributions = model.explain(features)
    factors = [p for f, c in contributions if c > 0.05 and (p := ml.phrase(f, features))][:3]
    inputs = {**{k: (round(v, 1) if isinstance(v, float) else v) for k, v in features.items()},
              "model_probability": round(prob, 5), "contributions": {f: round(c, 3) for f, c in contributions}}
    return index, ml.level_for_index(index), factors, inputs


@transaction.atomic
def compute_risk(corridor_id: int | None = None, *, scenario: str = "", log=print) -> list[SectionRisk]:
    """Score every section from the latest weather and the network terrain; publish risk.updated."""
    from apps.core.realtime import publish_on_commit

    sections = CorridorSection.objects.all().select_related("corridor")
    if corridor_id:
        sections = sections.filter(corridor_id=corridor_id)
    terrain = terrain_features(corridor_id)
    weather = latest_weather(s.id for s in sections)
    from . import ml

    model = ml.shipped_model()
    history = ml.nearby_history() if model else {}
    now = timezone.now()
    risks = []
    for section in sections:
        t = terrain.get(section.id, {"grade_p90_pct": 0, "bend_deg_per_km": 0, "relief_m": 0})
        if model:
            score, level, factors, inputs = score_section_v1(model, t, weather.get(section.id), len(history.get(section.id, [])))
            version = model.version
        else:
            score, factors, inputs = score_section(t, weather.get(section.id))
            level, version = level_for(score), MODEL_VERSION
        risks.append(SectionRisk(
            section=section, valid_at=now, score=round(score, 3), level=level, factors=factors,
            inputs=inputs, model_version=version, scenario=scenario,
        ))
    SectionRisk.objects.bulk_create(risks)
    high = [r for r in risks if r.level == SectionRisk.Level.HIGH]
    log(f"  scored {len(risks)} section(s): {len(high)} high")
    publish_on_commit("risk.updated", {
        "valid_at": now.isoformat(),
        "model_version": risks[0].model_version if risks else MODEL_VERSION,
        "sections": [{"section_id": r.section_id, "score": r.score, "level": r.level, "factors": r.factors} for r in risks],
    })
    return risks


def attach_risk(features: list[dict]) -> None:
    """Add the latest risk_score / risk_level / risk_factors to section GeoJSON features (in place)."""
    ids = [f["properties"]["id"] for f in features]
    latest = {}
    if ids:
        for r in SectionRisk.objects.filter(section_id__in=ids).order_by("section_id", "-valid_at", "-id").distinct("section_id"):
            latest[r.section_id] = r
    for f in features:
        r = latest.get(f["properties"]["id"])
        f["properties"]["risk_score"] = r.score if r else None
        f["properties"]["risk_level"] = r.level if r else None
        f["properties"]["risk_factors"] = r.factors if r else []
        f["properties"]["risk_valid_at"] = r.valid_at.isoformat() if r else None
        f["properties"]["risk_model"] = r.model_version if r else None
