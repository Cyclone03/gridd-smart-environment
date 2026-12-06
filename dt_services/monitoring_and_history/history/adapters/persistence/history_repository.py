from datetime import timedelta

from django.db.models import Q

from dt_data_management.data_storage.models import HVACEnergyEstimate, Observation, Zone


class HistoryRepository:
    """Lecture des mesures d'une zone sur une période (lecture seule).

    Adaptateur Django du port ``HistoryReader``.
    """

    def active_zone(self, code) -> Zone | None:
        return Zone.objects.filter(code=code, active=True).first()

    def rows(self, zone, metric, period):
        """Mesures dont l'horodatage capteur (ou de réception, à défaut) est
        dans ``[start ; end[``, triées chronologiquement."""
        in_period = Q(observed_at__gte=period.start, observed_at__lt=period.end) | Q(
            observed_at__isnull=True,
            received_at__gte=period.start,
            received_at__lt=period.end,
        )
        return (
            Observation.objects.filter(zone=zone, type=metric)
            .filter(in_period)
            .order_by("observed_at", "received_at")
            .values("value", "observed_at", "received_at", "quality_status")
            .iterator(chunk_size=5000)
        )

    def energy_estimates(self, zone, period, limit):
        earliest_generation = period.start - timedelta(hours=1)
        return (
            HVACEnergyEstimate.objects.filter(
                zone=zone,
                generated_at__gte=earliest_generation,
                generated_at__lt=period.end,
            )
            .order_by("-generated_at", "-pk")
            .values(
                "id",
                "event_id",
                "generated_at",
                "calculation_mode",
                "current_status",
                "current_missing_inputs",
                "current",
                "future_h1_status",
                "future_h1_missing_inputs",
                "future_h1",
                "validation_warnings",
            )[:limit]
        )
