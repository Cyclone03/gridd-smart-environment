from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from shared.tests.test_consumer_group_inspector import TOPIC, FakeAdmin, done

ENERGY = "gridd.backend.energy.events"


class StoppedGroupAdmin(FakeAdmin):
    """Groupe arrêté, en retard sur deux topics."""

    def __init__(self):
        self.altered = None

    def describe_consumer_groups(self, groups, request_timeout=None):
        return {groups[0]: done(SimpleNamespace(state=SimpleNamespace(name="EMPTY"), members=[]))}

    def list_consumer_group_offsets(self, request, request_timeout=None):
        from confluent_kafka import ConsumerGroupTopicPartitions, TopicPartition

        group = request[0].group_id
        offsets = [TopicPartition(TOPIC, p, 100) for p in range(3)] + [TopicPartition(ENERGY, p, 50) for p in range(3)]
        return {group: done(ConsumerGroupTopicPartitions(group, offsets))}

    def list_topics(self, timeout=None):
        partitions = SimpleNamespace(partitions={0: None, 1: None, 2: None})
        return SimpleNamespace(topics={TOPIC: partitions, ENERGY: partitions})

    def list_offsets(self, requests, request_timeout=None):
        return {tp: done(SimpleNamespace(offset=1000 if tp.topic == ENERGY else 120)) for tp in requests}

    def alter_consumer_group_offsets(self, requests, request_timeout=None):
        self.altered = requests[0]
        return {requests[0].group_id: done(requests[0])}


@override_settings(
    EVENT_BUS="kafka",
    KAFKA_CONSUMER_GROUP_PREFIX="gridd-backend",
    DATABASE_SUBSCRIBED_TOPICS=(TOPIC, ENERGY),
)
class ResetConsumerOffsetsTests(SimpleTestCase):
    def run_command(self, admin, *args):
        out = StringIO()
        with mock.patch("dt_data_distribution.messaging.kafka_client_factory.KafkaClientFactory.admin", return_value=admin):
            call_command("reset_consumer_offsets", "--module", "database", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        admin = StoppedGroupAdmin()
        out = self.run_command(admin, "--topic", ENERGY, "--to", "latest")
        self.assertIn("950 message(s) sauté(s)", out)
        self.assertNotIn(TOPIC, out)
        self.assertIn("Simulation", out)
        self.assertIsNone(admin.altered)

    def test_execute_moves_only_the_selected_topic(self):
        admin = StoppedGroupAdmin()
        self.run_command(admin, "--topic", ENERGY, "--to", "latest", "--execute")
        moved = {(tp.topic, tp.partition): tp.offset for tp in admin.altered.topic_partitions}
        self.assertEqual(moved, {(ENERGY, 0): 1000, (ENERGY, 1): 1000, (ENERGY, 2): 1000})

    def test_refuses_while_consumers_are_running(self):
        with self.assertRaisesMessage(CommandError, "membre(s) actif(s)"):
            self.run_command(FakeAdmin(), "--to", "latest", "--execute")

    def test_date_requires_a_timezone(self):
        with self.assertRaisesMessage(CommandError, "fuseau"):
            self.run_command(StoppedGroupAdmin(), "--to", "2026-12-02T15:00:00")
