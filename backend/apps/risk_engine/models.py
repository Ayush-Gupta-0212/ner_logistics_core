from django.contrib.gis.db import models

from apps.gis_network.models import CorridorSection


class WeatherSample(models.Model):
    """Rainfall around a section's midpoint: live from Open-Meteo, or set by a demo scenario."""

    class Source(models.TextChoices):
        OPEN_METEO = "OPEN_METEO", "Open-Meteo"
        SCENARIO = "SCENARIO", "Demo scenario"

    section = models.ForeignKey(CorridorSection, on_delete=models.CASCADE, related_name="weather")
    source = models.CharField(max_length=16, choices=Source.choices)
    scenario = models.CharField(max_length=64, blank=True)
    observed_at = models.DateTimeField()
    rain_past_72h_mm = models.FloatField()
    rain_next_24h_mm = models.FloatField(default=0)
    rain_next_72h_mm = models.FloatField(default=0)
    rain_past_30d_mm = models.FloatField(null=True, blank=True, help_text="Antecedent rain (risk v1 input)")
    soil_moisture = models.FloatField(null=True, blank=True, help_text="m³/m³, top 1 cm")

    class Meta:
        indexes = [models.Index(fields=["section", "-observed_at"])]


class SectionRisk(models.Model):
    """Disruption risk score for a section at a point in time (advisory only: it never closes a road)."""

    class Level(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"

    section = models.ForeignKey(CorridorSection, on_delete=models.CASCADE, related_name="risks")
    valid_at = models.DateTimeField()
    score = models.FloatField()
    level = models.CharField(max_length=8, choices=Level.choices)
    factors = models.JSONField(default=list, help_text="Top contributing factors in plain language")
    inputs = models.JSONField(default=dict)
    model_version = models.CharField(max_length=32)
    scenario = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["section", "-valid_at"])]


class LandslideEvent(models.Model):
    """A dated landslide from a public inventory (NASA Global Landslide Catalog). Training labels for risk v1
    and the "past landslides nearby" input; shown for context, never as live status."""

    source = models.CharField(max_length=32, default="NASA GLC")
    source_id = models.CharField(max_length=32)
    date = models.DateField()
    point = models.PointField(srid=4326)
    location_accuracy_km = models.FloatField(null=True, blank=True, help_text="0 = exact; null = unknown")
    category = models.CharField(max_length=32, blank=True)
    trigger = models.CharField(max_length=32, blank=True)
    title = models.CharField(max_length=300, blank=True)
    fatalities = models.IntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "source_id"], name="landslide_source_id")]
        indexes = [models.Index(fields=["date"])]

    def __str__(self):
        return f"{self.date} {self.title or self.source_id}"
