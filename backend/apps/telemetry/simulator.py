"""Fleet simulator (Phase 4): road-snapped trucks on a simulation clock, with live rerouting.

Runs as its own process (python manage.py run_simulator). Every real second it:
1. picks up commands from the API (load a fleet, change speed) via the cache;
2. notices road status changes (any SectionStatus change) and reroutes the trucks whose remaining route now
   crosses a closed road or a weight limit they exceed. Rerouting starts at the next junction ahead, so a truck
   never U-turns mid-road. A truck with no open route holds at the end of its current road and retries when
   anything changes. When a road opens or eases, trucks on detours switch back if that is clearly faster;
3. moves every truck along its route by `speed` simulated seconds (edge travel times from the cost model);
4. publishes `trip.positions` (with GPS noise; trucks inside a telecom dead zone go silent and show as
   last-seen ghosts, then flush their buffered fixes when back in coverage) and caches the state for
   GET /api/snapshot/.

Everything it shows is simulated and labelled so in the UI.
"""

import json
import logging
import math
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.gis.geos import Point, Polygon
from django.core.cache import cache
from django.db import close_old_connections, connection
from django.utils import timezone

from apps.core.realtime import CONTROL_TOWER_GROUP, driver_group, envelope, next_seq
from apps.gis_network.models import Corridor, CorridorSection, RoadStatus, SectionStatus
from apps.gis_network.network_build.spec import load_spec
from apps.gis_network.routing import EDGE, STATUS, VEHICLES, path_seconds, plan_route, status_factor_sql

from .models import Trip
from .state import COMMAND_KEY, ROUTE_KEY, STATE_KEY

log = logging.getLogger("simulator")

TICK_S = 1.0
DEFAULT_SPEED = 60  # simulated seconds per real second
GPS_SIGMA_M = 8
RESPAWN_PAUSE_MIN = 20
M_PER_DEG_LAT = 110_540
# A truck switches to a faster route after a road opens only if it saves at least this much (no flip-flopping).
FASTER_MIN_SAVING_S = 120
FASTER_MIN_SAVING_SHARE = 0.1


def _hm(minutes: float) -> str:
    m = max(0, round(minutes))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def _metres(x1, y1, x2, y2) -> float:
    dx = (x2 - x1) * math.cos(math.radians((y1 + y2) / 2)) * 111_320
    dy = (y2 - y1) * M_PER_DEG_LAT
    return math.hypot(dx, dy)


@dataclass
class Leg:
    edge_id: int
    node: int
    next_node: int
    section_id: int | None
    length_m: float
    secs: float
    coords: list
    cum: list

    def point_at(self, fraction: float):
        """(lon, lat, heading_deg) a fraction of the way along this leg."""
        d = max(0.0, min(1.0, fraction)) * self.cum[-1]
        for i in range(1, len(self.cum)):
            if d <= self.cum[i] or i == len(self.cum) - 1:
                (x1, y1), (x2, y2) = self.coords[i - 1], self.coords[i]
                seg = self.cum[i] - self.cum[i - 1]
                f = (d - self.cum[i - 1]) / seg if seg > 0 else 0
                heading = math.degrees(math.atan2((x2 - x1) * math.cos(math.radians(y1)), y2 - y1)) % 360
                return x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, heading
        x, y = self.coords[-1]
        return x, y, 0.0


def legs_for(nodes, edges) -> list[Leg]:
    if not edges:
        return []
    with connection.cursor() as cur:
        cur.execute(
            f"""WITH p AS (SELECT * FROM unnest(%s::bigint[], %s::bigint[]) WITH ORDINALITY AS t(node, edge, ord))
                SELECT e.id, p.node, CASE WHEN p.node = e.source THEN e.target ELSE e.source END, e.section_id,
                       e.length_m,
                       GREATEST((CASE WHEN p.node = e.source THEN e.cost_s ELSE e.reverse_cost_s END) * {status_factor_sql()}, 0.5),
                       ST_AsGeoJSON(CASE WHEN p.node = e.source THEN e.geom ELSE ST_Reverse(e.geom) END, 6)
                FROM p JOIN {EDGE} e ON e.id = p.edge
                LEFT JOIN {STATUS} st ON st.section_id = e.section_id
                ORDER BY p.ord""",
            [list(nodes), list(edges)],
        )
        rows = cur.fetchall()
    legs = []
    for eid, node, nxt, sid, length, secs, geojson in rows:
        coords = [tuple(c) for c in json.loads(geojson)["coordinates"]]
        cum = [0.0]
        for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
            cum.append(cum[-1] + _metres(x1, y1, x2, y2))
        legs.append(Leg(eid, node, nxt, sid, length, secs, coords, cum))
    return legs


