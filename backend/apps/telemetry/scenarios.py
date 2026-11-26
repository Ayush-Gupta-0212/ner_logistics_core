"""Scenario engine: scripted, presenter-driven demo timelines (pipeline/scenarios/<name>.yaml).

A scenario has a fleet (loaded into the simulator), telecom dead zones, camera bookmarks and numbered steps.
Each step's actions go through the same services as real data (status events, weather + risk scoring), tagged
with the scenario name so reset() can remove exactly what the scenario created.

Step action types:
  status: {section, status, reason?, max_weight_t?, one_lane?, source?}   road status via apply_status_event
  rain:   {sections: [...] | "all", past_72h_mm, next_24h_mm?, past_30d_mm?, soil_moisture?}   then risk is re-scored
  alert:  {severity, text}                                                 pushed to the alert feed
  camera: {name}                                                           tells screens to fly to a bookmark
  speed:  {speed}                                                          simulation speed (sim s per real s)
  report: {section, reporter, incident?, impact?, note?, at?: [lon, lat]}   a simulated field report through the
          incidents pipeline (it can open, corroborate and verify a disruption, like a real one)
  clear:  {section, reason?}                                               control room clears the section's open
          disruptions (reopening the road), or sets it OPEN if none is open
"""

import uuid
from pathlib import Path

import yaml
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.models import User
from apps.core.realtime import next_seq, publish
from apps.gis_network.models import CorridorSection, StatusEvent
from apps.gis_network.services import apply_status_event, reset_scenario_events
from apps.incidents import services as incidents
from apps.incidents.models import Disruption
from apps.risk_engine.models import SectionRisk, WeatherSample
from apps.risk_engine.services import compute_risk

from .models import Trip
from .state import SCENARIO_KEY, send_command

BASELINE = "baseline"


def scenario_dir() -> Path:
    return Path(settings.PIPELINE_DIR) / "scenarios"


def load_scenario(name: str) -> dict:
    path = scenario_dir() / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"No scenario {name!r} in {scenario_dir()}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["name"] = name
    data.setdefault("steps", [])
    return data


def list_scenarios() -> list[dict]:
    out = []
    for path in sorted(scenario_dir().glob("*.yaml")):
        data = load_scenario(path.stem)
        if data.get("hidden"):
            continue
        out.append({"name": path.stem, "title": data["title"], "corridor": data.get("corridor"),
                    "description": data.get("description", ""), "steps": [s["title"] for s in data["steps"]],
                    "trucks": len(data.get("fleet", []))})
    return out


def active() -> dict | None:
    return cache.get(SCENARIO_KEY)


def fleet_spec(data: dict) -> dict:
    return {
        "scenario": "" if data["name"] == BASELINE else data["name"],
        "speed": data.get("speed", 60),
        "start_time": str(data["start_time"]) if data.get("start_time") else None,
        "dead_zones": data.get("dead_zones", []),
        "trips": [{**t, "corridor": t.get("corridor", data.get("corridor"))} for t in data.get("fleet", [])],
    }


def load_baseline():
    send_command("load", fleet=fleet_spec(load_scenario(BASELINE)))


def start(name: str, actor=None) -> dict:
    data = load_scenario(name)
    reset(name, reload_baseline=False)
    send_command("load", fleet=fleet_spec(data))
    state = {"name": name, "title": data["title"], "corridor": data.get("corridor"), "step": 0,
             "steps": [s["title"] for s in data["steps"]], "cameras": data.get("cameras", {}),
             "started_at": timezone.now().isoformat()}
    cache.set(SCENARIO_KEY, state, None)
    if data["steps"]:
        apply_step(data, 0, actor)
    return state


def step(name: str, actor=None) -> dict:
    state = active()
    if not state or state["name"] != name:
        raise ValueError(f"Scenario {name!r} isn't running; start it first")
    data = load_scenario(name)
    if state["step"] + 1 >= len(data["steps"]):
        return state
    state["step"] += 1
    cache.set(SCENARIO_KEY, state, None)
    apply_step(data, state["step"], actor)
    return state


