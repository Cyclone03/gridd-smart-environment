from datetime import datetime, timedelta, timezone
from uuid import uuid4

from django.test import TestCase

from dt_data_management.data_storage.models import WeatherSnapshot as WeatherSnapshotRecord
from dt_services.climate_prediction.adapters.persistence.database_weather_source import DatabaseWeatherSource
from dt_services.climate_prediction.core.errors import CollectionError


class DatabaseWeatherSourceTests(TestCase):
    def test_fetch_maps_the_latest_persisted_snapshot_to_the_prediction_domain(self):
        generated_at = datetime(2026, 11, 15, 18, 5, tzinfo=timezone.utc)
        WeatherSnapshotRecord.objects.create(
            event_id=uuid4(),
            generated_at=generated_at,
            provider="open-meteo",
            current_at=generated_at - timedelta(minutes=5),
            current_temperature_c=18.2,
            current_relative_humidity_percent=62.0,
            forecast_h1_at=generated_at + timedelta(minutes=55),
            forecast_h1_temperature_c=17.0,
            forecast_h1_relative_humidity_percent=65.0,
        )
        WeatherSnapshotRecord.objects.create(
            event_id=uuid4(),
            generated_at=generated_at + timedelta(minutes=5),
            provider="open-meteo",
            current_at=generated_at,
            current_temperature_c=19.2,
            current_relative_humidity_percent=63.0,
            forecast_h1_at=generated_at + timedelta(hours=1),
            forecast_h1_temperature_c=18.0,
            forecast_h1_relative_humidity_percent=66.0,
        )

        snapshot = DatabaseWeatherSource().fetch()

        self.assertEqual(snapshot.current.temperature_c, 19.2)
        self.assertEqual(snapshot.current.relative_humidity_pct, 63.0)
        self.assertEqual(snapshot.forecast_h1.temperature_c, 18.0)
        self.assertEqual(snapshot.forecast_h1.relative_humidity_pct, 66.0)

    def test_fetch_reports_when_no_snapshot_has_been_persisted(self):
        with self.assertRaisesRegex(CollectionError, "No Open-Meteo weather snapshot"):
            DatabaseWeatherSource().fetch()
