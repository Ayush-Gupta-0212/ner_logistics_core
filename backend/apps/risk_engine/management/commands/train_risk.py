"""Train and evaluate risk v1 against v0; write the model, its metadata and the model card.

    python manage.py load_landslides
    python manage.py train_risk [--card ..\\docs\\model_card_risk_v1.md]

Needs internet once (ERA5 rainfall per section, cached in data\\weather_archive). See apps/risk_engine/ml.py.
"""

import json
from datetime import date
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.risk_engine import ml
from apps.risk_engine.models import LandslideEvent
from apps.risk_engine.services import terrain_features

YEARS = range(2007, 2018)  # the catalog's coverage
TEST_FROM = 2015
PARAMS = {
    "objective": "binary", "learning_rate": 0.03, "num_leaves": 7, "min_data_in_leaf": 60, "feature_fraction": 0.9,
    "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 5.0, "monotone_constraints": ml.MONOTONE,
    "monotone_constraints_method": "advanced", "verbose": -1, "seed": 26002,
}
ROUNDS = 300


def at_budget(y: np.ndarray, score: np.ndarray, share: float) -> dict:
    """Recall and precision when the top `share` of section-days are flagged (the same alert budget for both)."""
    cut = np.quantile(score, 1 - share)
    flagged = score >= cut
    tp = int((flagged & (y == 1)).sum())
    return {"recall": round(tp / max(1, int(y.sum())), 3), "precision": round(tp / max(1, int(flagged.sum())), 4),
            "flagged_share": share}


