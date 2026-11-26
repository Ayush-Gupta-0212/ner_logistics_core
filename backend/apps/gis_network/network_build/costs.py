"""Baseline travel-time model for loaded trucks on NER roads (Phase 1; Phase 2 adds status and vehicle rules).

time = length / (class speed x grade factor x bendiness factor). These are deliberately simple, documented
assumptions, not measured values; tune them against real trip times once the team has any.
"""

# Typical loaded-truck speeds on a clear road of each class, km/h.
CLASS_SPEED_KMH = {
    "motorway": 60,
    "trunk": 45,
    "primary": 38,
    "secondary": 30,
    "tertiary": 25,
    "unclassified": 18,
    "residential": 15,
    "motorway_link": 30,
    "trunk_link": 25,
    "primary_link": 25,
    "secondary_link": 20,
    "tertiary_link": 18,
}
DEFAULT_SPEED_KMH = 18

# Average grade along the edge -> speed multiplier.
GRADE_STEPS = [(12.0, 0.5), (8.0, 0.65), (4.0, 0.8)]

# Total heading change per km (RoadEdge.turn_deg_per_km) -> speed multiplier (hairpins and switchbacks).
BENDINESS_STEPS = [(400.0, 0.5), (250.0, 0.65), (120.0, 0.8)]

MIN_SPEED_KMH = 5


def _case(expr: str, steps, default="1.0") -> str:
    whens = " ".join(f"WHEN {expr} >= {threshold} THEN {factor}" for threshold, factor in steps)
    return f"(CASE {whens} ELSE {default} END)"


def cost_update_sql(edge_table: str) -> str:
    """UPDATE that fills cost_s / reverse_cost_s for one corridor (parameter: corridor_id)."""
    speeds = " ".join(f"WHEN '{cls}' THEN {kmh}" for cls, kmh in CLASS_SPEED_KMH.items())
    class_speed = f"(CASE e.highway {speeds} ELSE {DEFAULT_SPEED_KMH} END)"
    # A posted limit lower than the class speed wins.
    base_speed = f"LEAST({class_speed}, COALESCE(e.maxspeed_kmh, {class_speed}))"
    grade = _case("COALESCE(e.slope_pct, 0)", GRADE_STEPS)
    bendiness = _case("COALESCE(e.turn_deg_per_km, 0)", BENDINESS_STEPS)
    seconds = f"e.length_m / (GREATEST({base_speed} * {grade} * {bendiness}, {MIN_SPEED_KMH}) / 3.6)"
    return f"""
        UPDATE {edge_table} AS e SET
            cost_s = CASE WHEN e.oneway = -1 THEN -1 ELSE {seconds} END,
            reverse_cost_s = CASE WHEN e.oneway = 1 THEN -1 ELSE {seconds} END
        WHERE e.corridor_id = %s
    """
