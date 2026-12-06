from datetime import datetime, timezone
from unittest.mock import Mock

from django.test import SimpleTestCase

from dt_data_distribution.messaging import InboundMessage, MessageRejected
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.sensor_bridge_policy import (
    SensorBridgePolicy,
)
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.sensor_reading import SensorReading
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.sensor_reading_consumer import (
    SensorReadingConsumer,
)


class SensorBridgePolicyTests(SimpleTestCase):
    def setUp(self):
        self.policy = SensorBridgePolicy(
            node_zones={
                "environmental-node01": "professors-office",
                "environmental-node03": "individual-work-cubicle-02",
                "environmental-node04": "individual-work-cubicle-01",
                "environmental-node05": "open-workspace",
                "environmental-node06": "server-equipment-room",
            },
            allowed_zones={
                "professors-office",
                "individual-work-cubicle-02",
                "individual-work-cubicle-01",
                "open-workspace",
                "server-equipment-room",
            },
        )

    def reading(self, *, node_id, metric, metadata=None):
        return SensorReading(
            event_id="event",
            node_id=node_id,
            metric=metric,
            value=47.0,
            unit="dBA" if metric == "sound_level" else "°C",
            observed_at=datetime.now(timezone.utc),
            received_at=datetime.now(timezone.utc),
            source_metadata=metadata or {},
            metadata=metadata or {},
        )

    def test_confirmed_environmental_node_uses_its_declared_zone(self):
        reading = self.reading(
            node_id="environmental-node01",
            metric="temperature",
            metadata={"zone": {"id": "professors-office"}},
        )
        self.policy.validate(reading)

    def test_environmental_node_without_zone_uses_only_its_confirmed_mapping(self):
        self.policy.validate(self.reading(node_id="environmental-node05", metric="humidity"))

    def test_unknown_environmental_node_is_rejected_even_with_a_declared_zone(self):
        reading = self.reading(
            node_id="unknown-node",
            metric="temperature",
            metadata={"zone": {"id": "professors-office"}},
        )
        with self.assertRaisesMessage(MessageRejected, "nœud environnemental non confirmé"):
            self.policy.validate(reading)

    def test_environmental_zone_mismatch_is_rejected(self):
        reading = self.reading(
            node_id="environmental-node01",
            metric="temperature",
            metadata={"zone": {"id": "open-workspace"}},
        )
        with self.assertRaisesMessage(MessageRejected, "zone déclarée incohérente"):
            self.policy.validate(reading)

    def test_acoustic_reading_requires_a_declared_allowed_zone(self):
        reading = self.reading(
            node_id="node02",
            metric="sound_level",
            metadata={"zone": {"id": "individual-work-cubicle-01"}},
        )
        self.policy.validate(reading)
        with self.assertRaisesMessage(MessageRejected, "zone acoustique absente"):
            self.policy.validate(self.reading(node_id="node02", metric="sound_level"))

    def test_meeting_room_and_occupancy_are_rejected(self):
        meeting_room = self.reading(
            node_id="node04",
            metric="sound_level",
            metadata={"zone": {"id": "meeting-room"}},
        )
        with self.assertRaisesMessage(MessageRejected, "zone hors périmètre"):
            self.policy.validate(meeting_room)
        with self.assertRaisesMessage(MessageRejected, "mesure hors périmètre"):
            self.policy.validate(self.reading(node_id="occupancy-camera", metric="occupancy"))

    def test_consumer_applies_bridge_policy_before_publishing(self):
        reading = self.reading(
            node_id="environmental-node01",
            metric="temperature",
            metadata={"zone": {"id": "open-workspace"}},
        )
        parser = Mock()
        parser.parse.return_value = reading
        service = Mock()
        consumer = SensorReadingConsumer(parser, service, reading_policy=self.policy)

        with self.assertRaisesMessage(MessageRejected, "zone déclarée incohérente"):
            consumer.handle(
                InboundMessage(
                    topic="gridd.obs.environmental.temperature",
                    value=b"{}",
                    key=None,
                    partition=0,
                    offset=1,
                    timestamp_ms=None,
                )
            )

        service.ingest.assert_not_called()
