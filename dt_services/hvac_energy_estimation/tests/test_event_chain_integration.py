from datetime import timedelta

from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import InMemoryChannelLayer, get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from dt_data_distribution.contracts.topics import Topics
from dt_data_distribution.messaging import Event, Messaging, Subscription
from dt_data_distribution.messaging.in_memory_event_bus import InMemoryEventBus
from dt_data_management.data_acquisition.external_data_acquisition.composition import (
    weather_snapshot_publisher,
)
from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_point import (
    WeatherPoint,
)
from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot import (
    WeatherSnapshot,
)
from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot_event import (
    WeatherSnapshotEvent,
)
from dt_data_management.data_storage.models import (
    ClimatePrediction,
    HVACEnergyEstimate,
    Observation,
    WeatherSnapshot as WeatherSnapshotRecord,
    Zone,
)
from dt_services.climate_prediction import composition as climate_composition
from dt_services.climate_prediction.core.domain.climate_prediction_event import (
    ClimatePredictionEvent,
)
from dt_services.monitoring_and_history.realtime.adapters.websocket.routing import (
    websocket_urlpatterns,
)
from tests.support.sensor_pipeline import SensorPipeline
from shared.kernel.events import EventTypes


IN_MEMORY_CHANNEL_LAYER = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
}


class EventCollector:
    def __init__(self):
        self.events = []

    def handle(self, message):
        self.events.append(Event.decode(message.value))


