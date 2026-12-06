from unittest.mock import patch

from channels.layers import InMemoryChannelLayer
from django.test import SimpleTestCase

from dt_services.monitoring_and_history.realtime.adapters.messaging.realtime_consumer import RealtimeConsumer
from dt_services.monitoring_and_history.realtime.adapters.websocket.realtime_broadcaster import RealtimeBroadcaster
from dt_services.monitoring_and_history.realtime.core.domain.realtime_groups import RealtimeGroups
from dt_services.monitoring_and_history.realtime.core.services.realtime_relay_service import RealtimeRelayService
from shared.kernel.events.event_types import EventTypes
from dt_data_distribution.messaging import Event, InboundMessage, MessageRejected


class RecordingBroadcaster:
    def __init__(self):
        self.calls = []

    def observation_created(self, payload):
        self.calls.append(("observation", payload["id"]))

    def climate_prediction_created(self, payload):
        self.calls.append(("prediction", payload))

    def weather_snapshot_created(self, payload):
        self.calls.append(("weather", payload))

    def hvac_energy_estimate_created(self, payload):
        self.calls.append(("hvac_energy_estimate", payload))

    def alerts_changed(self, payload):
        self.calls.append(("alerts", payload))

    def zones_changed(self, payload):
        self.calls.append(("zones", payload))


class StubSnapshots:
    def __init__(self, fail=False):
        self.fail = fail

    def alerts(self):
        if self.fail:
            raise RuntimeError("base indisponible")
        return {"active": [{"id": 1}], "history": []}

    def zones(self):
        return [{"code": "salle"}]


