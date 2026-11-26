from django.contrib.gis.db import models

from apps.gis_network.models import Corridor


class Place(models.Model):
    """A settlement or health facility near a corridor (from OpenStreetMap), snapped to the road graph."""

    class Kind(models.TextChoices):
        SETTLEMENT = "SETTLEMENT", "Settlement"
        HOSPITAL = "HOSPITAL", "Hospital"
        CLINIC = "CLINIC", "Clinic / health centre"

    corridor = models.ForeignKey(Corridor, on_delete=models.CASCADE, related_name="places")
    osm_type = models.CharField(max_length=8)
    osm_id = models.BigIntegerField()
    kind = models.CharField(max_length=12, choices=Kind.choices)
    name = models.CharField(max_length=200)
    place_type = models.CharField(max_length=32, help_text="city/town/village/hamlet, or hospital/clinic/…")
    population = models.IntegerField(default=0)
    population_estimated = models.BooleanField(default=True, help_text="No OSM population tag: typical for its type")
    point = models.PointField(srid=4326)
    vertex_id = models.BigIntegerField(null=True, blank=True, help_text="Nearest road-graph vertex (within 2 km)")
    snap_m = models.FloatField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["corridor", "osm_type", "osm_id"], name="place_corridor_osm")]
        indexes = [models.Index(fields=["corridor", "kind"])]

    def __str__(self):
        return f"{self.name} ({self.place_type})"
