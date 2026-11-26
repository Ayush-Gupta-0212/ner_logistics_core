from django.contrib.gis.db import models

from apps.gis_network.models import Corridor


class Trip(models.Model):
    """A truck's journey. Live positions stay in the simulator and cache; the DB keeps the record and its state."""

    class State(models.TextChoices):
        PLANNED = "PLANNED", "Planned"
        EN_ROUTE = "EN_ROUTE", "En route"
        REROUTED = "REROUTED", "Rerouted"
        HOLDING = "HOLDING", "Holding (no open route)"
        ARRIVED = "ARRIVED", "Arrived"

    corridor = models.ForeignKey(Corridor, on_delete=models.CASCADE, related_name="trips")
    label = models.CharField(max_length=40, help_text="Vehicle registration or call sign")
    vehicle = models.CharField(max_length=16, help_text="Vehicle profile key, e.g. TRUCK_16T")
    cargo = models.CharField(max_length=40)
    tonnes = models.FloatField()
    origin_name = models.CharField(max_length=80)
    destination_name = models.CharField(max_length=80)
    origin = models.PointField(srid=4326)
    destination = models.PointField(srid=4326)
    state = models.CharField(max_length=16, choices=State.choices, default=State.PLANNED)
    simulated = models.BooleanField(default=True)
    scenario = models.CharField(max_length=64, blank=True)
    reroutes = models.PositiveSmallIntegerField(default=0)
    planned_eta_min = models.FloatField(null=True, blank=True)
    delay_avoided_min = models.FloatField(default=0, help_text="Time saved by rerouting early vs. driving to the block")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.label} {self.origin_name} → {self.destination_name}"
