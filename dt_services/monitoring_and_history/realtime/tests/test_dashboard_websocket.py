from datetime import timedelta

from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from dt_data_management.data_storage.models import Alert, HVACEnergyEstimate, Observation, Sensor, Zone
from dt_services.monitoring_and_history.realtime.adapters.websocket.routing import websocket_urlpatterns
from dt_services.monitoring_and_history.realtime.composition import dashboard_snapshot_service, realtime_consumer
from shared.kernel.events import EventTypes
from dt_data_distribution.messaging import Event, InboundMessage

IN_MEMORY_LAYER = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


@override_settings(CHANNEL_LAYERS=IN_MEMORY_LAYER)
class DashboardWebSocketTests(TransactionTestCase):
    """``/ws/dashboard/`` fournit toutes les données du tableau de bord :
    instantané à la connexion, puis changements poussés avec leurs données."""

    def setUp(self):
        self.zone = Zone.objects.create(name="Salle", code="salle")
        Zone.objects.create(name="Inactive", code="inactive", active=False)
        sensor = Sensor.objects.create(node_id="n1", sensor_type="temperature", zone=self.zone, unit="°C")
        now = timezone.now()
        Observation.objects.create(
            sensor=sensor,
            zone=self.zone,
            type="temperature",
            value=20,
            unit="°C",
            observed_at=now - timedelta(minutes=2),
        )
        self.latest = Observation.objects.create(
            sensor=sensor, zone=self.zone, type="temperature", value=21.5, unit="°C", observed_at=now
        )
        self.active = Alert.objects.create(zone=self.zone, code="Y", message="en cours", severity="critical")
        self.resolved = Alert.objects.create(
            zone=self.zone, code="X", message="terminée", severity="warning", active=False, resolved_at=now
        )
        Alert.objects.create(
            zone=self.zone,
            code="Z",
            message="trop ancienne",
            severity="info",
            active=False,
            created_at=now - timedelta(days=30),
        )

    async def connect(self):
        communicator = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/dashboard/")
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        self.assertEqual(await communicator.receive_json_from(), {"event": "realtime.connected"})
        return communicator

    def test_sends_a_complete_snapshot_on_connect_and_on_demand(self):
        async def scenario():
            communicator = await self.connect()
            snapshot = await communicator.receive_json_from(timeout=5)
            await communicator.send_json_to({"action": "snapshot"})
            again = await communicator.receive_json_from(timeout=5)
            await communicator.send_json_to({"action": "ping"})
            pong = await communicator.receive_json_from()
            await communicator.disconnect()
            return snapshot, again, pong

        snapshot, again, pong = async_to_sync(scenario)()
        self.assertEqual(snapshot["event"], "dashboard.snapshot")
        data = snapshot["data"]
        self.assertEqual([zone["code"] for zone in data["zones"]], ["salle"])
        self.assertEqual(data["zones"][0]["metrics"], ["temperature"])
        self.assertEqual([item["id"] for item in data["latest"]], [self.latest.id])
        self.assertEqual(data["latest"][0]["zone_code"], "salle")
        self.assertEqual([alert["id"] for alert in data["alerts"]["active"]], [self.active.id])
        self.assertEqual([alert["id"] for alert in data["alerts"]["history"]], [self.resolved.id])
        self.assertEqual(again, snapshot)
        self.assertEqual(pong, {"event": "pong"})

    def test_pushes_alerts_and_zones_with_their_data(self):
        prediction = {
            "prediction_id": 17,
            "prediction_event_id": "4b9ab2a9-98a8-47d1-92d0-b794957ca4a7",
            "zone_code": "salle",
            "generated_at": "2026-11-15T18:00:00+00:00",
            "target_at": "2026-11-15T19:00:00+00:00",
            "predicted_temperature_c": 23.5,
            "predicted_humidity_percent": 45.0,
            "model_version": "zone-1-test",
            "prediction_mode": "experimental",
        }
        weather = {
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

        async def scenario():
            communicator = await self.connect()
            await communicator.receive_json_from(timeout=5)  # instantané
            layer = get_channel_layer()
            await layer.group_send("dashboard", {"type": "alerts.changed", "payload": {"active": [], "history": []}})
            alerts = await communicator.receive_json_from()
            await layer.group_send("dashboard", {"type": "zones.changed", "payload": [{"code": "salle"}]})
            zones = await communicator.receive_json_from()
            await layer.group_send(
                "dashboard",
                {"type": "climate_prediction.created", "payload": prediction},
            )
            climate_prediction = await communicator.receive_json_from()
            await layer.group_send(
                "dashboard",
                {"type": "weather_snapshot.created", "payload": weather},
            )
            weather_snapshot = await communicator.receive_json_from()
            await layer.group_send("dashboard", {"type": "observations.created", "payload": [{"id": 1}]})
            batch = await communicator.receive_json_from()
            await communicator.disconnect()
            return alerts, zones, climate_prediction, weather_snapshot, batch

        alerts, zones, climate_prediction, weather_snapshot, batch = async_to_sync(scenario)()
        self.assertEqual(alerts, {"event": "alerts.changed", "data": {"active": [], "history": []}})
        self.assertEqual(batch, {"event": "observations.created", "data": [{"id": 1}]})
        self.assertEqual(zones, {"event": "zones.changed", "data": [{"code": "salle"}]})
        self.assertEqual(
            climate_prediction,
            {"event": "climate_prediction.created", "data": prediction},
        )
        self.assertEqual(
            weather_snapshot,
            {"event": "weather_snapshot.created", "data": weather},
        )

    def test_persisted_hvac_estimate_reaches_dashboard_websocket_with_current_and_h1(self):
        generated_at = timezone.now().isoformat()
        current = {
            "estimated_power_kw": 2.4,
            "estimated_energy_kwh": 2.4,
            "duration_hours": 1.0,
            "indoor_wet_bulb_temperature_c": 16.0,
            "indoor_wet_bulb_temperature_f": 60.8,
            "outdoor_dry_bulb_temperature_f": 32.0,
            "occupancy": 2.0,
            "weather_at": generated_at,
        }
        future_h1 = {
            **current,
            "estimated_power_kw": 2.8,
            "estimated_energy_kwh": 2.8,
            "outdoor_dry_bulb_temperature_f": 35.6,
        }
        payload = {
            "hvac_energy_estimate_id": 25,
            "hvac_energy_estimate_event_id": "9e94d913-9560-4b10-8f37-74675555bb00",
            "zone_code": "open-workspace",
            "generated_at": generated_at,
            "calculation_mode": "experimental",
            "current_status": "estimated",
            "current_missing_inputs": [],
            "current": current,
            "future_h1_status": "estimated",
            "future_h1_missing_inputs": [],
            "future_h1": future_h1,
            "validation_warnings": ["estimate_is_experimental"],
        }
        event = Event(
            type=EventTypes.HVAC_ENERGY_ESTIMATE_PERSISTED,
            payload=payload,
            source="database",
        )

        async def scenario():
            communicator = await self.connect()
            await communicator.receive_json_from(timeout=5)  # instantané
            await sync_to_async(realtime_consumer().handle)(
                InboundMessage(
                    topic="gridd.backend.database.events",
                    value=event.encode(),
                )
            )
            message = await communicator.receive_json_from(timeout=5)
            await communicator.disconnect()
            return message

        message = async_to_sync(scenario)()
        normalized_current = {
            "estimated_power_w": 2400.0,
            "estimated_energy_wh": 2400.0,
            "duration_hours": 1.0,
            "indoor_wet_bulb_temperature_c": 16.0,
            "indoor_wet_bulb_temperature_f": 60.8,
            "outdoor_dry_bulb_temperature_f": 32.0,
            "occupancy": 2.0,
            "weather_at": generated_at,
        }
        normalized_future_h1 = {
            **normalized_current,
            "estimated_power_w": 2800.0,
            "estimated_energy_wh": 2800.0,
            "outdoor_dry_bulb_temperature_f": 35.6,
        }
        normalized_payload = {
            **payload,
            "current": normalized_current,
            "future_h1": normalized_future_h1,
        }
        self.assertEqual(
            message,
            {"event": "hvac_energy_estimate.created", "data": normalized_payload},
        )
        self.assertEqual(message["data"]["current"]["estimated_energy_wh"], 2400.0)
        self.assertEqual(message["data"]["future_h1"]["estimated_energy_wh"], 2800.0)

    def test_dashboard_snapshot_normalizes_legacy_power_and_energy_units(self):
        now = timezone.now()
        legacy_current = {
            "estimated_power_kw": 2.4,
            "estimated_energy_kwh": 2.4,
            "duration_hours": 1.0,
            "indoor_wet_bulb_temperature_c": 16.0,
            "indoor_wet_bulb_temperature_f": 60.8,
            "outdoor_dry_bulb_temperature_f": 32.0,
            "occupancy": 2.0,
            "weather_at": now.isoformat(),
        }
        HVACEnergyEstimate.objects.create(
            event_id="9e94d913-9560-4b10-8f37-74675555bb00",
            zone=self.zone,
            generated_at=now,
            calculation_mode="experimental",
            current_status="estimated",
            current_missing_inputs=[],
            current=legacy_current,
            future_h1_status="estimated",
            future_h1_missing_inputs=[],
            future_h1={**legacy_current, "estimated_power_kw": 2.8, "estimated_energy_kwh": 2.8},
            validation_warnings=["estimate_is_experimental"],
        )

        payload = dashboard_snapshot_service().snapshot()["hvac_energy_estimates"][0]

        self.assertEqual(payload["current"]["estimated_power_w"], 2400.0)
        self.assertEqual(payload["current"]["estimated_energy_wh"], 2400.0)
        self.assertEqual(payload["future_h1"]["estimated_power_w"], 2800.0)
        self.assertNotIn("estimated_power_kw", payload["current"])

    def test_dashboard_snapshot_hides_legacy_estimates_with_unresolved_pdf_units(self):
        now = timezone.now()
        unsafe_values = {
            "estimated_power_kw": 3848565.2,
            "estimated_energy_kwh": 3848565.2,
            "duration_hours": 1.0,
            "indoor_wet_bulb_temperature_c": 15.4,
            "indoor_wet_bulb_temperature_f": 59.7,
            "outdoor_dry_bulb_temperature_f": 51.8,
            "occupancy": 2.0,
            "weather_at": now.isoformat(),
        }
        estimate = HVACEnergyEstimate.objects.create(
            event_id="9e94d913-9560-4b10-8f37-74675555bb00",
            zone=self.zone,
            generated_at=now,
            calculation_mode="experimental",
            current_status="estimated",
            current_missing_inputs=[],
            current=unsafe_values,
            future_h1_status="estimated",
            future_h1_missing_inputs=[],
            future_h1=unsafe_values,
            validation_warnings=[
                "fan_power_formula_conflicts_with_the_documented_specific_power",
                "hvac_power_units_require_equipment_owner_confirmation",
            ],
        )

        payload = dashboard_snapshot_service().snapshot()["hvac_energy_estimates"][0]

        self.assertEqual(payload["hvac_energy_estimate_id"], estimate.pk)
        self.assertEqual(payload["current_status"], "unavailable")
        self.assertIsNone(payload["current"])
        self.assertEqual(payload["future_h1_status"], "unavailable")
        self.assertIsNone(payload["future_h1"])


@override_settings(CHANNEL_LAYERS=IN_MEMORY_LAYER)
class SharedSnapshotTests(TransactionTestCase):
    """Des connexions simultanées partagent un seul calcul d'instantané."""

    def test_concurrent_connections_share_one_snapshot_computation(self):
        import asyncio
        from unittest import mock

        from dt_services.monitoring_and_history.realtime.adapters.websocket.dashboard_websocket import DashboardWebSocket

        calls = []

        def slow_snapshot():
            import time

            calls.append(1)
            time.sleep(0.2)
            return {"zones": [], "latest": [], "hvac_energy_estimates": [], "alerts": {}}

        async def scenario():
            communicators = [
                WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/dashboard/") for _ in range(3)
            ]
            await asyncio.gather(*(communicator.connect() for communicator in communicators))
            events = []
            for communicator in communicators:
                await communicator.receive_json_from()  # realtime.connected
                events.append(await communicator.receive_json_from(timeout=5))
                await communicator.disconnect()
            return events

        with mock.patch.object(DashboardWebSocket, "build_snapshot", staticmethod(slow_snapshot)):
            events = async_to_sync(scenario)()
        self.assertEqual([event["event"] for event in events], ["dashboard.snapshot"] * 3)
        self.assertEqual(len(calls), 1)