class RealtimeConsumerTests(SimpleTestCase):
    @staticmethod
    def prediction_payload(zone_code="open-workspace", prediction_mode="experimental"):
        return {
            "prediction_id": 17,
            "prediction_event_id": "4b9ab2a9-98a8-47d1-92d0-b794957ca4a7",
            "zone_code": zone_code,
            "generated_at": "2026-11-15T18:00:00+00:00",
            "target_at": "2026-11-15T19:00:00+00:00",
            "predicted_temperature_c": 23.5,
            "predicted_humidity_percent": 45.0,
            "model_version": "zone-1-test",
            "prediction_mode": prediction_mode,
        }

    @staticmethod
    def weather_payload():
        return {
            "weather_snapshot_id": 8,
            "weather_snapshot_event_id": "88b8053b-634b-4a43-92b0-c22bed310001",
            "generated_at": "2026-11-15T18:00:00+00:00",
            "provider": "open-meteo",
            "current_at": "2026-11-15T18:00:00+00:00",
            "current_temperature_c": 18.5,
            "current_relative_humidity_percent": 55.0,
            "forecast_h1_at": "2026-11-15T19:00:00+00:00",
            "forecast_h1_temperature_c": 19.0,
            "forecast_h1_relative_humidity_percent": 57.0,
        }

    @staticmethod
    def hvac_energy_estimate_payload(zone_code="open-workspace"):
        return {
            "hvac_energy_estimate_id": 25,
            "hvac_energy_estimate_event_id": "9e94d913-9560-4b10-8f37-74675555bb00",
            "zone_code": zone_code,
            "generated_at": "2026-11-15T18:00:00+00:00",
            "calculation_mode": "experimental",
            "current_status": "unavailable",
            "current_missing_inputs": ["hvac_parameters.airflow_cfm"],
            "current": None,
            "future_h1_status": "unavailable",
            "future_h1_missing_inputs": ["indoor_h1_prediction"],
            "future_h1": None,
            "validation_warnings": ["estimate_is_experimental"],
        }

    def deliver(self, consumer, *events):
        for event in events:
            consumer.handle(InboundMessage(topic="gridd.backend.database.events", value=event.encode()))

    def test_relays_persisted_facts_with_their_data_and_ignores_the_rest(self):
        broadcaster = RecordingBroadcaster()
        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(type=EventTypes.OBSERVATION_PERSISTED, payload={"id": 7, "zone_code": "salle"}),
            Event(type=EventTypes.ALARM_RULE_CHANGED, payload={"rule_id": 1}),
            Event(type=EventTypes.ALERTS_CHANGED, payload={"zone_code": "salle"}),
            Event(type=EventTypes.ZONES_CHANGED, payload={"zone_code": "salle"}),
        )
        self.assertEqual(
            broadcaster.calls,
            [
                ("observation", 7),
                ("alerts", {"active": [{"id": 1}], "history": []}),
                ("zones", [{"code": "salle"}]),
            ],
        )

    def test_database_failure_does_not_break_the_consumer(self):
        broadcaster = RecordingBroadcaster()
        with self.assertLogs("dt_services.monitoring_and_history.realtime.core.services.realtime_relay_service", level="ERROR"):
            self.deliver(
                RealtimeConsumer(broadcaster, StubSnapshots(fail=True)),
                Event(type=EventTypes.ALERTS_CHANGED, payload={"zone_code": "salle"}),
            )
        self.assertEqual(broadcaster.calls, [])

    def test_persisted_prediction_is_validated_and_routed_with_all_fields(self):
        broadcaster = RecordingBroadcaster()
        payload = self.prediction_payload(prediction_mode="operational")
        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(
                type=EventTypes.CLIMATE_PREDICTION_PERSISTED,
                payload=payload,
                source="database",
            ),
        )
        self.assertEqual(broadcaster.calls, [("prediction", payload)])

    def test_persisted_weather_snapshot_is_validated_and_routed_with_all_fields(self):
        broadcaster = RecordingBroadcaster()
        payload = RealtimeConsumerTests.weather_payload()
        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(
                type=EventTypes.WEATHER_SNAPSHOT_PERSISTED,
                payload=payload,
                source="database",
            ),
        )
        self.assertEqual(broadcaster.calls, [("weather", payload)])

    def test_persisted_hvac_estimate_is_validated_and_routed(self):
        payload = self.hvac_energy_estimate_payload("salle-cours")
        broadcaster = RecordingBroadcaster()
        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(
                type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
                payload=payload,
                source="database",
            ),
        )
        self.assertEqual(broadcaster.calls, [("hvac_energy_estimate", payload)])

    def test_legacy_total_estimate_is_normalized_to_watts_and_watt_hours(self):
        payload = self.hvac_energy_estimate_payload()
        payload.update(
            {
                "current_status": "estimated",
                "current_missing_inputs": [],
                "current": {
                    "estimated_power_kw": 2.4,
                    "estimated_energy_kwh": 2.4,
                    "duration_hours": 1.0,
                    "indoor_wet_bulb_temperature_c": 16.0,
                    "indoor_wet_bulb_temperature_f": 60.8,
                    "outdoor_dry_bulb_temperature_f": 50.0,
                    "occupancy": 2.0,
                    "weather_at": "2026-11-15T18:00:00+00:00",
                },
            }
        )
        broadcaster = RecordingBroadcaster()

        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(
                type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
                payload=payload,
                source="database",
            ),
        )

        values = broadcaster.calls[0][1]["current"]
        self.assertEqual(values["estimated_power_w"], 2400.0)
        self.assertEqual(values["estimated_energy_wh"], 2400.0)
        self.assertNotIn("estimated_power_kw", values)

    def test_partial_hvac_subtotals_are_relayed_with_hypotheses(self):
        payload = self.hvac_energy_estimate_payload()
        payload.update(
            {
                "current_status": "partial",
                "current_missing_inputs": ["total_power_kw_unresolved"],
                "current": {
                    "basis": "hypothetical_hvac_scenario",
                    "partial_subtotal_power_kw": 0.02,
                    "partial_subtotal_energy_kwh": 0.02,
                    "duration_hours": 1.0,
                    "components": {
                        "fan_power_w": 20.0,
                        "fan_power_kw": 0.02,
                        "compressor_power_kw": None,
                        "auxiliary_power_kw": None,
                        "condensate_pan_power_kw": 0.0,
                    },
                    "included_components": ["fan_power_kw", "condensate_pan_power_kw"],
                    "component_unavailable": {
                        "compressor_power_kw": "unresolved",
                        "auxiliary_power_kw": "unresolved",
                    },
                    "assumptions": ["Vdot=480 CFM; scénario seulement"],
                    "indoor_temperature_source": "gridd_observation",
                    "indoor_humidity_source": "gridd_observation",
                    "outdoor_temperature_source": "open_meteo_current",
                    "indoor_wet_bulb_temperature_c": 16.0,
                    "indoor_wet_bulb_temperature_f": 60.8,
                    "outdoor_dry_bulb_temperature_f": 50.0,
                    "occupancy": None,
                    "weather_at": "2026-11-15T18:00:00+00:00",
                    "target_at": None,
                },
            }
        )
        broadcaster = RecordingBroadcaster()

        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(
                type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
                payload=payload,
                source="database",
            ),
        )

        relayed = broadcaster.calls[0][1]
        self.assertEqual(relayed["current_status"], "partial")
        self.assertEqual(relayed["current"]["basis"], "hypothetical_hvac_scenario")
        self.assertIsNone(relayed["current"]["occupancy"])
        self.assertEqual(relayed["current"]["partial_subtotal_power_w"], 20.0)
        self.assertEqual(relayed["current"]["partial_subtotal_energy_wh"], 20.0)
        self.assertEqual(relayed["current"]["components"]["fan_power_w"], 20.0)
        self.assertNotIn("fan_power_kw", relayed["current"]["components"])
        self.assertNotIn("estimated_power_w", relayed["current"])

    def test_legacy_hvac_values_with_unresolved_pdf_units_are_suppressed(self):
        payload = {
            **self.hvac_energy_estimate_payload(),
            "current_status": "estimated",
            "current_missing_inputs": [],
            "current": {
                "estimated_power_kw": 3848565.2,
                "estimated_energy_kwh": 3848565.2,
                "duration_hours": 1.0,
                "indoor_wet_bulb_temperature_c": 15.4,
                "indoor_wet_bulb_temperature_f": 59.7,
                "outdoor_dry_bulb_temperature_f": 51.8,
                "occupancy": 2.0,
                "weather_at": "2026-11-15T18:00:00+00:00",
            },
            "future_h1_status": "estimated",
            "future_h1_missing_inputs": [],
            "future_h1": {
                "estimated_power_kw": 3848559.6,
                "estimated_energy_kwh": 3848559.6,
                "duration_hours": 1.0,
                "indoor_wet_bulb_temperature_c": 16.0,
                "indoor_wet_bulb_temperature_f": 60.8,
                "outdoor_dry_bulb_temperature_f": 53.6,
                "occupancy": 2.0,
                "weather_at": "2026-11-15T19:00:00+00:00",
            },
            "validation_warnings": [
                "fan_power_formula_conflicts_with_the_documented_specific_power",
                "hvac_power_units_require_equipment_owner_confirmation",
            ],
        }
        broadcaster = RecordingBroadcaster()
        self.deliver(
            RealtimeConsumer(broadcaster, StubSnapshots()),
            Event(
                type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
                payload=payload,
                source="database",
            ),
        )

        sanitized = broadcaster.calls[0][1]
        self.assertEqual(sanitized["current_status"], "unavailable")
        self.assertIsNone(sanitized["current"])
        self.assertIn(
            "official_pdf_power_units_unresolved",
            sanitized["current_missing_inputs"],
        )
        self.assertEqual(sanitized["future_h1_status"], "unavailable")
        self.assertIsNone(sanitized["future_h1"])

    def test_invalid_or_untrusted_hvac_estimates_are_rejected(self):
        payload = self.hvac_energy_estimate_payload()
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())
        invalid = [
            {**payload, "calculation_mode": "operational"},
            {**payload, "zone_code": ""},
            {**payload, "current_status": "estimated"},
            {**payload, "current_missing_inputs": []},
        ]
        for candidate in invalid:
            with self.subTest(payload=candidate):
                with self.assertRaises(MessageRejected):
                    self.deliver(
                        consumer,
                        Event(
                            type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
                            payload=candidate,
                            source="database",
                        ),
                    )
        with self.assertRaises(MessageRejected):
            self.deliver(
                consumer,
                Event(
                    type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
                    payload=payload,
                    source="untrusted",
                ),
            )
        self.assertEqual(broadcaster.calls, [])

    def test_invalid_weather_snapshots_are_rejected_without_diffusion(self):
        invalid_payloads = [
            {**self.weather_payload(), "provider": "unknown"},
            {**self.weather_payload(), "forecast_h1_at": "2026-11-15T18:00:00+00:00"},
            {**self.weather_payload(), "current_relative_humidity_percent": 101},
            {key: value for key, value in self.weather_payload().items() if key != "generated_at"},
        ]
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(MessageRejected):
                    self.deliver(
                        consumer,
                        Event(
                            type=EventTypes.WEATHER_SNAPSHOT_PERSISTED,
                            payload=payload,
                            source="database",
                        ),
                    )

        self.assertEqual(broadcaster.calls, [])

    def test_experimental_and_operational_predictions_remain_distinct(self):
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())
        self.deliver(
            consumer,
            Event(
                type=EventTypes.CLIMATE_PREDICTION_PERSISTED,
                payload=self.prediction_payload(prediction_mode="experimental"),
                source="database",
            ),
            Event(
                type=EventTypes.CLIMATE_PREDICTION_PERSISTED,
                payload=self.prediction_payload(
                    zone_code="meeting-room",
                    prediction_mode="operational",
                ),
                source="database",
            ),
        )
        self.assertEqual(
            [call[1]["prediction_mode"] for call in broadcaster.calls],
            ["experimental", "operational"],
        )
        self.assertEqual(
            [call[1]["zone_code"] for call in broadcaster.calls],
            ["open-workspace", "meeting-room"],
        )

    def test_all_six_gridd_zone_codes_are_accepted(self):
        zone_codes = (
            "open-workspace",
            "server-equipment-room",
            "professors-office",
            "individual-work-cubicle-01",
            "meeting-room",
            "individual-work-cubicle-02",
        )
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())

        for zone_code in zone_codes:
            with self.subTest(zone_code=zone_code):
                self.deliver(
                    consumer,
                    Event(
                        type=EventTypes.CLIMATE_PREDICTION_PERSISTED,
                        payload=self.prediction_payload(zone_code=zone_code),
                        source="database",
                    ),
                )

        self.assertEqual(
            [call[1]["zone_code"] for call in broadcaster.calls],
            list(zone_codes),
        )

    def test_invalid_predictions_are_rejected_without_diffusion(self):
        invalid_payloads = []
        invalid_payloads.append({**self.prediction_payload(), "zone_code": "other-zone"})
        invalid_payloads.append({**self.prediction_payload(), "prediction_mode": "preview"})
        invalid_payloads.append({**self.prediction_payload(), "target_at": "2026-11-15T17:00:00+00:00"})
        invalid_payloads.append({**self.prediction_payload(), "generated_at": "2026-11-15T18:00:00"})
        invalid_payloads.append({**self.prediction_payload(), "predicted_temperature_c": float("nan")})
        invalid_payloads.append({**self.prediction_payload(), "prediction_mode": []})
        invalid_payloads.append({key: value for key, value in self.prediction_payload().items() if key != "model_version"})
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(MessageRejected):
                    self.deliver(
                        consumer,
                        Event(
                            type=EventTypes.CLIMATE_PREDICTION_PERSISTED,
                            payload=payload,
                            source="database",
                        ),
                    )

        with self.assertRaises(MessageRejected):
            self.deliver(
                consumer,
                Event(
                    type=EventTypes.CLIMATE_PREDICTION_PERSISTED,
                    payload=self.prediction_payload(),
                    source="untrusted",
                ),
            )
        self.assertEqual(broadcaster.calls, [])


