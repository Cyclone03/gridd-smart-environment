from dt_data_management.data_storage.models import WeatherSnapshot as WeatherSnapshotRecord
from dt_services.climate_prediction.core.domain.weather_point import WeatherPoint
from dt_services.climate_prediction.core.domain.weather_snapshot import WeatherSnapshot
from dt_services.climate_prediction.core.errors import CollectionError


class DatabaseWeatherSource:
    """Lit le dernier snapshot Open-Meteo persisté par le module Database."""

    def fetch(self) -> WeatherSnapshot:
        record = WeatherSnapshotRecord.objects.order_by("-generated_at", "-pk").first()
        if record is None:
            raise CollectionError("No Open-Meteo weather snapshot has been persisted.")
        return WeatherSnapshot(
            current=WeatherPoint(
                timestamp_utc=record.current_at,
                temperature_c=record.current_temperature_c,
                relative_humidity_pct=record.current_relative_humidity_percent,
            ),
            forecast_h1=WeatherPoint(
                timestamp_utc=record.forecast_h1_at,
                temperature_c=record.forecast_h1_temperature_c,
                relative_humidity_pct=record.forecast_h1_relative_humidity_percent,
            ),
        )
