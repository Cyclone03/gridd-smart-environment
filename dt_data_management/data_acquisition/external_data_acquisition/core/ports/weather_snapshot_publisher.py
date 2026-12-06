from typing import Protocol

from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot_event import WeatherSnapshotEvent


class WeatherSnapshotPublisher(Protocol):
    def publish(self, event: WeatherSnapshotEvent) -> None: ...
