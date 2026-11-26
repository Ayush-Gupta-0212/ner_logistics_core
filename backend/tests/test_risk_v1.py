"""Phase 6: risk v1 is served only when shipped, explains its scores, and falls back to v0 otherwise."""

import json

import numpy as np
import pytest
from django.utils import timezone

from apps.risk_engine import ml
from apps.risk_engine.models import SectionRisk, WeatherSample
from apps.risk_engine.services import compute_risk

from .conftest import build_grid


@pytest.fixture
def grid(transactional_db):
    return build_grid()


def write_model(directory, shipped=True):
    """A tiny LightGBM model where landslides follow 72 h rainfall, saved like train_risk does."""
    import lightgbm as lgb

    rng = np.random.default_rng(1)
    X = rng.uniform(0, 1, size=(4000, len(ml.FEATURES))) * [300, 150, 800, 20, 600, 1500, 10]
    y = (X[:, 0] + rng.normal(0, 30, len(X)) > 240).astype(int)
    booster = lgb.train({"objective": "binary", "verbose": -1, "num_leaves": 7, "monotone_constraints": ml.MONOTONE},
                        lgb.Dataset(X, y, feature_name=ml.FEATURES), 60)
    directory.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(directory / "risk_v1.txt"))
    quantiles = np.quantile(booster.predict(X), np.linspace(0, 1, 1001)).tolist()
    (directory / "risk_v1.json").write_text(json.dumps({"version": "v1-test", "shipped": shipped, "quantiles": quantiles}))


@pytest.fixture
def pipeline_dir(settings, tmp_path):
    settings.PIPELINE_DIR = tmp_path
    ml._load.cache_clear()
    yield tmp_path
    ml._load.cache_clear()


def rain(section, past_72h, next_24h=0.0, past_30d=None):
    WeatherSample.objects.create(section=section, source=WeatherSample.Source.SCENARIO, observed_at=timezone.now(),
                                 rain_past_72h_mm=past_72h, rain_next_24h_mm=next_24h, rain_past_30d_mm=past_30d)


def test_heuristic_when_there_is_no_model(grid, pipeline_dir):
    assert ml.shipped_model() is None
    risks = compute_risk(grid.id, log=lambda *a: None)
    assert risks and {r.model_version for r in risks} == {"v0-heuristic"}


def test_unshipped_model_is_not_used(grid, pipeline_dir):
    write_model(pipeline_dir / "models", shipped=False)
    assert ml.shipped_model() is None
    assert {r.model_version for r in compute_risk(grid.id, log=lambda *a: None)} == {"v0-heuristic"}


def test_shipped_model_scores_and_explains(grid, pipeline_dir):
    write_model(pipeline_dir / "models")
    sections = list(grid.sections.order_by("seq"))
    rain(sections[0], 290, 60, 600)  # very wet
    rain(sections[1], 5, 0, 40)  # dry
    risks = {r.section_id: r for r in compute_risk(grid.id, log=lambda *a: None)}
    wet, dry = risks[sections[0].id], risks[sections[1].id]
    assert wet.model_version == "v1-test"
    assert wet.score >= 0.9 > 0.5 > dry.score  # percentile index among the training section-days
    assert wet.level != SectionRisk.Level.LOW and dry.level == SectionRisk.Level.LOW
    assert any("rain 290 mm in 72 h" in f for f in wet.factors)
    assert 0 <= dry.score <= 1 and "model_probability" in wet.inputs


def test_missing_30_day_rain_is_tolerated(grid, pipeline_dir):
    write_model(pipeline_dir / "models")
    rain(grid.sections.order_by("seq").first(), 250)  # a scenario sample without 30-day rain
    assert all(0 <= r.score <= 1 for r in compute_risk(grid.id, log=lambda *a: None))


def test_levels_and_phrases():
    assert ml.level_for_index(0.99) == "HIGH" and ml.level_for_index(0.9) == "MEDIUM" and ml.level_for_index(0.5) == "LOW"
    assert ml.phrase("past_landslides", {"past_landslides": 1}) == "1 past landslide recorded within 3 km"
    assert ml.phrase("rain_past_30d_mm", {"rain_past_30d_mm": None}) == ""
