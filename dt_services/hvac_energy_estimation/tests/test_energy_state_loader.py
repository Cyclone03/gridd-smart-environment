from datetime import datetime, timedelta, timezone
from uuid import uuid4

from django.test import TestCase

from dt_data_management.data_storage.models import ClimatePrediction, Observation, Sensor, WeatherSnapshot, Zone
from dt_services.hvac_energy_estimation.adapters.messaging.energy_consumer import EnergyConsumer
from dt_services.hvac_energy_estimation.adapters.persistence.energy_state_loader import EnergyStateLoader
from shared.kernel.events.event_types import EventTypes
from dt_data_distribution.messaging import Event, InboundMessage


class RecordingProducer:
    def __init__(self):
        self.events = []

    def generated(self, **kwargs):
        self.events.append(kwargs)


class EnergyStateLoaderTests(TestCase):
    NOW = datetime(2026, 11, 15, 18, 0, tzinfo=timezone.utc)

    def setUp(self):
        self.zone = Zone.objects.create(name="Restored zone", code="restored-zone")
        for metric, value, unit in (
            ("temperature", 22.0, "C"),
            ("humidity", 50.0, "%"),
            ("occupancy", 2.0, "person"),
        ):
            sensor = Sensor.objects.create(
                node_id=f"restore-{metric}",
                sensor_type=metric,
                zone=self.zone,
                unit=unit,
            )
            Observation.objects.create(
                sensor=sensor,
                zone=self.zone,
                type=metric,
                value=value,
                unit=unit,
                observed_at=self.NOW,
                received_at=self.NOW,
                quality_status=Observation.QualityStatus.NORMAL,
            )

        WeatherSnapshot.objects.create(
            event_id=uuid4(),
            generated_at=self.NOW,
            provider="open-meteo",
            current_at=self.NOW,
            current_temperature_c=10.0,
            current_relative_humidity_percent=60.0,
            forecast_h1_at=self.NOW + timedelta(hours=1),
            forecast_h1_temperature_c=12.0,
            forecast_h1_relative_humidity_percent=65.0,
        )
        ClimatePrediction.objects.create(
            event_id=uuid4(),
            zone=self.zone,
            generated_at=self.NOW,
            target_at=self.NOW + timedelta(hours=1),
            predicted_temperature_c=22.0,
            predicted_humidity_percent=50.0,
            model_version="test-model",
            prediction_mode=ClimatePrediction.PredictionMode.EXPERIMENTAL,
        )

    def test_restart_restores_valid_database_inputs_before_processing_new_messages(self):
        loader = EnergyStateLoader()
        observations, weather, predictions = loader.load()
        self.assertEqual(len(observations), 3)
        self.assertIsNotNone(weather)
        self.assertEqual(len(predictions), 1)

        producer = RecordingProducer()
        consumer = EnergyConsumer(
            producer=producer,
            parameters_by_zone={},
            now=lambda: self.NOW + timedelta(seconds=30),
            state_loader=loader.load,
        )
        consumer.on_start()
        self.assertEqual(producer.events, [])

        event = Event(
            type=EventTypes.OBSERVATION_PERSISTED,
            source="database",
            payload={
                "id": "after-restart",
                "zone_code": self.zone.code,
                "type": "temperature",
                "value": 22.0,
                "unit": "C",
                "quality_status": "normal",
                "observed_at": (self.NOW + timedelta(seconds=30)).isoformat(),
                "received_at": (self.NOW + timedelta(seconds=30)).isoformat(),
            },
        )
        consumer.handle(
            InboundMessage(topic="gridd.backend.database.events", value=event.encode())
        )

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "partial")
        self.assertEqual(estimate["future_h1_status"], "partial")
        self.assertEqual(estimate["current"]["weather_at"], self.NOW.isoformat())
        self.assertEqual(
            estimate["future_h1"]["target_at"],
            (self.NOW + timedelta(hours=1)).isoformat(),
        )
        self.assertNotIn("open_meteo_weather", estimate["current_missing_inputs"])
        self.assertNotIn("indoor_h1_prediction", estimate["future_h1_missing_inputs"])