class RealtimeBatchingTests(SimpleTestCase):
    def test_a_burst_of_changes_is_broadcast_once_per_batch(self):
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())
        consumer.begin_batch()
        for _ in range(90):
            consumer.handle(
                InboundMessage(topic="t", value=Event(type=EventTypes.ALERTS_CHANGED, payload={}).encode())
            )
        consumer.handle(InboundMessage(topic="t", value=Event(type=EventTypes.ZONES_CHANGED, payload={}).encode()))
        self.assertEqual(broadcaster.calls, [])
        consumer.end_batch()
        self.assertEqual([kind for kind, _ in broadcaster.calls], ["alerts", "zones"])

    def test_only_the_latest_hvac_estimate_per_zone_is_broadcast_per_batch(self):
        broadcaster = RecordingBroadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())
        consumer.begin_batch()
        for zone, minute in [("salle", 1), ("salle", 3), ("salle", 2), ("bureau", 1)]:
            payload = {
                **RealtimeConsumerTests.hvac_energy_estimate_payload(zone),
                "generated_at": f"2026-11-15T18:0{minute}:00+00:00",
            }
            consumer.handle(
                InboundMessage(
                    topic="t",
                    value=Event(type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED, payload=payload, source="database").encode(),
                )
            )
        self.assertEqual(broadcaster.calls, [])
        consumer.end_batch()
        sent = {payload["zone_code"]: payload["generated_at"] for _, payload in broadcaster.calls}
        self.assertEqual(len(broadcaster.calls), 2)
        self.assertEqual(sent["salle"], "2026-11-15T18:03:00+00:00")


