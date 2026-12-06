from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from dt_services.hvac_energy_estimation.adapters.messaging.energy_consumer import EnergyConsumer
from dt_services.hvac_energy_estimation.adapters.messaging.energy_estimate_producer import EnergyEstimateProducer
from dt_data_distribution.contracts.topics import Topics
from shared.kernel.events.event_types import EventTypes
from dt_data_distribution.messaging import Event, InboundMessage, MessageRejected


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

    def test_scenario_parameters_produce_explicit_partial_current_estimates(self):
        consumer, producer = self.make_consumer()
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        for zone_code in self.ZONE_CODES:
            self.populate_observations(consumer, zone_code)

        latest_by_zone = {
            item["payload"]["zone_code"]: item["payload"]
            for item in producer.events
        }
        self.assertEqual(set(latest_by_zone), set(self.ZONE_CODES))
        for estimate in latest_by_zone.values():
            self.assertEqual(estimate["current_status"], "partial")
            self.assertEqual(estimate["current"]["basis"], "hypothetical_hvac_scenario")
            self.assertNotIn("estimated_power_w", estimate["current"])
            self.assertIn("partial_subtotal_power_w", estimate["current"])
            self.assertIn("partial_subtotal_energy_wh", estimate["current"])
            self.assertIn("fan_power_w", estimate["current"]["components"])
            self.assertIn("compressor_power_w", estimate["current"]["components"])
            self.assertEqual(estimate["current"]["occupancy"], 2.0)
            self.assertIn("Vdot=480 CFM", " ".join(estimate["current"]["assumptions"]))
            self.assertIn("total_power_unresolved_0.001_excluded", estimate["current_missing_inputs"])

    def test_h1_estimate_accepts_forecast_inputs_and_publishes_experimental_result(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer()
        self.populate_observations(consumer, zone_code)
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "partial")
        self.assertEqual(estimate["future_h1_status"], "partial")
        self.assertEqual(estimate["future_h1"]["weather_at"], self.weather()["forecast_h1_at"])
        self.assertEqual(estimate["future_h1"]["target_at"], self.prediction(zone_code)["target_at"])
        self.assertIsNone(estimate["future_h1"]["occupancy"])
        self.assertEqual(estimate["calculation_mode"], "experimental")
        self.assertIn(
            "terme additif 0.001 exclu; sous-total non total",
            estimate["future_h1"]["assumptions"],
        )
        self.assertRegex(
            producer.events[-1]["event_id"],
            r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$",
        )
        self.assertEqual(producer.events[-1]["occurred_at"], estimate["generated_at"])

    def test_current_weather_is_valid_after_five_minutes_with_original_timestamp(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer()
        weather_at = self.NOW - timedelta(minutes=7)
        weather = {
            **self.weather(),
            "current_at": weather_at.isoformat(),
        }
        self.populate_observations(consumer, zone_code)
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, weather)

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "partial")
        self.assertEqual(estimate["current"]["weather_at"], weather_at.isoformat())
        self.assertNotIn("open_meteo_weather", estimate["current_missing_inputs"])
        self.assertNotIn("outdoor_temperature", estimate["current_missing_inputs"])
        self.assertNotIn("input_timestamp_skew", estimate["current_missing_inputs"])

    def test_current_weather_is_unavailable_after_its_fifteen_minute_validity(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer()
        weather = {
            **self.weather(),
            "current_at": (self.NOW - timedelta(minutes=16)).isoformat(),
        }
        self.populate_observations(consumer, zone_code)
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, weather)

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "unavailable")
        self.assertIn("open_meteo_weather", estimate["current_missing_inputs"])
        self.assertIn("outdoor_temperature", estimate["current_missing_inputs"])

    def test_h1_estimate_uses_prediction_instead_of_requiring_current_indoor_temperature(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer()
        self.deliver(
            consumer,
            EventTypes.OBSERVATION_PERSISTED,
            self.observation(zone_code, "occupancy", 2, "person"),
        )
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "unavailable")
        self.assertEqual(estimate["future_h1_status"], "partial")
        self.assertIsNone(estimate["future_h1"]["occupancy"])

    def test_missing_occupancy_is_not_replaced_with_a_default(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer()
        self.deliver(
            consumer,
            EventTypes.OBSERVATION_PERSISTED,
            self.observation(zone_code, "temperature", 22.0, "C"),
        )
        self.deliver(
            consumer,
            EventTypes.OBSERVATION_PERSISTED,
            self.observation(zone_code, "humidity", 50.0, "%"),
        )
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "partial")
        self.assertIsNone(estimate["current"]["occupancy"])
        self.assertNotIn("occupancy", estimate["current_missing_inputs"])
        self.assertEqual(estimate["future_h1_status"], "partial")
        self.assertIsNone(estimate["future_h1"]["occupancy"])
        self.assertNotIn("occupancy", estimate["future_h1_missing_inputs"])

    def test_h1_weather_must_match_prediction_target(self):
        zone_code = "open-workspace"
        consumer, producer = self.make_consumer()
        self.populate_observations(consumer, zone_code)
        weather = {
            **self.weather(),
            "forecast_h1_at": "2026-11-15T19:10:00+00:00",
        }
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, weather)
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "partial")
        self.assertEqual(estimate["future_h1_status"], "unavailable")
        self.assertIn(
            "weather_prediction_timestamp_mismatch",
            estimate["future_h1_missing_inputs"],
        )

    def test_expired_weather_snapshot_is_rejected_until_refreshed(self):
        zone_code = "open-workspace"
        clock = {"now": self.NOW}
        producer = RecordingProducer()
        consumer = EnergyConsumer(
            producer=producer,
            parameters_by_zone={},
            now=lambda: clock["now"],
        )
        self.populate_observations(consumer, zone_code)
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, self.weather())
        self.deliver(consumer, EventTypes.CLIMATE_PREDICTION_PERSISTED, self.prediction(zone_code))

        clock["now"] += timedelta(minutes=11)
        for metric, value, unit in (
            ("temperature", 22.0, "C"),
            ("humidity", 50.0, "%"),
            ("occupancy", 2, "person"),
        ):
            updated = {
                **self.observation(zone_code, metric, value, unit),
                "id": f"{zone_code}-{metric}-renewed",
                "observed_at": clock["now"].isoformat(),
                "received_at": clock["now"].isoformat(),
            }
            self.deliver(consumer, EventTypes.OBSERVATION_PERSISTED, updated)

        expired_estimate = producer.events[-1]["payload"]
        self.assertEqual(expired_estimate["current_status"], "unavailable")
        self.assertIn("open_meteo_weather", expired_estimate["current_missing_inputs"])
        self.assertIn("outdoor_temperature", expired_estimate["current_missing_inputs"])
        self.assertIn("open_meteo_weather", expired_estimate["future_h1_missing_inputs"])
        self.assertNotIn("indoor_h1_prediction", expired_estimate["future_h1_missing_inputs"])

        refreshed_weather = {
            **self.weather(),
            "generated_at": clock["now"].isoformat(),
        }
        self.deliver(consumer, EventTypes.WEATHER_SNAPSHOT_PERSISTED, refreshed_weather)

        refreshed_estimate = producer.events[-1]["payload"]
        self.assertEqual(refreshed_estimate["current_status"], "partial")
        self.assertEqual(refreshed_estimate["future_h1_status"], "partial")
        self.assertEqual(refreshed_estimate["current"]["weather_at"], self.weather()["current_at"])
        self.assertEqual(
            refreshed_estimate["future_h1"]["weather_at"],
            self.prediction(zone_code)["target_at"],
        )

    def test_startup_restores_persisted_inputs_without_synthetic_output(self):
        zone_code = "open-workspace"
        observations = [
            self.observation(zone_code, "temperature", 22.0, "C"),
            self.observation(zone_code, "humidity", 50.0, "%"),
            self.observation(zone_code, "occupancy", 2, "person"),
        ]
        producer = RecordingProducer()
        consumer = EnergyConsumer(
            producer=producer,
            parameters_by_zone={},
            now=lambda: self.NOW + timedelta(seconds=30),
            state_loader=lambda: (observations, self.weather(), [self.prediction(zone_code)]),
        )
        consumer.on_start()
        self.assertEqual(producer.events, [])

        updated_temperature = {
            **self.observation(zone_code, "temperature", 22.0, "C"),
            "id": f"{zone_code}-temperature-after-restart",
            "observed_at": (self.NOW + timedelta(seconds=30)).isoformat(),
            "received_at": (self.NOW + timedelta(seconds=30)).isoformat(),
        }
        self.deliver(consumer, EventTypes.OBSERVATION_PERSISTED, updated_temperature)

        estimate = producer.events[-1]["payload"]
        self.assertEqual(estimate["current_status"], "partial")
        self.assertEqual(estimate["future_h1_status"], "partial")
        self.assertNotIn("open_meteo_weather", estimate["current_missing_inputs"])
        self.assertNotIn("indoor_h1_prediction", estimate["future_h1_missing_inputs"])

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
        with self.assertLogs("dt_services.hvac_energy_estimation", level="WARNING") as logs:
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
        with self.assertLogs("dt_services.hvac_energy_estimation", level="WARNING"):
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
