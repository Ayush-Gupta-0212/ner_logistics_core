"""Live fleet state shared between the simulator process and the API, via the Django cache (Redis)."""

from django.core.cache import cache

STATE_KEY = "sim:state"  # {"sim_ts", "speed", "scenario", "trips": [...]} written every tick
COMMAND_KEY = "sim:command"  # {"nonce", "cmd", ...} read by the simulator every tick
ROUTE_KEY = "sim:route:{trip_id}"  # remaining route GeoJSON per trip
SCENARIO_KEY = "scenario:active"  # {"name", "step", "steps", "title"} while a scenario runs


def trips_snapshot(corridor: str | None = None) -> list[dict]:
    state = cache.get(STATE_KEY) or {}
    trips = state.get("trips", [])
    return [t for t in trips if not corridor or t.get("corridor") == corridor]


def sim_clock() -> dict:
    state = cache.get(STATE_KEY) or {}
    return {"sim_ts": state.get("sim_ts"), "speed": state.get("speed"), "running": bool(state)}


def send_command(cmd: str, **kwargs) -> None:
    """Queue a command for the simulator process (picked up within a second)."""
    try:
        nonce = cache.incr("sim:command:nonce")
    except ValueError:
        cache.set("sim:command:nonce", 1, None)
        nonce = 1
    cache.set(COMMAND_KEY, {"nonce": nonce, "cmd": cmd, **kwargs}, None)
