import signal
import threading

from django.core.management.base import BaseCommand

from dt_data_management.data_acquisition.external_data_acquisition import composition


class Command(BaseCommand):
    help = "Acquiert et publie périodiquement les snapshots Open-Meteo."

    def handle(self, *args, **options):
        stop_event = threading.Event()

        def request_stop(signum, _frame):
            self.stdout.write(f"Arrêt demandé (signal {signum}).")
            stop_event.set()

        original_sigterm = signal.signal(signal.SIGTERM, request_stop)
        original_sigint = signal.signal(signal.SIGINT, request_stop)
        scheduler = composition.weather_acquisition_scheduler()
        self.stdout.write(
            f"Planificateur Open-Meteo démarré (intervalle={scheduler.interval_seconds}s)."
        )
        try:
            scheduler.run(stop_event)
        finally:
            signal.signal(signal.SIGTERM, original_sigterm)
            signal.signal(signal.SIGINT, original_sigint)
