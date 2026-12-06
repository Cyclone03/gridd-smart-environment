from dt_data_management.data_storage.models import HVACEnergyEstimate


class HVACEnergyEstimateWriter:
    """Persists each experimental estimate once by its deterministic event id."""

    def create(self, *, event_id, zone, values):
        return HVACEnergyEstimate.objects.get_or_create(
            event_id=event_id,
            defaults={"zone": zone, **values},
        )
