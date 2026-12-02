from datetime import datetime, timezone

from django.test import SimpleTestCase

from modules.energy.adapters.messaging.energy_consumer import EnergyConsumer
from modules.energy.adapters.messaging.energy_estimate_producer import EnergyEstimateProducer
from shared.contracts.topics import Topics
from shared.kernel.events.event_types import EventTypes
from shared.messaging import Event, InboundMessage, MessageRejected


class RecordingProducer:
    def __init__(self):
        self.events = []

    def generated(self, **kwargs):
        self.events.append(kwargs)


class EnergyConsumerTests(SimpleTestCase):
    NOW = datetime(2026, 11, 15, 18, 0, tzinfo=timezone.utc)
    ZONE_CODES = (
        "open-workspace",
        "server-equipment-room",
        "professors-office",
        "individual-work-cubicle-01",
        "meeting-room",
        "individual-work-cubicle-02",
    )

    def make_consumer(self, parameters=None):
        producer = RecordingProducer()
        consumer = EnergyConsumer(
            producer=producer,
            parameters_by_zone=parameters or {},
            now=lambda: self.NOW,
        )
        return consumer, producer

    @staticmethod
    def deliver(consumer, event_type, payload):
        event = Event(type=event_type, payload=payload, source="database")
        consumer.handle(
            InboundMessage(topic="gridd.backend.database.events", value=event.encode())
        )


    def observation(self, zone_code, metric, value, unit):
        timestamp = self.NOW.isoformat()
        return {
            "id": f"{zone_code}-{metric}",
            "zone_code": zone_code,
            "type": metric,
            "value": value,
            "unit": unit,
            "quality_status": "normal",
            "observed_at": timestamp,
            "received_at": timestamp,
        }

    def weather(self):
        return {
            "weather_snapshot_event_id": "88b8053b-634b-4a43-92b0-c22bed310001",
            "generated_at": self.NOW.isoformat(),
            "provider": "open-meteo",
            "current_at": self.NOW.isoformat(),
            "current_temperature_c": 10.0,
            "current_relative_humidity_percent": 60.0,
            "forecast_h1_at": "2026-11-15T19:00:00+00:00",
            "forecast_h1_temperature_c": 12.0,
            "forecast_h1_relative_humidity_percent": 65.0,
        }

    def prediction(self, zone_code):
        return {
            "zone_code": zone_code,
            "generated_at": self.NOW.isoformat(),
            "target_at": "2026-11-15T19:00:00+00:00",
            "predicted_temperature_c": 22.0,
            "predicted_humidity_percent": 50.0,
        }

    def populate_observations(self, consumer, zone_code):
        for metric, value, unit in (
            ("temperature", 22.0, "C"),
            ("humidity", 50.0, "%"),
            ("occupancy", 2, "person"),
        ):
            self.deliver(
                consumer,
                EventTypes.OBSERVATION_PERSISTED,
                self.observation(zone_code, metric, value, unit),
            )

    def test_missing_hvac_parameters_are_reported_for_all_six_zones(self):
        consumer, producer = self.make_consumer()
        for zone_code in self.ZONE_CODES:
            self.populate_observations(consumer, zone_code)

        latest_by_zone = {
            item["payload"]["zone_code"]: item["payload"]
            for item in producer.events
        }
        self.assertEqual(set(latest_by_zone), set(self.ZONE_CODES))
        for estimate in latest_by_zone.values():
            self.assertEqual(estimate["current_status"], "unavailable")
            self.assertIsNone(estimate["current"])
            self.assertIn("hvac_parameters.airflow_cfm", estimate["current_missing_inputs"])
            self.assertIn("hvac_parameters.mode", estimate["current_missing_inputs"])

    def test_h1_estimate_accepts_forecast_inputs_and_publishes_experimental_result(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer(
            {
                zone_code: {
                    "airflow_cfm": 480,
                    "motor_speed": 400,
                    "mode": "heating",
                }
            }
        )
        self.populate_observations(consumer, zone_code)
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "unavailable")
        self.assertIsNone(estimate["current"])
        self.assertIn("official_pdf_power_units_unresolved", estimate["current_missing_inputs"])
        self.assertEqual(estimate["future_h1_status"], "unavailable")
        self.assertIsNone(estimate["future_h1"])
        self.assertIn("official_pdf_power_units_unresolved", estimate["future_h1_missing_inputs"])
        self.assertEqual(estimate["calculation_mode"], "experimental")
        self.assertRegex(
            producer.events[-1]["event_id"],
            r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$",
        )
        self.assertEqual(producer.events[-1]["occurred_at"], estimate["generated_at"])

    def test_h1_estimate_uses_prediction_instead_of_requiring_current_indoor_temperature(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer(
            {
                zone_code: {
                    "airflow_cfm": 480,
                    "motor_speed": 400,
                    "mode": "heating",
                }
            }
        )
        self.deliver(
            consumer,
            EventTypes.OBSERVATION_PERSISTED,
            self.observation(zone_code, "occupancy", 2, "person"),
        )
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "unavailable")
        self.assertEqual(estimate["future_h1_status"], "unavailable")
        self.assertIsNone(estimate["future_h1"])
        self.assertIn("official_pdf_power_units_unresolved", estimate["future_h1_missing_inputs"])

    def test_untrusted_persisted_data_is_rejected(self):
        consumer, _ = self.make_consumer()
        event = Event(
            type=EventTypes.OBSERVATION_PERSISTED,
            payload=self.observation("open-workspace", "temperature", 22, "C"),
            source="sensor",
        )
        with self.assertRaises(MessageRejected):
            consumer.handle(
                InboundMessage(topic="gridd.backend.database.events", value=event.encode())
            )

    # Une estimation par changement, pas une par mesure.
    def test_unchanged_estimate_is_published_and_logged_once(self):
        consumer, producer = self.make_consumer()
        observation = self.observation("open-workspace", "temperature", 22.0, "C")
        with self.assertLogs("modules.energy", level="WARNING") as logs:
            for _ in range(20):
                self.deliver(consumer, EventTypes.OBSERVATION_PERSISTED, observation)
        self.assertEqual(len(producer.events), 1)
        self.assertEqual(len(logs.records), 1)

    def test_unchanged_estimate_is_republished_after_five_minutes(self):
        from datetime import timedelta

        clock = {"now": self.NOW}
        producer = RecordingProducer()
        consumer = EnergyConsumer(producer=producer, parameters_by_zone={}, now=lambda: clock["now"])
        observation = self.observation("open-workspace", "temperature", 22.0, "C")
        with self.assertLogs("modules.energy", level="WARNING"):
            self.deliver(consumer, EventTypes.OBSERVATION_PERSISTED, observation)
            clock["now"] = self.NOW + timedelta(minutes=6)
            observation = {**observation, "received_at": clock["now"].isoformat(), "observed_at": clock["now"].isoformat()}
            self.deliver(consumer, EventTypes.OBSERVATION_PERSISTED, observation)
        self.assertEqual(len(producer.events), 2)

    def test_backlog_events_update_state_without_publishing(self):
        consumer, producer = self.make_consumer()
        old = "2026-11-15T17:00:00+00:00"  # une heure avant NOW
        observation = {**self.observation("open-workspace", "temperature", 22.0, "C"), "observed_at": old, "received_at": old}
        self.deliver(consumer, EventTypes.OBSERVATION_PERSISTED, observation)
        self.assertEqual(producer.events, [])


class EnergyEstimateProducerTests(SimpleTestCase):
    def test_publishes_the_dedicated_experimental_event(self):
        class Publisher:
            def __init__(self):
                self.published = []

            def publish(self, topic, event, key=None):
                self.published.append((topic, event, key))

        publisher = Publisher()
        payload = {"zone_code": "open-workspace", "generated_at": "2026-11-15T18:00:00+00:00"}
        event_id = "9e94d913-9560-4b10-8f37-74675555bb00"
        EnergyEstimateProducer(publisher).generated(
            payload=payload,
            event_id=event_id,
            occurred_at=payload["generated_at"],
        )

        topic, event, key = publisher.published[0]
        self.assertEqual(topic, Topics.hvac_energy_estimates())
        self.assertEqual(key, payload["zone_code"])
        self.assertEqual(event.type, EventTypes.HVAC_ENERGY_ESTIMATE_GENERATED)
        self.assertEqual(event.source, "energy_estimation_service")
        self.assertEqual(event.event_id, event_id)
        self.assertEqual(event.payload, payload)
