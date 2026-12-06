from django.conf import settings

from dt_data_management.data_acquisition.external_data_acquisition.adapters.http.open_meteo_weather_source import OpenMeteoWeatherSource
from dt_data_management.data_acquisition.external_data_acquisition.adapters.messaging.weather_snapshot_publisher import (
    EventBusWeatherSnapshotPublisher,
)
from dt_data_management.data_acquisition.external_data_acquisition.core.services.weather_acquisition_service import WeatherAcquisitionService
from dt_data_management.data_acquisition.external_data_acquisition.core.services.weather_acquisition_scheduler import (
    WeatherAcquisitionScheduler,
)
from dt_data_distribution.messaging import Messaging


def weather_source() -> OpenMeteoWeatherSource:
    if settings.OPEN_METEO_LATITUDE is None or settings.OPEN_METEO_LONGITUDE is None:
        raise ValueError("OPEN_METEO_LATITUDE and OPEN_METEO_LONGITUDE are required.")
    return OpenMeteoWeatherSource(
        settings.OPEN_METEO_LATITUDE,
        settings.OPEN_METEO_LONGITUDE,
        timeout_seconds=settings.OPEN_METEO_HTTP_TIMEOUT_SECONDS,
    )


def weather_snapshot_publisher() -> EventBusWeatherSnapshotPublisher:
    return EventBusWeatherSnapshotPublisher(Messaging.current().publisher())


def weather_acquisition_service() -> WeatherAcquisitionService:
    return WeatherAcquisitionService(weather_source(), weather_snapshot_publisher())


def weather_acquisition_scheduler() -> WeatherAcquisitionScheduler:
    return WeatherAcquisitionScheduler(
        weather_acquisition_service().acquire_and_publish,
        interval_seconds=settings.OPEN_METEO_REFRESH_INTERVAL_SECONDS,
    )
