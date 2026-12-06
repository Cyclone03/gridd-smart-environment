from typing import Protocol

from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot import WeatherSnapshot


class WeatherSource(Protocol):
    def fetch(self) -> WeatherSnapshot: ...
