import threading
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_point import WeatherPoint
from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot import WeatherSnapshot
from dt_data_management.data_acquisition.external_data_acquisition.core.services.weather_acquisition_scheduler import (
    WeatherAcquisitionScheduler,
)
from dt_data_management.data_acquisition.external_data_acquisition.core.services.weather_acquisition_service import (
    WeatherAcquisitionService,
)


class WeatherAcquisitionServiceTests(unittest.TestCase):
    def test_fetches_and_publishes_one_snapshot(self):
        source = Mock()
        generated_at = datetime(2026, 11, 15, 18, 5, tzinfo=timezone.utc)
        source.fetch.return_value = WeatherSnapshot(
            current=WeatherPoint(generated_at, 18.0, 60.0),
            forecast_h1=WeatherPoint(generated_at.replace(hour=19), 17.5, 62.0),
        )
        publisher = Mock()
        service = WeatherAcquisitionService(
            source,
            publisher,
            clock=lambda: generated_at,
        )

        event_id = service.acquire_and_publish()

        source.fetch.assert_called_once_with()
        publisher.publish.assert_called_once()
        self.assertEqual(event_id, publisher.publish.call_args.args[0].event_id)


class WeatherAcquisitionSchedulerTests(unittest.TestCase):
    def test_exposes_the_configured_interval(self):
        scheduler = WeatherAcquisitionScheduler(Mock(), interval_seconds=5)

        self.assertEqual(scheduler.interval_seconds, 5)

    def test_runs_immediately_and_retries_after_a_logged_failure(self):
        calls = []
        stop_event = threading.Event()

        def acquire():
            calls.append(len(calls))
            if len(calls) == 1:
                raise RuntimeError("temporary acquisition failure")
            stop_event.set()

        clock = {"value": 10.0}

        def wait(delay):
            clock["value"] += delay
            return stop_event.is_set()

        stop_event.wait = wait
        scheduler = WeatherAcquisitionScheduler(acquire, interval_seconds=5, monotonic=lambda: clock["value"])

        with self.assertLogs("dt_data_management.data_acquisition.external_data_acquisition.core.services.weather_acquisition_scheduler", level="ERROR"):
            scheduler.run(stop_event)

        self.assertEqual(calls, [0, 1])

    def test_rejects_non_positive_interval(self):
        with self.assertRaises(ValueError):
            WeatherAcquisitionScheduler(Mock(), interval_seconds=0)