@override_settings(
    EVENT_BUS="memory",
    CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYER,
    HVAC_PARAMETERS_BY_ZONE={},
)
class HVACEventChainIntegrationTests(TransactionTestCase):
    def setUp(self):
        Messaging.reset()
        self.assertEqual(connection.vendor, "sqlite")
        database_name = str(connection.settings_dict["NAME"]).lower()
        self.assertTrue(
            database_name == ":memory:" or "memory" in database_name,
            f"Expected an in-memory SQLite database, got {database_name!r}.",
        )
        self.assertIsInstance(get_channel_layer(), InMemoryChannelLayer)

        self.zone = Zone.objects.create(name="Espace ouvert", code="open-workspace")
        self.pipeline = SensorPipeline()
        self.bus = Messaging.current().publisher()
        self.assertIsInstance(self.bus, InMemoryEventBus)
        self.observed_events = EventCollector()
        self.bus.subscribe(
            Subscription(
                name="hvac-event-chain-test-observer",
                topics=(
                    Topics.ai_prediction_events(),
                    Topics.hvac_energy_estimates(),
                    Topics.database_events(),
                ),
                handler_factory=lambda: self.observed_events,
            )
        )

    def tearDown(self):
        Messaging.reset()
        super().tearDown()

    def test_persisted_inputs_produce_partial_hvac_estimates_through_dashboard(self):
        reference_at = timezone.now().replace(microsecond=0)
        self.pipeline.ingest(
            node_id="integration-temperature",
            observation_type="temperature",
            value=22.0,
            unit="C",
            observed_at=reference_at,
            metadata={"zone": {"id": self.zone.code, "label": self.zone.name}},
        )
        self.pipeline.ingest(
            node_id="integration-humidity",
            observation_type="humidity",
            value=50.0,
            unit="%",
            observed_at=reference_at,
            metadata={"zone": {"id": self.zone.code, "label": self.zone.name}},
        )

        forecast_at = reference_at + timedelta(hours=1)
        weather_event = WeatherSnapshotEvent.create(
            snapshot=WeatherSnapshot(
                current=WeatherPoint(reference_at, 10.0, 60.0),
                forecast_h1=WeatherPoint(forecast_at, 12.0, 65.0),
            ),
            generated_at=reference_at,
        )
        weather_snapshot_publisher().publish(weather_event)

        self.assertEqual(
            Observation.objects.filter(zone=self.zone).count(),
            2,
        )
        persisted_weather = WeatherSnapshotRecord.objects.get(event_id=weather_event.event_id)
        self.assertEqual(persisted_weather.forecast_h1_at, forecast_at)
        self.assertTrue(
            any(
                event.type == EventTypes.WEATHER_SNAPSHOT_GENERATED
                and event.event_id == weather_event.event_id
                for event in self.observed_events.events
            )
        )
        persisted_observations = [
            event
            for event in self.observed_events.events
            if event.type == EventTypes.OBSERVATION_PERSISTED
        ]
        self.assertEqual(len(persisted_observations), 2)

        aligned_prediction = ClimatePredictionEvent.create(
            zone_code=self.zone.code,
            generated_at=reference_at,
            target_at=forecast_at,
            predicted_temperature_c=23.0,
            predicted_humidity_percent=48.0,
            model_version="integration-fixture",
            prediction_mode="experimental",
        )
        misaligned_prediction = ClimatePredictionEvent.create(
            zone_code=self.zone.code,
            generated_at=reference_at,
            target_at=forecast_at + timedelta(minutes=10),
            predicted_temperature_c=23.5,
            predicted_humidity_percent=49.0,
            model_version="integration-fixture",
            prediction_mode="experimental",
        )
        publisher = climate_composition.prediction_publisher()

        async def receive_hvac_event(communicator, event_id):
            for _ in range(6):
                message = await communicator.receive_json_from(timeout=5)
                if (
                    message.get("event") == "hvac_energy_estimate.created"
                    and message["data"].get("hvac_energy_estimate_event_id") == event_id
                ):
                    return message
            raise AssertionError(f"WebSocket did not receive HVAC estimate {event_id}.")

        async def scenario():
            communicator = WebsocketCommunicator(
                URLRouter(websocket_urlpatterns),
                "/ws/dashboard/",
            )
            connected, _ = await communicator.connect()
            self.assertTrue(connected)
            self.assertEqual(
                await communicator.receive_json_from(timeout=5),
                {"event": "realtime.connected"},
            )
            snapshot = await communicator.receive_json_from(timeout=5)
            self.assertEqual(snapshot["event"], "dashboard.snapshot")

            await sync_to_async(publisher.publish_prediction)(aligned_prediction)
            aligned_estimate_id = next(
                event.event_id
                for event in reversed(self.observed_events.events)
                if event.type == EventTypes.HVAC_ENERGY_ESTIMATE_GENERATED
                and event.payload["zone_code"] == self.zone.code
                and event.payload["future_h1_status"] == "partial"
            )
            aligned_message = await receive_hvac_event(
                communicator, aligned_estimate_id
            )

            await sync_to_async(publisher.publish_prediction)(misaligned_prediction)
            misaligned_estimate_id = next(
                event.event_id
                for event in reversed(self.observed_events.events)
                if event.type == EventTypes.HVAC_ENERGY_ESTIMATE_GENERATED
                and event.payload["zone_code"] == self.zone.code
                and "weather_prediction_timestamp_mismatch"
                in event.payload["future_h1_missing_inputs"]
            )
            misaligned_message = await receive_hvac_event(
                communicator, misaligned_estimate_id
            )
            await communicator.disconnect()
            return aligned_message, misaligned_message

        aligned_message, misaligned_message = async_to_sync(scenario)()

        persisted_predictions = ClimatePrediction.objects.filter(zone=self.zone)
        self.assertEqual(persisted_predictions.count(), 2)
        for prediction in (aligned_prediction, misaligned_prediction):
            self.assertTrue(
                any(
                    event.type == EventTypes.CLIMATE_PREDICTION_GENERATED
                    and event.event_id == prediction.event_id
                    for event in self.observed_events.events
                )
            )
            self.assertTrue(
                any(
                    event.type == EventTypes.CLIMATE_PREDICTION_PERSISTED
                    and event.payload["prediction_event_id"] == prediction.event_id
                    for event in self.observed_events.events
                )
            )

        generated_events = [
            event
            for event in self.observed_events.events
            if event.type == EventTypes.HVAC_ENERGY_ESTIMATE_GENERATED
            and event.payload["zone_code"] == self.zone.code
        ]
        aligned_generated = next(
            event
            for event in reversed(generated_events)
            if event.payload["future_h1_status"] == "partial"
        )
        misaligned_generated = next(
            event
            for event in reversed(generated_events)
            if "weather_prediction_timestamp_mismatch"
            in event.payload["future_h1_missing_inputs"]
        )

        for generated in (aligned_generated, misaligned_generated):
            record = HVACEnergyEstimate.objects.get(event_id=generated.event_id)
            self.assertEqual(record.calculation_mode, "experimental")
            self.assertEqual(record.current_status, "partial")
            self.assertIsNotNone(record.current)
            persisted_event = next(
                event
                for event in self.observed_events.events
                if event.type == EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED
                and event.payload["hvac_energy_estimate_event_id"] == generated.event_id
            )
            self.assertEqual(
                persisted_event.payload["hvac_energy_estimate_id"],
                record.pk,
            )
            self.assertEqual(persisted_event.source, "database")

        aligned_record = HVACEnergyEstimate.objects.get(
            event_id=aligned_generated.event_id
        )
        self.assertEqual(aligned_record.future_h1_status, "partial")
        self.assertIsNotNone(aligned_record.future_h1)
        self.assertNotIn("estimated_power_w", aligned_record.current)
        self.assertNotIn("estimated_power_w", aligned_record.future_h1)
        self.assertGreater(aligned_record.current["partial_subtotal_power_w"], 0)
        self.assertGreater(aligned_record.future_h1["partial_subtotal_power_w"], 0)
        self.assertEqual(
            aligned_record.current["indoor_temperature_source"],
            "gridd_observation",
        )
        self.assertEqual(
            aligned_record.current["indoor_humidity_source"],
            "gridd_observation",
        )
        self.assertEqual(
            aligned_record.current["outdoor_temperature_source"],
            "open_meteo_current",
        )
        self.assertEqual(
            aligned_record.current["weather_at"],
            reference_at.isoformat(),
        )
        self.assertEqual(
            aligned_record.future_h1["indoor_temperature_source"],
            "ai_prediction",
        )
        self.assertEqual(
            aligned_record.future_h1["indoor_humidity_source"],
            "ai_prediction",
        )
        self.assertEqual(
            aligned_record.future_h1["outdoor_temperature_source"],
            "open_meteo_h1_forecast",
        )
        self.assertEqual(
            aligned_record.future_h1["weather_at"],
            forecast_at.isoformat(),
        )
        self.assertEqual(
            aligned_record.future_h1["target_at"],
            forecast_at.isoformat(),
        )
        self.assertEqual(
            aligned_message["data"]["current_status"],
            "partial",
        )
        self.assertEqual(
            aligned_message["data"]["future_h1_status"],
            "partial",
        )

        misaligned_record = HVACEnergyEstimate.objects.get(
            event_id=misaligned_generated.event_id
        )
        self.assertEqual(misaligned_record.future_h1_status, "unavailable")
        self.assertIsNone(misaligned_record.future_h1)
        self.assertIn(
            "weather_prediction_timestamp_mismatch",
            misaligned_record.future_h1_missing_inputs,
        )
        self.assertEqual(
            misaligned_message["data"]["current_status"],
            "partial",
        )
        self.assertEqual(
            misaligned_message["data"]["future_h1_status"],
            "unavailable",
        )
        self.assertIsNone(misaligned_message["data"]["future_h1"])
