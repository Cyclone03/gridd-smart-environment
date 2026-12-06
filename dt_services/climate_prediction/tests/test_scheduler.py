import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from django.test import SimpleTestCase, override_settings

from dt_services.climate_prediction import composition
from dt_services.climate_prediction.adapters.persistence.file_heartbeat import FileHeartbeat
from dt_services.climate_prediction.core.domain.scheduler_settings import SchedulerSettings
from dt_services.climate_prediction.core.services.prediction_scheduler import PredictionScheduler


class SchedulerSettingsTests(SimpleTestCase):
    def test_prediction_cycles_are_fixed_to_each_utc_hour(self):
        configured = composition.scheduler_settings()
        self.assertEqual(configured.interval_seconds, 3600)
        self.assertEqual(configured.align_seconds, 3600)
        self.assertEqual(configured.align_offset_seconds, 0)

        with override_settings(AI_PREDICTION_HEARTBEAT_PATH="/tmp/prediction-heartbeat"):
            configured = composition.scheduler_settings()

        self.assertEqual(configured.interval_seconds, 3600)
        self.assertEqual(configured.align_seconds, 3600)
        self.assertEqual(configured.align_offset_seconds, 0)
        self.assertEqual(configured.heartbeat_path, Path("/tmp/prediction-heartbeat"))

    def test_rejects_non_positive_schedule_and_heartbeat_intervals(self):
        for values in (
            {"interval_seconds": 0},
            {"heartbeat_interval_seconds": -1},
            {"heartbeat_max_age_seconds": float("nan")},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                SchedulerSettings(**values)


class PredictionSchedulerTests(SimpleTestCase):
    def test_runs_immediately_and_continues_after_a_failed_cycle(self):
        calls = []
        stop_event = threading.Event()

        def run_cycle():
            calls.append(time.monotonic())
            if len(calls) == 1:
                return 1
            stop_event.set()
            return 0

        with TemporaryDirectory() as temp_dir:
            heartbeat = Path(temp_dir) / "heartbeat"
            scheduler = PredictionScheduler(
                run_cycle,
                SchedulerSettings(
                    interval_seconds=0.01,
                    heartbeat_interval_seconds=0.002,
                    heartbeat_max_age_seconds=1,
                    heartbeat_path=heartbeat,
                    align_seconds=0,
                ),
                FileHeartbeat(heartbeat),
            )
            with self.assertLogs("dt_services.climate_prediction.core.services.prediction_scheduler", level="ERROR"):
                scheduler.run(stop_event)

            self.assertTrue(FileHeartbeat(heartbeat).is_fresh(1))

        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(calls[1] - calls[0], 0.008)

    def test_healthcheck_rejects_missing_stale_and_future_heartbeats(self):
        with TemporaryDirectory() as temp_dir:
            heartbeat = Path(temp_dir) / "heartbeat"

            probe = FileHeartbeat(heartbeat)
            self.assertFalse(probe.is_fresh(10, now=100))
            heartbeat.touch()
            self.assertFalse(probe.is_fresh(10, now=heartbeat.stat().st_mtime + 11))
            self.assertFalse(probe.is_fresh(10, now=heartbeat.stat().st_mtime - 1))
            self.assertTrue(probe.is_fresh(10, now=heartbeat.stat().st_mtime + 1))


class SchedulerAlignmentTests(SimpleTestCase):
    """Les cycles démarrent sur les heures entières UTC."""

    def scheduler(self, wall_now, monotonic_now=1000.0):
        return PredictionScheduler(
            lambda: 0,
            SchedulerSettings(align_seconds=3600, align_offset_seconds=0),
            FileHeartbeat("/tmp/unused"),
            monotonic=lambda: monotonic_now,
            wall_clock=lambda: wall_now,
        )

    def test_waits_for_the_next_utc_hour(self):
        hour = datetime(2026, 11, 25, 16, tzinfo=timezone.utc).timestamp()
        scheduler = self.scheduler(wall_now=hour + 22 * 60 + 32)
        with self.assertLogs("dt_services.climate_prediction.core.services.prediction_scheduler", level="INFO"):
            next_run = scheduler.next_run_after(1000.0)
        self.assertAlmostEqual(next_run - 1000.0, 3600 - (22 * 60 + 32))

    def test_runs_now_when_already_on_a_slot_and_keeps_the_interval_aligned(self):
        slot = datetime(2026, 11, 25, 16, tzinfo=timezone.utc).timestamp()
        scheduler = self.scheduler(wall_now=slot)
        with self.assertLogs("dt_services.climate_prediction.core.services.prediction_scheduler", level="INFO"):
            self.assertAlmostEqual(scheduler.next_run_after(1000.0), 1000.0)
            self.assertAlmostEqual(scheduler.next_run_after(1000.0 + 3600), 1000.0 + 3600)

    def test_an_instant_just_past_a_slot_keeps_that_slot(self):
        slot = datetime(2026, 11, 25, 16, tzinfo=timezone.utc).timestamp()
        scheduler = self.scheduler(wall_now=slot + 0.05)
        with self.assertLogs("dt_services.climate_prediction.core.services.prediction_scheduler", level="INFO"):
            self.assertAlmostEqual(scheduler.next_run_after(1000.0), 1000.0 - 0.05)

    def test_alignment_crosses_the_utc_date_boundary(self):
        before_midnight = datetime(2026, 12, 31, 23, 59, 30, tzinfo=timezone.utc).timestamp()
        scheduler = self.scheduler(wall_now=before_midnight)
        with self.assertLogs("dt_services.climate_prediction.core.services.prediction_scheduler", level="INFO"):
            next_run = scheduler.next_run_after(1000.0)
        self.assertAlmostEqual(next_run - 1000.0, 30)

    def test_hourly_cycles_stay_on_the_same_slot(self):
        hour = datetime(2026, 11, 25, 16, tzinfo=timezone.utc).timestamp()
        wall = [hour - 0.5]
        clock = {"mono": 1000.0}
        starts = []

        def run_cycle():
            starts.append(clock["mono"])
            clock["mono"] += 5  # durée du cycle
            if len(starts) == 2:
                stop.set()
            return 0

        stop = threading.Event()
        # Le réveil arrive toujours un peu après l'heure prévue (10 ms).
        stop.wait = lambda delay: clock.__setitem__("mono", clock["mono"] + delay + 0.01) or stop.is_set()
        scheduler = PredictionScheduler(
            run_cycle,
            SchedulerSettings(interval_seconds=3600, align_seconds=3600, align_offset_seconds=0,
                heartbeat_interval_seconds=3600, heartbeat_max_age_seconds=7200,
            ),
            Mock(),
            monotonic=lambda: clock["mono"],
            wall_clock=lambda: wall[0] + (clock["mono"] - 1000.0),
        )
        with self.assertLogs("dt_services.climate_prediction.core.services.prediction_scheduler", level="INFO"):
            scheduler.run(stop)

        self.assertAlmostEqual(starts[1] - starts[0], 3600, places=1)

    def test_alignment_settings_are_validated(self):
        with self.assertRaises(ValueError):
            SchedulerSettings(align_seconds=900, align_offset_seconds=900)
        with self.assertRaises(ValueError):
            SchedulerSettings(align_seconds=-1)