@dataclass
class SimTrip:
    trip: Trip
    corridor: Corridor
    origin: tuple
    destination: tuple
    depart_at: datetime
    loop: bool
    legs: list = field(default_factory=list)
    leg_idx: int = 0
    leg_elapsed: float = 0.0
    state: str = Trip.State.PLANNED
    online: bool = True
    last_fix: tuple | None = None
    last_fix_ts: str | None = None
    buffered: int = 0
    hold_reason: str = ""
    staging: dict | None = None
    turned_back: bool = False
    rng: random.Random = field(default_factory=random.Random)

    @property
    def weight_t(self) -> float:
        return VEHICLES[self.trip.vehicle]["weight_t"]

    @property
    def active(self) -> bool:
        return self.state in (Trip.State.EN_ROUTE, Trip.State.REROUTED, Trip.State.HOLDING)

    def remaining_secs(self) -> float:
        if not self.legs:
            return 0.0
        return (self.legs[self.leg_idx].secs - self.leg_elapsed) + sum(l.secs for l in self.legs[self.leg_idx + 1:])

    def position(self):
        if not self.legs:
            return (*self.origin, 0.0)
        leg = self.legs[min(self.leg_idx, len(self.legs) - 1)]
        return leg.point_at(self.leg_elapsed / leg.secs if leg.secs else 1.0)

    def progress(self) -> float:
        total = sum(l.secs for l in self.legs)
        return 1 - self.remaining_secs() / total if total else 0.0


