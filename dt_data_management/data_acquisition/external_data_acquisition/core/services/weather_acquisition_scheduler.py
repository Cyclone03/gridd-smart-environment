import logging
import threading
import time
from collections.abc import Callable

logger = logging.getLogger(__name__)


class WeatherAcquisitionScheduler:
    """Exécute immédiatement puis périodiquement une acquisition météo."""

    def __init__(
        self,
        acquire: Callable[[], object],
        *,
        interval_seconds: int,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive.")
        self._acquire = acquire
        self._interval_seconds = interval_seconds
        self._monotonic = monotonic

    @property
    def interval_seconds(self) -> int:
        return self._interval_seconds

    def run(self, stop_event: threading.Event) -> None:
        next_run = self._monotonic()
        while not stop_event.is_set():
            now = self._monotonic()
            if next_run <= now:
                try:
                    self._acquire()
                except Exception:
                    logger.exception("Open-Meteo snapshot acquisition failed; the worker will retry.")
                now = self._monotonic()
                next_run += self._interval_seconds
                while next_run <= now:
                    next_run += self._interval_seconds
                continue
            if stop_event.wait(next_run - now):
                break