def _sections(data: dict, which) -> list[CorridorSection]:
    qs = CorridorSection.objects.select_related("corridor").filter(corridor__slug=data.get("corridor"))
    return list(qs if which == "all" else qs.filter(slug__in=which))


def apply_step(data: dict, index: int, actor=None):
    current = data["steps"][index]
    name = data["name"]
    rained = False
    for action in current.get("actions", []):
        kind = action["type"]
        if kind == "status":
            section = _sections(data, [action["section"]])[0]
            apply_status_event(
                section, action["status"], source=action.get("source", StatusEvent.Source.FIELD), scenario=name,
                reason=action.get("reason", ""), max_weight_t=action.get("max_weight_t"),
                one_lane=action.get("one_lane", False), actor=actor,
            )
        elif kind == "rain":
            rained = True
            now = timezone.now()
            for section in _sections(data, action["sections"]):
                WeatherSample.objects.create(
                    section=section, source=WeatherSample.Source.SCENARIO, scenario=name, observed_at=now,
                    rain_past_72h_mm=action["past_72h_mm"], rain_next_24h_mm=action.get("next_24h_mm", 0),
                    rain_next_72h_mm=action.get("next_72h_mm", action.get("next_24h_mm", 0)),
                    soil_moisture=action.get("soil_moisture"), rain_past_30d_mm=action.get("past_30d_mm"),
                )
        elif kind == "alert":
            publish("alert.raised", {"alert_id": f"scenario-{next_seq()}", "severity": action.get("severity", "INFO"),
                                     "text": action["text"], "scenario": name})
        elif kind == "camera":
            publish("scenario.camera", {"camera": action["name"], "view": data.get("cameras", {}).get(action["name"])})
        elif kind == "speed":
            send_command("speed", speed=action["speed"])
        elif kind == "report":
            section = _sections(data, [action["section"]])[0]
            lon, lat = action.get("at") or incidents.section_point(section)
            incidents.create_report(None, {
                "client_uuid": uuid.uuid4(), "type": action.get("incident", "LANDSLIDE"),
                "impact": action.get("impact", "BLOCKED"), "lon": lon, "lat": lat, "accuracy_m": 12,
                "captured_at": timezone.now(), "note": action.get("note", ""),
            }, scenario=name, simulated=True, reporter_role=User.Role.FIELD_OFFICER, reporter_label=action["reporter"])
        elif kind == "clear":
            section = _sections(data, [action["section"]])[0]
            open_ones = Disruption.objects.filter(section=section, status__in=[Disruption.Status.REPORTED, Disruption.Status.VERIFIED])
            if open_ones.exists():
                for disruption in open_ones:
                    incidents.close(disruption, user=actor, reason=action.get("reason", ""))
            else:
                apply_status_event(section, "OPEN", source=StatusEvent.Source.CONTROL_ROOM, scenario=name,
                                   reason=action.get("reason", ""), actor=actor)
        else:
            raise ValueError(f"Unknown scenario action {kind!r}")
    if rained:
        compute_risk(scenario=name, log=lambda *a: None)
    publish("scenario.tick", {"scenario": name, "title": data["title"], "step": index, "of_steps": len(data["steps"]),
                              "steps": [s["title"] for s in data["steps"]], "cameras": data.get("cameras", {}),
                              "step_title": current["title"], "narration": current.get("narration", ""), "active": True})


def reset(name: str, reload_baseline: bool = True) -> int:
    """Remove everything the scenario created and return to the baseline fleet."""
    incidents.reset_scenario_incidents(name)
    removed = reset_scenario_events(name)
    WeatherSample.objects.filter(scenario=name).delete()
    SectionRisk.objects.filter(scenario=name).delete()
    Trip.objects.filter(scenario=name).delete()
    cache.delete(SCENARIO_KEY)
    if reload_baseline:
        load_baseline()
    publish("network.refresh", {"reason": f"scenario {name} reset"})
    publish("scenario.tick", {"scenario": name, "step": -1, "of_steps": 0, "active": False, "step_title": "Reset"})
    return removed