class Simulator:
    def __init__(self, *, log_fn=print):
        self.log = log_fn
        self.layer = get_channel_layer()
        self.trips: dict[int, SimTrip] = {}
        self.speed = DEFAULT_SPEED
        self.sim_now = timezone.now()
        self.scenario = ""
        self.dead_zones: list[tuple[str, Polygon]] = []
        self.status_signature = None
        self.command_nonce = None
        self.rng = random.Random(26002)
        self._section_names: dict[int, str] = {}
        self.section_state: dict[int, tuple] = {}  # section id -> (status, max_weight_t, one_lane) at the last check

    # ------------------------------------------------------------------ plumbing
    def publish(self, event_type: str, payload: dict):
        message = envelope(event_type, payload, seq=next_seq(), sim_ts=self.sim_now.isoformat())
        async_to_sync(self.layer.group_send)(CONTROL_TOWER_GROUP, {"type": "broadcast", "message": message})

    def tell_driver(self, sim: SimTrip, key: str, params: dict, severity: str = "INFO"):
        """Driver room: the text is a key + params, shown on the device in the driver's language."""
        message = envelope("driver.alert", {"trip_id": sim.trip.id, "key": key, "params": params, "severity": severity,
                                            "eta_min": round(sim.remaining_secs() / 60, 1), "state": sim.state},
                           seq=None, sim_ts=self.sim_now.isoformat())
        async_to_sync(self.layer.group_send)(driver_group(sim.trip.id), {"type": "broadcast", "message": message})

    def run(self, fleet_spec: dict | None = None):
        if fleet_spec:
            self.load(fleet_spec)
        self.log(f"simulator running: {len(self.trips)} trip(s), x{self.speed}")
        while True:
            started = time.monotonic()
            try:
                close_old_connections()
                self.tick()
            except Exception:  # keep the demo alive; log and carry on next second
                log.exception("simulator tick failed")
            time.sleep(max(0.0, TICK_S - (time.monotonic() - started)))

    def tick(self):
        self.handle_command()
        self.check_status()
        self.advance(TICK_S * self.speed)
        self.publish_positions()

    # ------------------------------------------------------------------ commands
    def handle_command(self):
        command = cache.get(COMMAND_KEY)
        if not command or command.get("nonce") == self.command_nonce:
            return
        self.command_nonce = command["nonce"]
        cmd = command.get("cmd")
        if cmd == "load":
            self.load(command["fleet"])
        elif cmd == "speed":
            self.speed = float(command["speed"])
            self.log(f"speed x{self.speed}")
        elif cmd == "clear":
            self.clear()

    def clear(self):
        for sim in self.trips.values():
            cache.delete(ROUTE_KEY.format(trip_id=sim.trip.id))
        self.trips = {}

    def load(self, spec: dict):
        """Replace the fleet. spec: {scenario, speed, start_time, dead_zones, trips: [...]} (see pipeline/scenarios)."""
        self.clear()
        self.scenario = spec.get("scenario", "")
        self.speed = float(spec.get("speed", DEFAULT_SPEED))
        self.sim_now = datetime.fromisoformat(spec["start_time"]) if spec.get("start_time") else timezone.now()
        self.dead_zones = [(z["name"], Polygon(z["polygon"] + [z["polygon"][0]], srid=4326)) for z in spec.get("dead_zones", [])]
        corridors = {c.slug: c for c in Corridor.objects.exclude(built_at=None)}
        landmarks = {}
        for slug in corridors:
            try:
                routes = load_spec(slug).routes
            except FileNotFoundError:  # e.g. test corridors without a spec in pipeline/corridors
                continue
            for route in routes:
                for lm in route.landmarks:
                    landmarks.setdefault((slug, lm.name), (lm.lon, lm.lat))
        Trip.objects.filter(scenario=self.scenario, simulated=True).delete()
        for i, item in enumerate(spec.get("trips", [])):
            corridor = corridors.get(item["corridor"])
            if not corridor:
                continue
            # Ends are landmark names from the corridor spec, or explicit [lon, lat] points.
            origin = tuple(item["from_point"]) if "from_point" in item else landmarks[(corridor.slug, item["from"])]
            destination = tuple(item["to_point"]) if "to_point" in item else landmarks[(corridor.slug, item["to"])]
            trip = Trip.objects.create(
                corridor=corridor, label=item["label"], vehicle=item.get("vehicle", "TRUCK_16T"), cargo=item["cargo"],
                tonnes=item.get("tonnes", 10),
                origin_name=item.get("from") or f"{origin[0]:.3f},{origin[1]:.3f}",
                destination_name=item.get("to") or f"{destination[0]:.3f},{destination[1]:.3f}",
                origin=Point(*origin, srid=4326), destination=Point(*destination, srid=4326), scenario=self.scenario,
            )
            sim = SimTrip(trip=trip, corridor=corridor, origin=origin, destination=destination, loop=item.get("loop", False),
                          depart_at=self.sim_now + timedelta(minutes=item.get("depart_min", 0)),
                          rng=random.Random(26002 + i))
            self.trips[trip.id] = sim
            self.plan(sim)
            if item.get("depart_min", 0) > 0 and sim.state == Trip.State.EN_ROUTE:
                sim.state = Trip.State.PLANNED  # waits at the origin until its departure time
            # Trucks that "left earlier" start part-way along their route.
            if (head_start := -min(0, item.get("depart_min", 0)) * 60) > 0 and sim.state == Trip.State.EN_ROUTE:
                self.move(sim, head_start)
        self.status_signature = self.current_status_signature()
        self.section_state = self.section_states()
        self.log(f"loaded {len(self.trips)} trip(s) for {self.scenario or 'baseline'} at x{self.speed}")

    def plan(self, sim: SimTrip):
        plan = plan_route(sim.corridor, sim.origin, sim.destination, vehicle=sim.trip.vehicle)
        if plan.status != "OK" or not plan.routes:
            sim.state, sim.hold_reason, sim.staging = Trip.State.HOLDING, plan.message, plan.staging_point
            sim.legs = []
        else:
            route = plan.routes[0]
            sim.legs, sim.leg_idx, sim.leg_elapsed = legs_for(route.nodes, route.edge_ids), 0, 0.0
            sim.state = Trip.State.EN_ROUTE
            sim.trip.planned_eta_min = route.eta_min
            self.cache_route(sim)
        sim.trip.state = sim.state
        sim.trip.save(update_fields=["state", "planned_eta_min", "updated_at"])

    def cache_route(self, sim: SimTrip):
        coords = []
        for leg in sim.legs[sim.leg_idx:]:
            coords.extend(leg.coords if not coords else leg.coords[1:])
        cache.set(ROUTE_KEY.format(trip_id=sim.trip.id), {"type": "LineString", "coordinates": coords}, 6 * 3600)

    # ------------------------------------------------------------------ road status -> reroute
    def section_name(self, section_id: int | None) -> str:
        if section_id is None:
            return ""
        if section_id not in self._section_names:
            self._section_names[section_id] = (
                CorridorSection.objects.filter(id=section_id).values_list("name", flat=True).first() or "")
        return self._section_names[section_id]

    @staticmethod
    def section_states() -> dict[int, tuple]:
        return {sid: tuple(rest) for sid, *rest in SectionStatus.objects.values_list("section_id", "status", "max_weight_t", "one_lane")}

    @staticmethod
    def current_status_signature():
        with connection.cursor() as cur:
            cur.execute(f"SELECT count(*), max(updated_at), COALESCE(sum(hashtext(section_id::text || status || "
                        f"COALESCE(max_weight_t::text, '') || one_lane::text)), 0) FROM {STATUS}")
            return cur.fetchone()

    def closed_edges(self, corridor_id: int, weight_t: float) -> set[int]:
        with connection.cursor() as cur:
            cur.execute(
                f"""SELECT e.id FROM {EDGE} e JOIN {STATUS} st ON st.section_id = e.section_id
                    WHERE e.corridor_id = %s AND (st.status = %s OR (st.status = %s AND st.max_weight_t < %s))""",
                [corridor_id, RoadStatus.BLOCKED, RoadStatus.RESTRICTED, weight_t],
            )
            return {r[0] for r in cur.fetchall()}

    def check_status(self):
        signature = self.current_status_signature()
        if signature == self.status_signature:
            return
        self.status_signature = signature
        states = self.section_states()
        changed = {sid for sid in states.keys() | self.section_state.keys() if states.get(sid) != self.section_state.get(sid)}
        self.section_state = states
        # 1. Trucks whose road ahead just closed (or that are holding) get a new route or hold.
        started = time.perf_counter()
        closed_cache, rerouted, holding, handled = {}, [], [], set()
        for sim in list(self.trips.values()):
            if sim.state not in (Trip.State.EN_ROUTE, Trip.State.REROUTED, Trip.State.HOLDING):
                continue
            key = (sim.corridor.id, sim.weight_t)
            if key not in closed_cache:
                closed_cache[key] = self.closed_edges(*key)
            closed = closed_cache[key]
            if sim.legs and sim.legs[sim.leg_idx].edge_id in closed and sim.state != Trip.State.HOLDING:
                self.turn_back(sim, closed)  # on the closed road itself: back out the way it came
            turned, sim.turned_back = sim.turned_back, False
            ahead = [] if turned else sim.legs[sim.leg_idx + 1:]
            blocked_at = next((i for i, leg in enumerate(ahead) if leg.edge_id in closed), None)
            if sim.state != Trip.State.HOLDING and blocked_at is None and not turned:
                continue
            handled.add(sim.trip.id)
            result = self.reroute(sim, ahead, blocked_at, turned_back=turned)
            (rerouted if result == "rerouted" else holding if result == "holding" else []).append(sim)
        if rerouted or holding:
            elapsed = time.perf_counter() - started
            kpi = f"{len(rerouted)} truck(s) in {elapsed:.2f} s" + (f"; {len(holding)} holding" if holding else "")
            text = f"Rerouted {kpi}"
            self.publish("alert.raised", {"alert_id": f"reroute-{next_seq()}", "severity": "INFO" if not holding else "WARNING",
                                          "text": text, "kpi": kpi, "trip_ids": [s.trip.id for s in rerouted + holding]})
            self.log(text)

        # 2. Everyone else: if a road opened or eased, take a clearly faster route from the next junction.
        started = time.perf_counter()
        faster, saved = [], 0.0
        for sim in list(self.trips.values()):
            if sim.state in (Trip.State.EN_ROUTE, Trip.State.REROUTED) and sim.trip.id not in handled:
                if gain := self.take_faster_route(sim, changed):
                    faster.append(sim)
                    saved += gain
        if faster:
            elapsed = time.perf_counter() - started
            kpi = f"{len(faster)} truck(s) in {elapsed:.2f} s"
            text = f"Rerouted {len(faster)} truck(s) onto reopened roads in {elapsed:.2f} s, saving {_hm(saved / 60)}"
            self.publish("alert.raised", {"alert_id": f"reroute-{next_seq()}", "severity": "INFO", "text": text, "kpi": kpi,
                                          "trip_ids": [s.trip.id for s in faster]})
            self.log(text)

    def take_faster_route(self, sim: SimTrip, changed=frozenset()) -> float:
        """Switch to a clearly faster route from the next junction, if a road has opened or eased.
        Returns the seconds saved (0 when the truck stays on its route)."""
        current = sim.legs[sim.leg_idx] if sim.legs else None
        ahead = sim.legs[sim.leg_idx + 1:]
        if not current or not ahead:
            return 0.0
        vehicle = sim.trip.vehicle
        old = path_seconds(sim.corridor, [leg.node for leg in ahead], [leg.edge_id for leg in ahead], vehicle=vehicle)
        x, y, _ = sim.position()
        plan = plan_route(sim.corridor, (x, y), sim.destination, vehicle=vehicle, from_vertex=current.next_node)
        if plan.status != "OK" or not plan.routes:
            return 0.0
        route = plan.routes[0]
        new = route.eta_min * 60
        if route.edge_ids == [leg.edge_id for leg in ahead] or old - new < max(FASTER_MIN_SAVING_S, FASTER_MIN_SAVING_SHARE * old):
            return 0.0
        # Name the road that made the difference: sections on the new route whose status just changed.
        old_sections = {leg.section_id for leg in ahead}
        via = [s["name"] for s in route.segments if s["section_id"] in changed] or [
            s["name"] for s in route.segments if s["section_id"] not in old_sections][:1]
        sim.legs, sim.leg_idx = [current] + legs_for(route.nodes, route.edge_ids), 0
        sim.state = sim.trip.state = Trip.State.REROUTED
        sim.trip.reroutes += 1
        # Without the control tower the driver would not know the road had reopened and would stay on the detour.
        sim.trip.delay_avoided_min += round((old - new) / 60, 1)
        sim.trip.save(update_fields=["state", "reroutes", "delay_avoided_min", "updated_at"])
        self.cache_route(sim)
        self.publish("trip.rerouted", {
            "trip_id": sim.trip.id, "label": sim.trip.label, "kind": "faster", "reason": ", ".join(via),
            "eta_min": round(sim.remaining_secs() / 60, 1), "delta_min": round((new - old) / 60, 1),
            "delay_avoided_min": round((old - new) / 60, 1), "compute_ms": plan.compute_ms,
            "route": {"type": "LineString", "coordinates": [c for leg in sim.legs for c in leg.coords]},
        })
        self.tell_driver(sim, "faster", {"section": ", ".join(via), "delta_min": round((new - old) / 60),
                                           "eta_min": round(sim.remaining_secs() / 60)})
        return old - new

    @staticmethod
    def turn_back(sim: SimTrip, closed: set):
        """The truck is on a road that just closed: retrace the closed roads it has driven, back to where it
        entered them, so the next plan starts outside the closure."""
        def reverse(leg: Leg) -> Leg:
            total = leg.cum[-1]
            return Leg(leg.edge_id, leg.next_node, leg.node, leg.section_id, leg.length_m, leg.secs,
                       list(reversed(leg.coords)), [total - c for c in reversed(leg.cum)])

        back, j = [], sim.leg_idx
        while j >= 0 and (j == sim.leg_idx or sim.legs[j].edge_id in closed):
            back.append(reverse(sim.legs[j]))
            j -= 1
        elapsed = max(0.0, sim.legs[sim.leg_idx].secs - sim.leg_elapsed)
        sim.legs, sim.leg_idx, sim.leg_elapsed = back, 0, elapsed
        sim.turned_back = True

    def reroute(self, sim: SimTrip, ahead: list, blocked_at: int | None, turned_back: bool = False) -> str:
        """Plan from the next junction ahead (or, after turning back, from where the closure was entered).
        Returns 'rerouted', 'holding' or 'unchanged'."""
        current = sim.legs[sim.leg_idx] if sim.legs else None
        # Roads already committed to: the current one, or the whole way back out of a closure.
        keep = sim.legs[sim.leg_idx:] if turned_back else ([current] if current else [])
        start_node = keep[-1].next_node if keep else None
        old_remaining = sim.remaining_secs()
        # Time a driver would waste driving on to the block and back if nobody told them.
        wasted = 0.0
        if blocked_at is not None and current:
            wasted = 2 * ((current.secs - sim.leg_elapsed) + sum(l.secs for l in ahead[:blocked_at]))
        x, y, _ = sim.position()
        plan = plan_route(sim.corridor, (x, y), sim.destination, vehicle=sim.trip.vehicle, from_vertex=start_node)
        if plan.status == "OK" and plan.routes:
            route = plan.routes[0]
            new_legs = legs_for(route.nodes, route.edge_ids)
            sim.legs = keep + new_legs
            sim.leg_idx = 0
            was_holding = sim.state == Trip.State.HOLDING
            sim.state, sim.hold_reason, sim.staging = Trip.State.REROUTED, "", None
            sim.trip.state = sim.state
            sim.trip.reroutes += 1
            sim.trip.delay_avoided_min += round(wasted / 60, 1)
            sim.trip.save(update_fields=["state", "reroutes", "delay_avoided_min", "updated_at"])
            self.cache_route(sim)
            new_remaining = sim.remaining_secs()
            # The reason is the closed road this truck actually ran into (a block, or a weight limit it exceeds).
            closed_leg = keep[0] if turned_back and keep else (ahead[blocked_at] if blocked_at is not None else None)
            reason = self.section_name(closed_leg.section_id) if closed_leg else ""
            self.publish("trip.rerouted", {
                "trip_id": sim.trip.id, "label": sim.trip.label, "kind": "resumed" if was_holding else "detour",
                "reason": reason or ", ".join(plan.blocked_sections),
                "eta_min": round(new_remaining / 60, 1), "delta_min": round((new_remaining - old_remaining) / 60, 1),
                "delay_avoided_min": round(wasted / 60, 1), "compute_ms": plan.compute_ms,
                "route": {"type": "LineString", "coordinates": [c for leg in sim.legs for c in leg.coords]},
            })
            if was_holding:
                self.tell_driver(sim, "resumed", {"eta_min": round(new_remaining / 60)})
            else:
                self.tell_driver(sim, "detour", {"section": reason or ", ".join(plan.blocked_sections),
                                                   "delta_min": round((new_remaining - old_remaining) / 60),
                                                   "eta_min": round(new_remaining / 60)}, "WARNING")
            return "rerouted"
        if sim.state == Trip.State.HOLDING:
            return "unchanged"
        # No way through: finish the current road (or back out of the closure), then wait there.
        sim.legs = keep
        sim.leg_idx = 0
        sim.state, sim.hold_reason, sim.staging = Trip.State.HOLDING, plan.message, plan.staging_point
        sim.trip.state = sim.state
        sim.trip.save(update_fields=["state", "updated_at"])
        self.cache_route(sim)
        self.publish("trip.stranded", {"trip_id": sim.trip.id, "label": sim.trip.label, "reason": plan.message,
                                       "staging_point": plan.staging_point, "blocked_sections": plan.blocked_sections})
        self.tell_driver(sim, "hold", {"near": (plan.staging_point or {}).get("near", "")}, "WARNING")
        return "holding"

    # ------------------------------------------------------------------ movement
    def advance(self, sim_seconds: float):
        self.sim_now += timedelta(seconds=sim_seconds)
        for sim in list(self.trips.values()):
            if sim.state == Trip.State.PLANNED and self.sim_now >= sim.depart_at:
                sim.state = Trip.State.EN_ROUTE if sim.legs else Trip.State.HOLDING
                sim.trip.state = sim.state
                sim.trip.save(update_fields=["state", "updated_at"])
            elif sim.state == Trip.State.ARRIVED and sim.loop and self.sim_now >= sim.depart_at:
                self.turn_around(sim)
            if sim.state in (Trip.State.EN_ROUTE, Trip.State.REROUTED, Trip.State.HOLDING):
                self.move(sim, sim_seconds)

    def move(self, sim: SimTrip, seconds: float):
        while seconds > 0 and sim.legs:
            leg = sim.legs[sim.leg_idx]
            left = leg.secs - sim.leg_elapsed
            if seconds < left:
                sim.leg_elapsed += seconds
                return
            seconds -= left
            if sim.leg_idx + 1 >= len(sim.legs):
                sim.leg_elapsed = leg.secs
                if sim.state != Trip.State.HOLDING:
                    self.arrive(sim)
                return
            sim.leg_idx += 1
            sim.leg_elapsed = 0.0

    def arrive(self, sim: SimTrip):
        sim.state = Trip.State.ARRIVED
        sim.trip.state = sim.state
        sim.trip.save(update_fields=["state", "updated_at"])
        sim.depart_at = self.sim_now + timedelta(minutes=RESPAWN_PAUSE_MIN)
        cache.delete(ROUTE_KEY.format(trip_id=sim.trip.id))

    def turn_around(self, sim: SimTrip):
        """Looping trucks head back the way they came."""
        sim.origin, sim.destination = sim.destination, sim.origin
        sim.trip.origin_name, sim.trip.destination_name = sim.trip.destination_name, sim.trip.origin_name
        sim.trip.save(update_fields=["origin_name", "destination_name", "updated_at"])
        self.plan(sim)

    # ------------------------------------------------------------------ publishing
    def fix_for(self, sim: SimTrip) -> dict:
        x, y, heading = sim.position()
        # GPS noise, then dead-zone handling: inside a zone the tower only has the last fix.
        nx = x + sim.rng.gauss(0, GPS_SIGMA_M) / (111_320 * math.cos(math.radians(y)))
        ny = y + sim.rng.gauss(0, GPS_SIGMA_M) / M_PER_DEG_LAT
        zone = next((name for name, poly in self.dead_zones if poly.contains(Point(x, y, srid=4326))), None)
        flushed = 0
        if zone:
            sim.online = False
            sim.buffered += 1
        else:
            if not sim.online:
                flushed, sim.buffered = sim.buffered, 0
            sim.online = True
            sim.last_fix, sim.last_fix_ts = (nx, ny), self.sim_now.isoformat()
        remaining = sim.remaining_secs()
        leg = sim.legs[sim.leg_idx] if sim.legs else None
        return {
            "trip_id": sim.trip.id, "label": sim.trip.label, "corridor": sim.corridor.slug,
            "vehicle": sim.trip.vehicle, "cargo": sim.trip.cargo, "tonnes": sim.trip.tonnes,
            "origin": sim.trip.origin_name, "destination": sim.trip.destination_name,
            "lon": round(nx if sim.online else x, 6), "lat": round(ny if sim.online else y, 6),
            "heading": round(heading), "state": sim.state, "online": sim.online, "dead_zone": zone,
            "last_fix": {"lon": round(sim.last_fix[0], 6), "lat": round(sim.last_fix[1], 6), "ts": sim.last_fix_ts} if sim.last_fix else None,
            "flushed": flushed,
            "speed_kmh": round(leg.length_m / leg.secs * 3.6) if leg and sim.state != Trip.State.HOLDING else 0,
            "progress": round(sim.progress(), 3), "eta_min": round(remaining / 60, 1),
            "section_id": leg.section_id if leg else None, "reroutes": sim.trip.reroutes,
            "delay_avoided_min": sim.trip.delay_avoided_min, "hold_reason": sim.hold_reason, "staging_point": sim.staging,
            "simulated": True,
        }

    def publish_positions(self):
        fixes = [self.fix_for(s) for s in self.trips.values() if s.active]
        state = {"sim_ts": self.sim_now.isoformat(), "speed": self.speed, "scenario": self.scenario, "trips": fixes,
                 "written_at": time.time()}  # heartbeat for manage.py demo_preflight
        cache.set(STATE_KEY, state, 30)
        self.publish("trip.positions", {"fixes": fixes, "speed": self.speed, "scenario": self.scenario})
