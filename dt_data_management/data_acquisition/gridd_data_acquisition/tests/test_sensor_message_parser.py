import json
from datetime import datetime
from datetime import timezone as datetime_timezone

from django.test import SimpleTestCase
from django.utils import timezone

from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.sensor_message_parser import SensorMessageParser
from dt_data_distribution.messaging import InboundMessage, MessageRejected

TOPIC = "gridd.obs.environmental.temperature"


class SensorMessageParserTests(SimpleTestCase):
    def setUp(self):
        self.parser = SensorMessageParser({TOPIC: "temperature"})
        self.received_at = timezone.now()

    def message(self, payload, topic=TOPIC, raw=None, **extra):
        value = raw if raw is not None else json.dumps(payload).encode("utf-8")
        return InboundMessage(topic=topic, value=value, **extra)

    def payload(self, **overrides):
        data = {
            "node_id": "environmental-node01",
            "type": "temperature",
            "value": 25.9,
            "unit": "C",
            "metadata": {"zone": {"id": "professors-office", "label": "Bureau des professeurs"}},
        }
        data.update(overrides)
        return data

    def test_broker_timestamp_is_used_when_payload_has_no_timestamp(self):
        timestamp_ms = 1792423137944
        reading = self.parser.parse(
            self.message(self.payload(), timestamp_ms=timestamp_ms, partition=2, offset=4812),
            self.received_at,
        )
        self.assertEqual(reading.observed_at, datetime.fromtimestamp(timestamp_ms / 1000, tz=datetime_timezone.utc))
        self.assertEqual(reading.metadata["timestamp_source"], "kafka_broker")
        self.assertEqual(
            reading.metadata["_kafka"],
            {"topic": TOPIC, "partition": 2, "offset": 4812, "timestamp_ms": timestamp_ms},
        )
        self.assertNotIn("_kafka", reading.source_metadata)

    def test_redelivered_message_keeps_the_same_event_id(self):
        first = self.parser.parse(self.message(self.payload(), partition=1, offset=7), self.received_at)
        again = self.parser.parse(self.message(self.payload(), partition=1, offset=7), self.received_at)
        other = self.parser.parse(self.message(self.payload(), partition=1, offset=8), self.received_at)
        self.assertEqual(first.event_id, again.event_id)
        self.assertNotEqual(first.event_id, other.event_id)

    def test_payload_timestamp_and_camel_case_fields(self):
        reading = self.parser.parse(
            self.message(self.payload(node_id=None, nodeId="n2", timestamp="2026-10-27T08:00:00-04:00")),
            self.received_at,
        )
        self.assertEqual(reading.node_id, "n2")
        self.assertEqual(reading.metadata["timestamp_source"], "payload")
        self.assertEqual(reading.observed_at.isoformat(), "2026-10-27T08:00:00-04:00")

    def test_invalid_messages_are_rejected(self):
        cases = [
            (self.message(None, raw=b"{pas du json"), "JSON"),
            (self.message(self.payload(), topic="autre.topic"), "topic inconnu"),
            (self.message(self.payload(type="humidity")), "type/topic incohérent"),
            (self.message(self.payload(node_id=None)), "node_id manquant"),
            (self.message({k: v for k, v in self.payload().items() if k != "value"}), "value manquante"),
            (self.message(self.payload(timestamp="hier")), "timestamp invalide"),
            (self.message(self.payload(metadata=[1])), "metadata"),
        ]
        for message, expected in cases:
            with self.subTest(expected=expected), self.assertRaisesMessage(MessageRejected, expected):
                self.parser.parse(message, self.received_at)


