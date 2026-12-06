from django.db import models

from .zone import Zone


class HVACEnergyEstimate(models.Model):
    class Status(models.TextChoices):
        ESTIMATED = "estimated", "Estimée"
        PARTIAL = "partial", "Partielle"
        UNAVAILABLE = "unavailable", "Indisponible"

    event_id = models.UUIDField(unique=True, editable=False)
    zone = models.ForeignKey(Zone, on_delete=models.PROTECT, related_name="hvac_energy_estimates")
    generated_at = models.DateTimeField()
    calculation_mode = models.CharField(max_length=20, choices=[("experimental", "Expérimental")])
    current_status = models.CharField(max_length=20, choices=Status.choices)
    current_missing_inputs = models.JSONField(default=list)
    current = models.JSONField(null=True, blank=True)
    future_h1_status = models.CharField(max_length=20, choices=Status.choices)
    future_h1_missing_inputs = models.JSONField(default=list)
    future_h1 = models.JSONField(null=True, blank=True)
    validation_warnings = models.JSONField(default=list)

    class Meta:
        indexes = [models.Index(fields=["zone", "-generated_at"])]
        ordering = ["-generated_at", "-pk"]
