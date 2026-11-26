"""Road network for the pilot corridors.

Corridors, sections and bridges are stable records: a network rebuild updates them in place, so status history
and inspection data attached to them later survive. Vertices and edges are rebuilt from OpenStreetMap every time;
their ids are offset per corridor (corridor.id * ID_BLOCK) so pgRouting can use them directly.
"""

from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.indexes import GistIndex

ID_BLOCK = 10_000_000


class RoadStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    RESTRICTED = "RESTRICTED", "Restricted"
    BLOCKED = "BLOCKED", "Blocked"


class Corridor(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=120)
    clip_area = models.MultiPolygonField(srid=4326, null=True, blank=True)
    built_at = models.DateTimeField(null=True, blank=True)
    build_info = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return self.name

    @property
    def id_offset(self):
        return self.id * ID_BLOCK


class CorridorSection(models.Model):
    """The unit of road status people reason about, e.g. "NH-10 Melli – Rangpo"."""

    class Role(models.TextChoices):
        MAIN = "MAIN", "Main route"
        ALTERNATE = "ALTERNATE", "Alternate route"

    corridor = models.ForeignKey(Corridor, on_delete=models.CASCADE, related_name="sections")
    slug = models.SlugField(max_length=64)
    name = models.CharField(max_length=160)
    route = models.CharField(max_length=32, help_text="Route key from the corridor spec, e.g. nh10 or nh717a")
    route_ref = models.CharField(max_length=16)
    role = models.CharField(max_length=16, choices=Role.choices)
    seq = models.PositiveSmallIntegerField()
    chainage_from_km = models.FloatField()
    chainage_to_km = models.FloatField()
    length_km = models.FloatField()
    geom = models.MultiLineStringField(srid=4326)

    class Meta:
        ordering = ["corridor", "route", "seq"]
        constraints = [models.UniqueConstraint(fields=["corridor", "slug"], name="uniq_section_slug_per_corridor")]

    def __str__(self):
        return f"{self.route_ref} {self.name}"


class Bridge(models.Model):
    class Health(models.TextChoices):
        UNKNOWN = "UNKNOWN", "Unknown"
        GOOD = "GOOD", "Good"
        WATCH = "WATCH", "Watch"
        CRITICAL = "CRITICAL", "Critical"

    corridor = models.ForeignKey(Corridor, on_delete=models.CASCADE, related_name="bridges")
    osm_id = models.BigIntegerField()
    name = models.CharField(max_length=200, blank=True)
    ref = models.CharField(max_length=64, blank=True)
    load_limit_t = models.FloatField(null=True, blank=True, help_text="From OSM maxweight, or entered by an inspector")
    health = models.CharField(max_length=16, choices=Health.choices, default=Health.UNKNOWN)
    last_inspected = models.DateField(null=True, blank=True)
    length_m = models.FloatField()
    geom = models.MultiLineStringField(srid=4326)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["corridor", "osm_id"], name="uniq_bridge_osm_per_corridor")]

    def __str__(self):
        return self.name or f"Bridge {self.osm_id}"


class RoadVertex(models.Model):
    id = models.BigIntegerField(primary_key=True)
    corridor = models.ForeignKey(Corridor, on_delete=models.CASCADE, related_name="vertices")
    osm_id = models.BigIntegerField(null=True)
    elevation_m = models.FloatField(null=True)
    geom = models.PointField(srid=4326)