class GriddFormatsTests(SimpleTestCase):
    """Messages réels relevés sur le Kafka GRIDD le 2 décembre 2026."""

    LOCATION = {
        "site": {"id": "ets", "label": "École de technologie supérieure"},
        "building": {"id": "A", "label": "Pavillon A"},
        "storey": {"id": "1", "label": "1er étage"},
        "space": {"id": "A-1540", "label": "GRIDD", "type": "laboratory"},
        "zone": {"id": "individual-work-cubicle-01", "label": "Individual work cubicle 01"},
    }

    def parse(self, topic, metric, payload, timestamp_ms=1796243700596):
        parser = SensorMessageParser({topic: metric})
        message = InboundMessage(
            topic=topic, value=json.dumps(payload).encode(), partition=0, offset=1, timestamp_ms=timestamp_ms
        )
        return parser.parse(message, timezone.now())

    def test_acoustic_location_zone_and_iso_timestamp(self):
        from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.zone_resolver import ZoneResolver

        reading = self.parse(
            "gridd.obs.acoustic.sound_level",
            "sound_level",
            {
                "nodeId": "node02",
                "type": "sound_level",
                "value": 52.2,
                "unit": "dBA",
                "timestamp": "2026-12-02T20:35:00.596074+00:00",
                "source": "acoustic-sensor-node",
                "location": self.LOCATION,
            },
        )
        self.assertEqual(reading.node_id, "node02")
        self.assertEqual(reading.observed_at.isoformat(), "2026-12-02T20:35:00.596074+00:00")
        zone = ZoneResolver().resolve(reading.source_metadata, reading.node_id)
        self.assertEqual(zone.code, "individual-work-cubicle-01")
        # Nom de référence français, pas le libellé anglais du capteur.
        self.assertEqual(zone.name, "Cubicule de travail individuel 01")

    def test_environmental_metadata_zone_uses_broker_timestamp(self):
        from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.zone_resolver import ZoneResolver

        reading = self.parse(
            TOPIC,
            "temperature",
            {
                "node_id": "environmental-node01",
                "type": "temperature",
                "value": 25.8,
                "unit": "C",
                "metadata": {**self.LOCATION, "zone": {"id": "professors-office", "label": "Bureau des professeurs"}},
            },
            timestamp_ms=1796243693491,
        )
        self.assertEqual(reading.metadata["timestamp_source"], "kafka_broker")
        self.assertEqual(ZoneResolver().resolve(reading.source_metadata, reading.node_id).code, "professors-office")

    def test_observed_at_is_preferred_over_epoch_milliseconds(self):
        payload = {"nodeId": "door-node02", "value": 1, "unit": "state", "metadata": {}}
        iso = self.parse("t", "door", {**payload, "timestamp": 1796176041522, "observedAt": "2026-12-02T01:47:21.522809+00:00"})
        self.assertEqual(iso.observed_at.isoformat(), "2026-12-02T01:47:21.522809+00:00")
        epoch = self.parse("t", "door", {**payload, "timestamp": 1796176041522})
        self.assertEqual(epoch.observed_at, datetime(2026, 12, 2, 1, 47, 21, 522000, tzinfo=datetime_timezone.utc))
        seconds = self.parse("t", "door", {**payload, "timestamp": 1796176041})
        self.assertEqual(seconds.observed_at, datetime(2026, 12, 2, 1, 47, 21, tzinfo=datetime_timezone.utc))

    def test_occupancy_local_naive_time_is_ignored_for_broker_time_and_default_zone(self):
        from django.conf import settings

        from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.zone_resolver import ZoneResolver

        reading = self.parse(
            "gridd.obs.occupancy.count",
            "occupancy",
            {
                "node_id": "occupancy-camera",
                "type": "occupancy",
                "value": 3,
                "unit": "person",
                "metadata": {
                    "observed_at": "2026-12-02T15:12:27",
                    "source": {"system": "existing-digital-twin", "device_id": "occupant", "room": None},
                },
            },
            timestamp_ms=1796242347526,
        )
        self.assertEqual(reading.observed_at, datetime(2026, 12, 2, 20, 12, 27, 526000, tzinfo=datetime_timezone.utc))
        zone = ZoneResolver(settings.GRIDD_NODE_ZONES).resolve(reading.source_metadata, reading.node_id)
        self.assertEqual(zone.code, "gridd")


class IngestionSubscriptionTests(SimpleTestCase):
    def test_occupancy_topic_resumes_from_its_last_message(self):
        from django.apps import apps

        subscription = apps.get_app_config("gridd_data_acquisition").subscriptions()[0]
        self.assertTrue(subscription.start_at_live_edge)
        self.assertEqual(subscription.state_topics, ("gridd.obs.occupancy.count",))
