"""Risk v1 (Phase 6): a trained landslide-disruption model per section-day, with per-score explanations.

Training data (manage.py train_risk):
  labels   NASA Global Landslide Catalog events (LandslideEvent) near each section: a section-day is positive if a
           landslide was recorded on that day or the next, within max(2 km, the event's location accuracy).
  rainfall ERA5 daily precipitation at the section's midpoint (Open-Meteo historical archive), cached in data/.
  terrain  the same grade / bendiness / relief as risk v0, from the built network.
Features (identical at inference, from WeatherSample + the network): see FEATURES.
Model: LightGBM, small trees, monotone in rainfall, terrain and landslide history (more rain never lowers risk).
Evaluation: trained on 2007-2014, tested on 2015-2017 (split by year, so no day leaks across), against v0 on the
same test days. Shipped only if it beats v0 on average precision (PR-AUC); otherwise v0 stays and the model card
says why. The served score is a percentile index: 0.97 means "riskier than 97% of monsoon section-days on record".
"""

import json
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
from django.conf import settings
from django.db import connection

from apps.gis_network.models import CorridorSection

from .models import LandslideEvent

FEATURES = ["rain_past_72h_mm", "rain_next_24h_mm", "rain_past_30d_mm", "grade_p90_pct", "bend_deg_per_km", "relief_m",
            "past_landslides"]
MONOTONE = [1, 1, 1, 1, 0, 1, 1]
SEASON_MONTHS = range(4, 11)  # April to October: pre-monsoon and monsoon
NEARBY_KM = 3  # "past landslides nearby" radius
MEDIUM_INDEX, HIGH_INDEX = 0.85, 0.97  # percentile-index levels for v1 (HIGH = top 3% of section-days)
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def model_dir() -> Path:
    """Trained artifacts are small and committed (pipeline/models), so every laptop scores with the same model."""
    return Path(settings.PIPELINE_DIR) / "models"


# ---------------------------------------------------------------- data


def section_points() -> dict[int, tuple[float, float]]:
    return {s.id: (s.geom.point_on_surface.x, s.geom.point_on_surface.y) for s in CorridorSection.objects.all()}


def section_events(max_accuracy_km: float = 10.0) -> dict[int, list[tuple[date, float]]]:
    """Per section: (date, distance km) of catalogued landslides within max(2 km, location accuracy)."""
    with connection.cursor() as cur:
        cur.execute(
            f"""SELECT s.id, e.date, ST_Distance(s.geom::geography, e.point::geography) / 1000
                FROM {CorridorSection._meta.db_table} s JOIN {LandslideEvent._meta.db_table} e
                  ON ST_DWithin(s.geom::geography, e.point::geography, 1000 * GREATEST(2, COALESCE(e.location_accuracy_km, 99)))
                WHERE COALESCE(e.location_accuracy_km, 99) <= %s""",
            [max_accuracy_km],
        )
        out: dict[int, list] = {}
        for sid, d, km in cur.fetchall():
            out.setdefault(sid, []).append((d, km))
    return out


def nearby_history(as_of: date | None = None) -> dict[int, list[date]]:
    """Per section: dates of catalogued landslides within NEARBY_KM (located to 5 km or better)."""
    with connection.cursor() as cur:
        cur.execute(
            f"""SELECT s.id, e.date FROM {CorridorSection._meta.db_table} s JOIN {LandslideEvent._meta.db_table} e
                  ON ST_DWithin(s.geom::geography, e.point::geography, %s)
                WHERE COALESCE(e.location_accuracy_km, 99) <= 5""" + (" AND e.date < %s" if as_of else ""),
            [NEARBY_KM * 1000] + ([as_of] if as_of else []),
        )
        out: dict[int, list] = {}
        for sid, d in cur.fetchall():
            out.setdefault(sid, []).append(d)
    return out


def daily_rain(lon: float, lat: float, start: date, end: date, cache: Path) -> dict[date, float]:
    """ERA5 daily precipitation (mm) from the Open-Meteo archive, cached as JSON."""
    if not cache.exists():
        params = {"latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}", "start_date": start.isoformat(),
                  "end_date": end.isoformat(), "daily": "precipitation_sum", "timezone": "Asia/Kolkata"}
        req = urllib.request.Request(f"{ARCHIVE_URL}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": "ner-logistics/0.1 (SIH26002 prototype)"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.load(resp)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data["daily"]), encoding="utf-8")
    daily = json.loads(cache.read_text(encoding="utf-8"))
    return {date.fromisoformat(t): (v or 0.0) for t, v in zip(daily["time"], daily["precipitation_sum"])}


@dataclass
class Dataset:
    X: np.ndarray
    y: np.ndarray
    years: np.ndarray
    section_ids: np.ndarray
    days: list