class Command(BaseCommand):
    help = "Train risk v1 (LightGBM) on landslide history and ERA5 rainfall; compare with v0; write the model card."

    def add_arguments(self, parser):
        parser.add_argument("--card", type=Path, default=Path(settings.REPO_DIR) / "docs" / "model_card_risk_v1.md")

    def handle(self, *args, **opts):
        import lightgbm as lgb
        from sklearn.metrics import average_precision_score, roc_auc_score

        if not LandslideEvent.objects.exists():
            raise CommandError("No landslide events: run manage.py load_landslides first")
        terrain = terrain_features()
        self.stdout.write("Building section-days (rainfall from the ERA5 archive, cached after the first run)...")
        data = ml.build_dataset(terrain, YEARS, log=self.stdout.write)
        X, y, years = data.X, data.y, data.years
        train, test = years < TEST_FROM, years >= TEST_FROM
        self.stdout.write(f"{len(y)} section-days; {int(y.sum())} with a landslide "
                          f"({int(y[train].sum())} train {YEARS.start}-{TEST_FROM - 1}, {int(y[test].sum())} test {TEST_FROM}-{YEARS.stop - 1})")
        if y[train].sum() < 10 or y[test].sum() < 5:
            raise CommandError("Too few landslide days to train and test honestly")

        params = {**PARAMS, "scale_pos_weight": float((y[train] == 0).sum() / max(1, y[train].sum()))}
        model = lgb.train(params, lgb.Dataset(X[train], y[train], feature_name=ml.FEATURES), ROUNDS)
        p1, p0 = model.predict(X[test]), ml.v0_scores(X[test])
        base_rate = float(y[test].mean())
        metrics = {
            "test_years": f"{TEST_FROM}-{YEARS.stop - 1}",
            "test_rows": int(test.sum()), "test_positives": int(y[test].sum()), "base_rate": round(base_rate, 5),
            "v1": {"pr_auc": round(float(average_precision_score(y[test], p1)), 4),
                   "roc_auc": round(float(roc_auc_score(y[test], p1)), 3), "at_top_3pct": at_budget(y[test], p1, 0.03),
                   "at_top_10pct": at_budget(y[test], p1, 0.10)},
            "v0": {"pr_auc": round(float(average_precision_score(y[test], p0)), 4),
                   "roc_auc": round(float(roc_auc_score(y[test], p0)), 3), "at_top_3pct": at_budget(y[test], p0, 0.03),
                   "at_top_10pct": at_budget(y[test], p0, 0.10)},
        }
        shipped = metrics["v1"]["pr_auc"] > metrics["v0"]["pr_auc"]
        importance = dict(zip(ml.FEATURES, (float(v) for v in model.feature_importance("gain"))))

        # The served model is refit on every year with the same settings; the test numbers above are its honest
        # estimate (they come from a model that never saw 2015-2017).
        params["scale_pos_weight"] = float((y == 0).sum() / max(1, y.sum()))
        final = lgb.train(params, lgb.Dataset(X, y, feature_name=ml.FEATURES), ROUNDS)
        quantiles = np.quantile(final.predict(X), np.linspace(0, 1, 1001)).tolist()
        version = f"v1-lgbm-{timezone.localdate():%Y%m%d}"
        out = ml.model_dir()
        out.mkdir(parents=True, exist_ok=True)
        final.save_model(str(out / "risk_v1.txt"))
        meta = {
            "version": version, "trained_at": timezone.now().isoformat(), "shipped": shipped, "features": ml.FEATURES,
            "monotone": ml.MONOTONE, "params": {k: v for k, v in params.items() if k != "monotone_constraints"},
            "rounds": ROUNDS, "years": f"{YEARS.start}-{YEARS.stop - 1}", "rows": int(len(y)), "positives": int(y.sum()),
            "metrics": metrics, "gain_importance": importance, "quantiles": quantiles,
            "levels": {"medium_index": ml.MEDIUM_INDEX, "high_index": ml.HIGH_INDEX},
        }
        (out / "risk_v1.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        opts["card"].parent.mkdir(parents=True, exist_ok=True)
        opts["card"].write_text(self.card(meta, data), encoding="utf-8")

        v1, v0 = metrics["v1"], metrics["v0"]
        self.stdout.write(f"PR-AUC on {metrics['test_years']}: v1 {v1['pr_auc']} vs v0 {v0['pr_auc']} (base rate {base_rate:.4f})")
        self.stdout.write(f"Recall flagging the top 3% of section-days: v1 {v1['at_top_3pct']['recall']} vs v0 {v0['at_top_3pct']['recall']}")
        style = self.style.SUCCESS if shipped else self.style.WARNING
        self.stdout.write(style(f"{'Shipped' if shipped else 'NOT shipped (v0 stays)'}: {version} -> {out}"))
        self.stdout.write(f"Model card: {opts['card']}")

    @staticmethod
    def card(meta: dict, data) -> str:
        m = meta["metrics"]
        v1, v0 = m["v1"], m["v0"]
        imp = sorted(meta["gain_importance"].items(), key=lambda kv: -kv[1])
        total = sum(v for _, v in imp) or 1
        decision = ("**Shipped.** v1 beats v0 on held-out years, so the risk layer uses v1." if meta["shipped"] else
                    "**Not shipped.** v1 did not beat v0 on held-out years, so the risk layer keeps v0.")
        lines = [
            "# Model card: disruption risk v1",
            "",
            f"*Generated by `manage.py train_risk` on {date.today():%d %b %Y}. Version `{meta['version']}`.*",
            "",
            "## What it predicts",
            "",
            "The chance that a recorded landslide hits a corridor section **today or tomorrow**, given rainfall and terrain.",
            "The Control Tower shows it as a percentile index: **0.97 means riskier than 97% of pre-monsoon and monsoon "
            "section-days on record**. HIGH is the top 3%, MEDIUM the top 15%.",
            "**Advisory only.** The score never changes road status. Field reports and the control room do.",
            "",
            "## Data",
            "",
            f"- **Labels:** NASA Global Landslide Catalog (Kirschbaum et al. 2010, 2015). These are events in North-East India from {meta['years']}.",
            "  A section-day is positive if a landslide was recorded within max(2 km, the event's location accuracy) of the section.",
            f"  That gives **{meta['positives']} positive section-days out of {meta['rows']:,}** (April to October, 28 sections).",
            "- **Rainfall:** ERA5 daily precipitation at each section's midpoint, from the Open-Meteo historical archive.",
            "- **Terrain:** 90th-percentile grade, bendiness and relief of the section, from OpenStreetMap and the Copernicus GLO-30 DEM.",
            "",
            "## Inputs",
            "",
            "| Feature | Meaning | Constraint |",
            "|---|---|---|",
            "| rain_past_72h_mm | rain on the day and the two before | risk can only rise with it |",
            "| rain_next_24h_mm | next day's rain (a forecast at serving time; the actual value in training) | rises |",
            "| rain_past_30d_mm | rain over the last 30 days (wet ground) | rises |",
            "| grade_p90_pct | 90th-percentile road grade in the section | rises |",
            "| bend_deg_per_km | how winding the road is | free |",
            "| relief_m | height range along the section | rises |",
            f"| past_landslides | catalogued landslides within {ml.NEARBY_KM} km before that day | rises |",
            "",
            "## Method",
            "",
            f"- The model is LightGBM gradient-boosted trees: {meta['rounds']} rounds, 7 leaves, monotone constraints as above.",
            "  Positives are weighted up to balance the classes.",
            f"- **Split by year:** the model is trained on {YEARS.start}–{TEST_FROM - 1} and tested on {m['test_years']}.",
            "  No day from the test years is seen in training.",
            "- The served model is refit on all years with the same settings.",
            "- Explanations come from LightGBM's per-prediction feature contributions (SHAP values for trees).",
            "",
            "## Results on held-out years",
            "",
            f"{m['test_rows']:,} section-days with {m['test_positives']} landslide days; the base rate is {m['base_rate']:.4f}.",
            "",
            "| | PR-AUC | ROC-AUC | Recall, top 3% flagged | Precision, top 3% | Recall, top 10% |",
            "|---|---|---|---|---|---|",
            f"| **v1 (trained)** | {v1['pr_auc']} | {v1['roc_auc']} | {v1['at_top_3pct']['recall']} | {v1['at_top_3pct']['precision']} | {v1['at_top_10pct']['recall']} |",
            f"| v0 (hand-set heuristic) | {v0['pr_auc']} | {v0['roc_auc']} | {v0['at_top_3pct']['recall']} | {v0['at_top_3pct']['precision']} | {v0['at_top_10pct']['recall']} |",
            f"| random | {m['base_rate']:.4f} | 0.5 | 0.03 | {m['base_rate']:.4f} | 0.10 |",
            "",
            decision,
            "",
            "**What drives the model** (share of total gain): "
            + ", ".join(f"{k} {v / total:.0%}" for k, v in imp) + ".",
            "",
            "## Limits",
            "",
            "- **Labels are thin and biased toward reported events.** The catalog comes from news and reports, so remote or",
            "  small slides are missing. Precision is low in absolute terms: most flagged days have no recorded landslide.",
            "  Read the score as a ranking for attention, not a probability.",
            "- **The forecast stand-in.** Training used the next day's *actual* rain in place of a forecast. Live forecasts",
            "  are noisier, so live skill will be somewhat lower.",
            "- **ERA5 is coarse** (about 25-30 km cells) and smooths local cloudbursts.",
            "- **Soil moisture is not used.** The live sensor (0-1 cm) and the archive (0-7 cm) are not the same quantity.",
            "- **Retraining.** Re-run `load_landslides` and `train_risk` when newer inventories (for example GSI Bhukosh) are added.",
            "",
        ]
        return "\n".join(lines)