class RoadEdge(models.Model):
    id = models.BigIntegerField(primary_key=True)
    corridor = models.ForeignKey(Corridor, on_delete=models.CASCADE, related_name="edges")
    osm_id = models.BigIntegerField(db_index=True)
    # Plain integers (RoadVertex ids) rather than foreign keys, so pgRouting edge queries stay simple and fast.
    source = models.BigIntegerField(db_index=True)
    target = models.BigIntegerField(db_index=True)
    highway = models.CharField(max_length=32)
    ref = models.CharField(max_length=64, blank=True)
    name = models.CharField(max_length=200, blank=True)
    oneway = models.SmallIntegerField(default=0, help_text="1 forward only, -1 reverse only, 0 both ways")
    maxspeed_kmh = models.FloatField(null=True)
    is_bridge = models.BooleanField(default=False)
    maxweight_t = models.FloatField(null=True)
    length_m = models.FloatField()
    slope_pct = models.FloatField(null=True, help_text="Average grade between the end vertices")
    turn_deg_per_km = models.FloatField(null=True, help_text="Total heading change per km (bendiness); edges >= 100 m")
    # Routing filters (see routing.edges_sql): plain numbers so the planner can use a btree index and skip
    # decoding geometries. road_rank: 0 national/state highways, 1 secondary/tertiary, 2 village roads.
    road_rank = models.SmallIntegerField(default=2)
    mid_lon = models.FloatField(default=0)
    mid_lat = models.FloatField(default=0)
    cost_s = models.FloatField(help_text="Travel time forward; -1 means not traversable")
    reverse_cost_s = models.FloatField(help_text="Travel time backward; -1 means not traversable")
    section = models.ForeignKey(CorridorSection, null=True, blank=True, on_delete=models.SET_NULL, related_name="edges")
    bridge = models.ForeignKey(Bridge, null=True, blank=True, on_delete=models.SET_NULL, related_name="edges")
    geom = models.LineStringField(srid=4326)

    class Meta:
        indexes = [
            models.Index(fields=["corridor", "ref"]),
            models.Index(fields=["corridor", "road_rank"], name="roadedge_corridor_rank"),
            models.Index(fields=["corridor", "mid_lon"], name="roadedge_corridor_midlon"),
            # Routing pulls major roads by bounding box (see routing.edges_sql); this keeps that an index scan.
            GistIndex(fields=["geom"], name="roadedge_major_geom_gist",
                      condition=~models.Q(highway__in=["unclassified", "residential"])),
        ]


class StatusEvent(models.Model):
    """Append-only log of road status observations for a section.

    The section's current status is the event with the latest captured_at (when it was observed), not the latest
    received_at (when it reached the server), so an offline report that syncs hours late can't overwrite newer
    information. See services.apply_status_event.
    """

    class Source(models.TextChoices):
        CONTROL_ROOM = "CONTROL_ROOM", "Control room"
        FIELD = "FIELD", "Field report"
        OFFICIAL = "OFFICIAL", "Official advisory"
        SCENARIO = "SCENARIO", "Demo scenario"
        SYSTEM = "SYSTEM", "System"

    section = models.ForeignKey(CorridorSection, on_delete=models.CASCADE, related_name="status_events")
    status = models.CharField(max_length=16, choices=RoadStatus.choices)
    max_weight_t = models.FloatField(null=True, blank=True, help_text="RESTRICTED: heavier vehicles can't pass")
    one_lane = models.BooleanField(default=False, help_text="RESTRICTED: alternating one-lane traffic")
    reason = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices)
    scenario = models.CharField(max_length=64, blank=True, help_text="Scenario that created it (for reset)")
    captured_at = models.DateTimeField(help_text="When the observation was made")
    received_at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-captured_at", "-id"]
        indexes = [models.Index(fields=["section", "-captured_at"])]

    def __str__(self):
        return f"{self.section} {self.status} @ {self.captured_at:%Y-%m-%d %H:%M}"


class SectionStatus(models.Model):
    """Current status per section, derived from StatusEvent. No row means OPEN."""

    section = models.OneToOneField(CorridorSection, on_delete=models.CASCADE, primary_key=True, related_name="current_status")
    status = models.CharField(max_length=16, choices=RoadStatus.choices)
    max_weight_t = models.FloatField(null=True, blank=True)
    one_lane = models.BooleanField(default=False)
    reason = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=16, choices=StatusEvent.Source.choices)
    captured_at = models.DateTimeField()
    event = models.ForeignKey(StatusEvent, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "section statuses"