def build_dataset(terrain: dict[int, dict], years: range, *, log=print) -> Dataset:
    """One row per section per season day: the features as they would have been known that day, and whether a
    catalogued landslide hit the section that day or the next."""
    points = section_points()
    labels = section_events()
    history = nearby_history()
    start, end = date(years.start, 1, 1), date(years.stop - 1, 12, 31)
    rows, ys, yrs, sids, days = [], [], [], [], []
    for sid, (lon, lat) in sorted(points.items()):
        rain = daily_rain(lon, lat, start - timedelta(days=31), end + timedelta(days=1),
                          Path(settings.DATA_DIR) / "weather_archive" / f"section-{sid}-{years.start}-{years.stop - 1}.json")
        event_days = {d for d, _ in labels.get(sid, [])}
        past = sorted(history.get(sid, []))
        t = terrain.get(sid, {"grade_p90_pct": 0.0, "bend_deg_per_km": 0.0, "relief_m": 0.0})
        d = start
        while d <= end:
            if d.month in SEASON_MONTHS:
                r = lambda k: rain.get(d - timedelta(days=k), 0.0)  # noqa: E731
                rows.append([
                    r(0) + r(1) + r(2), rain.get(d + timedelta(days=1), 0.0), sum(r(k) for k in range(30)),
                    t["grade_p90_pct"], t["bend_deg_per_km"], t["relief_m"], sum(1 for p in past if p < d),
                ])
                ys.append(1 if (d in event_days or d + timedelta(days=1) in event_days) else 0)
                yrs.append(d.year)
                sids.append(sid)
                days.append(d)
            d += timedelta(days=1)
        log(f"  section {sid}: {sum(1 for x in event_days if x.year in years)} landslide day(s)")
    return Dataset(np.array(rows, dtype=float), np.array(ys), np.array(yrs), np.array(sids), days)


def v0_scores(X: np.ndarray) -> np.ndarray:
    """Risk v0 on the same rows (no soil moisture in the archive, so that term is 0), for a fair comparison."""
    from .services import BIAS, WEIGHTS

    rain = np.minimum((X[:, 0] + 0.7 * X[:, 1]) / 150, 2.0)
    logit = (BIAS + WEIGHTS["rain"] * rain + WEIGHTS["grade"] * np.minimum(X[:, 3] / 15, 1.5)
             + WEIGHTS["bends"] * np.minimum(X[:, 4] / 400, 1.5) + WEIGHTS["relief"] * np.minimum(X[:, 5] / 800, 1.5))
    return 1 / (1 + np.exp(-logit))


# ---------------------------------------------------------------- serving


@dataclass
class TrainedModel:
    booster: object
    meta: dict

    @property
    def version(self) -> str:
        return self.meta["version"]

    def index(self, prob: float) -> float:
        """Percentile of this probability among the training section-days (0..1)."""
        q = self.meta["quantiles"]
        return float(np.interp(prob, q, np.linspace(0, 1, len(q))))

    def explain(self, features: dict) -> tuple[float, float, list[tuple[str, float]]]:
        """(probability, percentile index, [(feature, contribution in log-odds), ...] strongest first)."""
        x = np.array([[features.get(f) if features.get(f) is not None else np.nan for f in FEATURES]], dtype=float)
        prob = float(self.booster.predict(x)[0])
        contrib = self.booster.predict(x, pred_contrib=True)[0][: len(FEATURES)]
        ranked = sorted(zip(FEATURES, contrib), key=lambda kv: -kv[1])
        return prob, self.index(prob), [(f, float(c)) for f, c in ranked]


@lru_cache(maxsize=1)
def _load(path: str, mtime: float) -> TrainedModel | None:
    import lightgbm as lgb

    meta = json.loads(Path(path).with_suffix(".json").read_text(encoding="utf-8"))
    return TrainedModel(lgb.Booster(model_file=path), meta)


def shipped_model() -> TrainedModel | None:
    """The trained model if it exists and beat v0 on held-out years; otherwise None (v0 is used)."""
    path = model_dir() / "risk_v1.txt"
    meta_path = path.with_suffix(".json")
    if not path.exists() or not meta_path.exists():
        return None
    try:
        model = _load(str(path), path.stat().st_mtime)
    except Exception:  # unreadable artifact: fall back to the heuristic rather than fail scoring
        return None
    return model if model and model.meta.get("shipped") else None


def level_for_index(index: float) -> str:
    return "HIGH" if index >= HIGH_INDEX else "MEDIUM" if index >= MEDIUM_INDEX else "LOW"


def phrase(feature: str, f: dict) -> str:
    v = f.get(feature)
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return {
        "rain_past_72h_mm": f"rain {v:.0f} mm in 72 h",
        "rain_next_24h_mm": f"{v:.0f} mm forecast in 24 h",
        "rain_past_30d_mm": f"wet month: {v:.0f} mm in 30 days",
        "grade_p90_pct": f"steep grades (p90 {v:.0f}%)",
        "bend_deg_per_km": f"winding road ({v:.0f}°/km)",
        "relief_m": f"relief {v:.0f} m",
        "past_landslides": f"{v:.0f} past landslide{'s' if v != 1 else ''} recorded within {NEARBY_KM} km",
    }[feature]
