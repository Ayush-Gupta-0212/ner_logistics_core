"""Accessibility (Phase 7): who is cut off from a hospital right now, and how much longer their trip has become.

For each corridor, a multi-source Dijkstra on the in-memory road graph (graph_engine) gives every node its drive
time to the nearest hospital, once on the normal network (every road open) and once under current road status.
Settlements snapped to the graph then fall into:
  CUT_OFF   a hospital was reachable, now none is;
  LONGER    still reachable, but at least LONGER_MIN minutes and LONGER_SHARE more;
  OK        otherwise (NO_ACCESS: no hospital even on the normal network, inside this corridor's area).
Times are for an ambulance-sized vehicle (CAR). Population comes from OSM where tagged, otherwise a typical value
for the place type (flagged as estimated). Everything is computed per request; it takes tens of milliseconds.
"""

import json
import time

import numpy as np
from django.db import connection

from apps.gis_network.graph_engine import graph_for
from apps.gis_network.models import Corridor
from apps.gis_network.routing import VEHICLES

from .models import Place

VEHICLE = "CAR"
LONGER_MIN = 15
LONGER_SHARE = 0.25
TYPICAL_POPULATION = {"city": 50000, "town": 8000, "village": 600, "hamlet": 80, "isolated_dwelling": 10}


def _minutes(seconds: float) -> float | None:
    return None if not np.isfinite(seconds) else round(float(seconds) / 60, 1)


def analyse(corridor: Corridor) -> dict:
    started = time.perf_counter()
    g = graph_for(corridor)
    weight = VEHICLES[VEHICLE]["weight_t"]
    base_ov, now_ov = g.overlay(weight, use_status=False), g.overlay(weight)
    places = list(Place.objects.filter(corridor=corridor).exclude(vertex_id=None))
    hospitals = [p for p in places if p.kind == Place.Kind.HOSPITAL]
    sources = [g.index_of(p.vertex_id) for p in hospitals]
    before = g.distances(base_ov, sources, towards=True)
    now = g.distances(now_ov, sources, towards=True)

    out, cut, longer = [], [], []
    for p in places:
        i = g.index_of(p.vertex_id)
        b, n = (before[i], now[i]) if i is not None else (np.inf, np.inf)
        status = "OK"
        if p.kind == Place.Kind.SETTLEMENT:
            if not np.isfinite(b):
                status = "NO_ACCESS"
            elif not np.isfinite(n):
                status = "CUT_OFF"
                cut.append(p)
            elif n - b >= max(LONGER_MIN * 60, LONGER_SHARE * b):
                status = "LONGER"
                longer.append((p, (n - b) / 60))
        out.append({
            "id": p.id, "kind": p.kind, "name": p.name, "place_type": p.place_type, "population": p.population,
            "estimated": p.population_estimated, "lon": round(p.point.x, 5), "lat": round(p.point.y, 5),
            "status": status, "before_min": _minutes(b), "now_min": _minutes(n),
        })
    return {
        "corridor": corridor.slug,
        "vehicle": VEHICLE,
        "hospitals": len(hospitals),
        "settlements": sum(1 for p in places if p.kind == Place.Kind.SETTLEMENT),
        "cut_off": {"count": len(cut), "population": sum(p.population for p in cut),
                    "names": [p.name for p in sorted(cut, key=lambda p: -p.population)][:12]},
        "longer": {"count": len(longer), "population": sum(p.population for p, _ in longer),
                   "avg_extra_min": round(float(np.mean([m for _, m in longer])), 0) if longer else 0},
        "places": out,
        "compute_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def isochrone(place: Place, minutes: int = 90) -> dict:
    """Area reachable from a facility within `minutes`, on the normal network and now (concave hulls)."""
    corridor = place.corridor
    g = graph_for(corridor)
    weight = VEHICLES[VEHICLE]["weight_t"]
    source = g.index_of(place.vertex_id) if place.vertex_id else None
    limit = minutes * 60
    result = {"place_id": place.id, "name": place.name, "minutes": minutes}
    settlements = list(Place.objects.filter(corridor=corridor, kind=Place.Kind.SETTLEMENT).exclude(vertex_id=None))
    for key, ov in (("before", g.overlay(weight, use_status=False)), ("now", g.overlay(weight))):
        dist = g.distances(ov, [source], limit=limit)
        reach = np.flatnonzero(np.isfinite(dist))
        reached = [s for s in settlements if (i := g.index_of(s.vertex_id)) is not None and np.isfinite(dist[i])]
        result[key] = {
            "area": _hull(g.node_lon[reach], g.node_lat[reach]),
            "settlements": len(reached),
            "population": sum(s.population for s in reached),
        }
    return result


def _hull(lons, lats) -> dict | None:
    if len(lons) < 3:
        return None
    step = max(1, len(lons) // 4000)  # enough points for the shape
    wkt = "MULTIPOINT(" + ",".join(f"({x:.5f} {y:.5f})" for x, y in zip(lons[::step], lats[::step])) + ")"
    with connection.cursor() as cur:
        cur.execute("SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_ConcaveHull(ST_GeomFromText(%s, 4326), 0.25), 0.002), 5)", [wkt])
        return json.loads(cur.fetchone()[0])
