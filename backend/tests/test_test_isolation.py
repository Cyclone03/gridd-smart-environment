import os
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from config.test_runner import LayeredDiscoverRunner
from dt_data_distribution.messaging import Messaging
from dt_data_distribution.messaging.kafka_client_factory import KafkaClientFactory

MANAGE_PATH = Path(__file__).resolve().parents[1] / "manage.py"


class TestIsolationTests(SimpleTestCase):
    def test_manage_test_command_overrides_hostile_environment_before_django_runs(self):
        observed = {}

        def capture_environment(_argv):
            observed.update(
                {
                    "EVENT_BUS": os.environ["EVENT_BUS"],
                    "DB_ENGINE": os.environ["DB_ENGINE"],
                    "SQLITE_PATH": os.environ["SQLITE_PATH"],
                }
            )

        hostile_environment = {
            "EVENT_BUS": "kafka",
            "DB_ENGINE": "postgres",
            "SQLITE_PATH": "C:\\real-database.sqlite3",
        }
        with patch.dict(os.environ, hostile_environment):
            with patch.object(sys, "argv", [str(MANAGE_PATH), "test"]):
                with patch(
                    "django.core.management.execute_from_command_line",
                    side_effect=capture_environment,
                ):
                    runpy.run_path(str(MANAGE_PATH), run_name="__main__")

        self.assertEqual(
            observed,
            {
                "EVENT_BUS": "memory",
                "DB_ENGINE": "sqlite",
                "SQLITE_PATH": ":memory:",
            },
        )

    def test_non_test_commands_preserve_application_environment(self):
        observed = {}

        def capture_environment(_argv):
            observed.update(
                {
                    "EVENT_BUS": os.environ["EVENT_BUS"],
                    "DB_ENGINE": os.environ["DB_ENGINE"],
                    "SQLITE_PATH": os.environ["SQLITE_PATH"],
                }
            )

        application_environment = {
            "EVENT_BUS": "kafka",
            "DB_ENGINE": "postgres",
            "SQLITE_PATH": "C:\\application-database.sqlite3",
        }
        with patch.dict(os.environ, application_environment):
            with patch.object(sys, "argv", [str(MANAGE_PATH), "runserver"]):
                with patch(
                    "django.core.management.execute_from_command_line",
                    side_effect=capture_environment,
                ):
                    runpy.run_path(str(MANAGE_PATH), run_name="__main__")

        self.assertEqual(observed, application_environment)

    def test_runner_rejects_kafka_and_non_memory_databases(self):
        runner = LayeredDiscoverRunner()
        with override_settings(EVENT_BUS="kafka"):
            with self.assertRaisesRegex(ImproperlyConfigured, "EVENT_BUS=memory"):
                runner._assert_isolated_settings()

        with override_settings(
            DATABASES={
                "default": {
                    "ENGINE": "django.db.backends.postgresql",
                    "NAME": "gridd",
                }
            }
        ):
            with self.assertRaisesRegex(ImproperlyConfigured, "SQLite :memory:"):
                runner._assert_isolated_settings()

        with override_settings(
            DATABASES={
                "default": {
                    "ENGINE": "django.db.backends.sqlite3",
                    "NAME": "C:\\real-database.sqlite3",
                }
            }
        ):
            with self.assertRaisesRegex(ImproperlyConfigured, "SQLite :memory:"):
                runner._assert_isolated_settings()

    def test_test_settings_use_memory_bus_and_sqlite_memory(self):
        self.assertEqual(settings.EVENT_BUS, "memory")
        self.assertTrue(settings.DATABASES)
        for database in settings.DATABASES.values():
            self.assertEqual(database["ENGINE"], "django.db.backends.sqlite3")
            database_name = database["NAME"]
            self.assertTrue(
                database_name == ":memory:"
                or (
                    database_name.startswith("file:")
                    and "mode=memory" in database_name
                )
            )

    def test_memory_messaging_does_not_construct_a_kafka_producer(self):
        Messaging.reset()
        self.addCleanup(Messaging.reset)

        with patch.object(KafkaClientFactory, "producer") as producer_factory:
            messaging = Messaging.current()
            messaging.publisher()

        self.assertFalse(messaging.is_kafka)
        producer_factory.assert_not_called()
