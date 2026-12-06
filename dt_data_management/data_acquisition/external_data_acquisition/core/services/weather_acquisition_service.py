from datetime import datetime, timezone

from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot_event import WeatherSnapshotEvent


class WeatherAcquisitionService:
    """Récupère un snapshot météo et publie le contrat GRIDD existant."""

    def __init__(self, weather_source, publisher, *, clock=None):
        self._weather_source = weather_source
        self._publisher = publisher
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def acquire_and_publish(self) -> str:
        snapshot = self._weather_source.fetch()
        event = WeatherSnapshotEvent.create(snapshot=snapshot, generated_at=self._clock())
        self._publisher.publish(event)
        return event.event_id
