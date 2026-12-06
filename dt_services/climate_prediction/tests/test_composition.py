from django.test import SimpleTestCase, override_settings

from dt_services.climate_prediction import composition
from dt_services.climate_prediction.adapters.http.gridd_api_observation_source import GriddApiObservationSource
from dt_services.climate_prediction.adapters.persistence.database_observation_source import DatabaseObservationSource
from dt_services.climate_prediction.adapters.persistence.database_weather_source import DatabaseWeatherSource


class CompositionTests(SimpleTestCase):
    def test_observation_source_is_chosen_by_settings(self):
        self.assertIsInstance(composition.observation_source(), DatabaseObservationSource)
        with override_settings(AI_OBSERVATION_SOURCE="api", GRIDD_API_BASE_URL="http://api:8000"):
            self.assertIsInstance(composition.observation_source(), GriddApiObservationSource)
        with override_settings(AI_OBSERVATION_SOURCE="ftp"), self.assertRaises(ValueError):
            composition.observation_source()

    def test_weather_source_reads_persisted_database_snapshots(self):
        self.assertIsInstance(composition.weather_source(), DatabaseWeatherSource)

    def test_bundled_manifest_is_valid(self):
        cycle = composition.prediction_cycle()
        self.assertIsNotNone(cycle)