class ObservationBatchingTests(SimpleTestCase):
    def payload(self, sensor, observed_at, zone="salle", metric="temperature"):
        return {"id": f"{sensor}-{observed_at}", "zone_code": zone, "sensor": sensor, "type": metric, "observed_at": observed_at}

    def test_backlog_is_reduced_to_the_latest_value_per_sensor(self):
        from datetime import datetime
        from datetime import timezone as tz

        now = datetime(2026, 11, 14, 20, 0, tzinfo=tz.utc)
        old = [self.payload(1, f"2026-11-14T10:00:{second:02d}+00:00") for second in range(50)]
        old += [self.payload(2, "2026-11-14T10:00:00+00:00")]
        fresh = [self.payload(1, "2026-11-14T19:59:30+00:00"), self.payload(1, "2026-11-14T19:59:35+00:00")]
        kept = RealtimeRelayService.coalesce(old + fresh, now=now)
        self.assertEqual(len(kept), 4)  # 1 ancienne par capteur + toutes les récentes
        self.assertIn("1-2026-11-14T10:00:49+00:00", [item["id"] for item in kept])

    def test_a_batch_gives_one_broadcast(self):
        class Broadcaster(RecordingBroadcaster):
            def observations_created(self, payloads):
                self.calls.append(("batch", len(payloads)))

        broadcaster = Broadcaster()
        consumer = RealtimeConsumer(broadcaster, StubSnapshots())
        consumer.begin_batch()
        for second in range(30):
            event = Event(type=EventTypes.OBSERVATION_PERSISTED, payload=self.payload(1, f"2026-11-01T10:00:{second:02d}+00:00"))
            consumer.handle(InboundMessage(topic="t", value=event.encode()))
        consumer.end_batch()
        self.assertEqual(broadcaster.calls, [("batch", 1)])


