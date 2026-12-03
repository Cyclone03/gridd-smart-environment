import json
import tempfile
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from modules.ingestion.core.services.message_shape_summary import MessageShapeSummary

TOPIC = "gridd.obs.environmental.temperature"


class FakeMessage:
    def __init__(self, topic, partition, offset, value, key=None, headers=None, millis=1_764_700_000_000):
        self._data = (topic, partition, offset, value, key, headers, millis)

    def topic(self):
        return self._data[0]

    def partition(self):
        return self._data[1]

    def offset(self):
        return self._data[2]

    def value(self):
        return self._data[3]

    def key(self):
        return self._data[4]

    def headers(self):
        return self._data[5]

    def timestamp(self):
        return (1, self._data[6])

    def error(self):
        return None


class FakeConsumer:
    """Un topic à une partition contenant ``messages`` (offsets 0..n-1)."""

    def __init__(self, messages):
        self.messages = messages
        self.queue = []
        self.committed = False

    def list_topics(self, timeout=None):
        return SimpleNamespace(topics={TOPIC: SimpleNamespace(partitions={0: None}), "__consumer_offsets": None})

    def get_watermark_offsets(self, partition, timeout=None, cached=None):
        return (0, len(self.messages))

    def assign(self, assignment):
        start = assignment[0].offset
        self.queue = list(self.messages[start:]) if start >= 0 else []

    def unassign(self):
        self.queue = []

    def poll(self, timeout):
        return self.queue.pop(0) if self.queue else None

    def commit(self, *args, **kwargs):
        self.committed = True

    def close(self):
        pass


def message(offset, document):
    raw = document if isinstance(document, bytes) else json.dumps(document).encode()
    return FakeMessage(TOPIC, 0, offset, raw, key=b"node07", headers=[("source", b"gridd")])


@override_settings(KAFKA_SENSOR_TOPICS={TOPIC: "temperature"}, KAFKA_CONSUMER_GROUP_PREFIX="test")
class InspectKafkaCommandTests(SimpleTestCase):
    def run_command(self, consumer, *args):
        out, err = StringIO(), StringIO()
        with mock.patch(
            "modules.ingestion.management.commands.inspect_kafka.KafkaClientFactory"
        ) as factory, mock.patch("modules.ingestion.management.commands.inspect_kafka.KafkaConnectionConfig"):
            factory.return_value.consumer.return_value = consumer
            call_command("inspect_kafka", *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_reports_the_structure_of_the_last_messages_without_committing(self):
        consumer = FakeConsumer(
            [
                message(0, {"node_id": "old", "value": 1}),
                message(1, {"device": {"id": "node07"}, "readings": [{"metric": "temperature", "value": 21.5}]}),
                message(2, {"device": {"id": "node07"}, "readings": [{"metric": "temperature", "value": 21.7}]}),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            out, _ = self.run_command(consumer, "--last", "2", "--output", str(output))
            report = json.loads(output.read_text())

        self.assertIn("readings[].value", out)
        self.assertNotIn('"old"', out)  # seuls les 2 derniers messages
        fields = {field["path"]: field for field in report["topics"][TOPIC]["fields"]}
        self.assertEqual(fields["readings[].value"]["types"], ["float"])
        self.assertEqual(fields["device.id"]["present_in"], 2)
        self.assertEqual(report["topics"][TOPIC]["samples"][0]["key"], "node07")
        self.assertFalse(consumer.committed)

    def test_flags_schema_registry_payloads(self):
        consumer = FakeConsumer([message(0, b"\x00\x00\x00\x00\x2a" + b"\x02avro-bytes")])
        out, _ = self.run_command(consumer)
        self.assertIn("Schema Registry (schéma 42)", out)
        self.assertIn("1 non JSON", out)

    def test_lists_cluster_topics(self):
        consumer = FakeConsumer([message(0, {"value": 1})])
        out, _ = self.run_command(consumer, "--list")
        self.assertIn(TOPIC, out)
        self.assertNotIn("__consumer_offsets", out)


class MessageShapeSummaryTests(SimpleTestCase):
    def test_paths_types_and_presence(self):
        shape = MessageShapeSummary()
        shape.add({"value": 1, "metadata": {"zone": "salle"}})
        shape.add({"value": 2.5, "metadata": None})
        fields = {field["path"]: field for field in shape.fields()}
        self.assertEqual(fields["value"]["types"], ["float", "int"])
        self.assertEqual(fields["metadata"]["types"], ["null", "object"])
        self.assertEqual(fields["metadata.zone"]["present_in"], 1)
        self.assertEqual(fields["metadata.zone"]["of"], 2)


class UnreachableConsumer(FakeConsumer):
    def list_topics(self, timeout=None):
        raise RuntimeError("Broker transport failure")


@override_settings(KAFKA_SENSOR_TOPICS={TOPIC: "temperature"}, KAFKA_CONSUMER_GROUP_PREFIX="test")
class InspectKafkaConnectionTests(InspectKafkaCommandTests.__bases__[0]):
    def test_unreachable_broker_is_a_clear_error(self):
        from django.core.management.base import CommandError

        with self.assertRaisesMessage(CommandError, "Connexion au Kafka capteurs impossible"):
            InspectKafkaCommandTests.run_command(self, UnreachableConsumer([]))


class ReplayDaysOptionTests(SimpleTestCase):
    def test_zero_days_does_nothing(self):
        out = StringIO()
        call_command("replay_sensor_topics", "--days", "0", stdout=out)
        self.assertIn("aucun rejeu", out.getvalue())

    def test_days_and_since_are_exclusive(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("replay_sensor_topics", "--days", "3", "--since", "2026-12-01T00:00:00Z", stdout=StringIO())

    def test_days_starts_n_days_ago(self):
        from datetime import timedelta

        from django.utils import timezone

        captured = {}

        class Replayer:
            def __init__(self, *args, **kwargs):
                pass

            def plan(self, topics, since_ms):
                captured["since_ms"] = since_ms
                return {}

        with mock.patch(
            "modules.ingestion.management.commands.replay_sensor_topics.SensorTopicReplayer", Replayer
        ), mock.patch("modules.ingestion.management.commands.replay_sensor_topics.KafkaClientFactory"), mock.patch(
            "modules.ingestion.management.commands.replay_sensor_topics.KafkaConnectionConfig"
        ), mock.patch("modules.ingestion.management.commands.replay_sensor_topics.sensor_reading_consumer"):
            call_command("replay_sensor_topics", "--days", "3", stdout=StringIO())
        expected = (timezone.now() - timedelta(days=3)).timestamp() * 1000
        self.assertAlmostEqual(captured["since_ms"], expected, delta=60_000)