class RecordingChannelLayer(InMemoryChannelLayer):
    """Channel layer réel (mémoire) qui enregistre les envois."""

    def __init__(self):
        super().__init__()
        self.sent = []

    async def group_send(self, group, message):
        self.sent.append((group, message))


class RealtimeBroadcasterTests(SimpleTestCase):
    """Passe par le vrai ``_send`` : un test qui remplaçait ``_send`` par un
    mock n'avait pas vu l'erreur « too many values to unpack » en production."""

    def deliver(self, method, payload):
        layer = RecordingChannelLayer()
        with patch(
            "dt_services.monitoring_and_history.realtime.adapters.websocket.realtime_broadcaster.get_channel_layer", return_value=layer
        ), self.assertNoLogs("dt_services.monitoring_and_history.realtime.adapters.websocket.realtime_broadcaster", level="ERROR"):
            getattr(RealtimeBroadcaster(), method)(payload)
        return layer.sent

    def test_hvac_energy_estimate_is_sent_to_dashboard_and_its_zone(self):
        payload = RealtimeConsumerTests.hvac_energy_estimate_payload("salle-cours")
        event = {"type": "hvac_energy_estimate.created", "payload": payload}
        self.assertEqual(
            self.deliver("hvac_energy_estimate_created", payload),
            [(RealtimeGroups.DASHBOARD, event), (RealtimeGroups.zone("salle-cours"), event)],
        )

    def test_weather_snapshot_is_sent_only_to_dashboard(self):
        payload = RealtimeConsumerTests.weather_payload()
        self.assertEqual(
            self.deliver("weather_snapshot_created", payload),
            [(RealtimeGroups.DASHBOARD, {"type": "weather_snapshot.created", "payload": payload})],
        )

    def test_prediction_is_sent_only_to_dashboard_and_its_zone_group(self):
        payload = RealtimeConsumerTests.prediction_payload(zone_code="meeting-room")
        event = {"type": "climate_prediction.created", "payload": payload}
        self.assertEqual(
            self.deliver("climate_prediction_created", payload),
            [(RealtimeGroups.DASHBOARD, event), (RealtimeGroups.zone("meeting-room"), event)],
        )

    def test_every_event_type_reaches_the_channel_layer(self):
        observation = {"zone_code": "salle-cours", "id": 1}
        self.assertEqual(len(self.deliver("observation_created", observation)), 2)
        self.assertEqual(len(self.deliver("observations_created", [observation])), 2)
        self.assertEqual(len(self.deliver("alerts_changed", {"active": []})), 1)
        self.assertEqual(len(self.deliver("zones_changed", [])), 1)

    def test_channel_layer_errors_are_reported_without_raising(self):
        class FailingChannelLayer:
            async def group_send(self, group, event):
                raise RuntimeError("isolated channel layer failure")

        with patch(
            "dt_services.monitoring_and_history.realtime.adapters.websocket.realtime_broadcaster.get_channel_layer",
            return_value=FailingChannelLayer(),
        ):
            with self.assertLogs(
                "dt_services.monitoring_and_history.realtime.adapters.websocket.realtime_broadcaster",
                level="ERROR",
            ):
                RealtimeBroadcaster().climate_prediction_created(
                    RealtimeConsumerTests.prediction_payload()
                )
