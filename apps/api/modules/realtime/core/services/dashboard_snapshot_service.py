import logging
import time

logger = logging.getLogger(__name__)


class DashboardSnapshotService:
    """Données du tableau de bord poussées sur ``/ws/dashboard/``.

    - ``snapshot()`` : état complet envoyé à la connexion (et sur demande) ;
    - ``alerts()`` : alertes actives + historique récent, après ``alerts.changed`` ;
    - ``zones()`` : zones actives, après ``zones.changed``.

    Le navigateur n'a donc plus à interroger ``/api/zones/``,
    ``/api/observations/latest/`` ni ``/api/alerts/`` à intervalle régulier.

    Ports : ``DashboardReader`` (``repository``) et ``DashboardPresenter`` (``mapper``).
    Implémente lui-même le port ``DashboardSnapshots``.
    """

    ACTIVE_ALERTS_LIMIT = 500
    # Au-delà, la durée de chaque partie est journalisée (diagnostic).
    SLOW_SNAPSHOT_SECONDS = 2.0

    def __init__(self, *, repository, mapper, history_days, history_limit):
        self._repository = repository
        self._mapper = mapper
        self._history_days = history_days
        self._history_limit = history_limit

    def snapshot(self) -> dict:
        timings = {}
        started = last = time.perf_counter()

        def lap(name):
            nonlocal last
            now = time.perf_counter()
            timings[name] = now - last
            last = now

        zones = self._repository.zones()
        lap("zones")
        latest = [self._mapper.observation(item) for item in self._repository.latest_observations(zones)]
        lap("mesures")
        estimates = [
            self._mapper.hvac_energy_estimate(item) for item in self._repository.latest_hvac_energy_estimates(zones)
        ]
        lap("estimations HVAC")
        alerts = self.alerts()
        lap("alertes")
        total = time.perf_counter() - started
        if total >= self.SLOW_SNAPSHOT_SECONDS:
            logger.warning(
                "Instantané lent : %.1f s (%s) pour %s zone(s).",
                total,
                ", ".join(f"{name} {seconds:.1f} s" for name, seconds in timings.items()),
                len(zones),
            )
        return {
            "zones": [self._mapper.zone(zone) for zone in zones],
            "latest": latest,
            "hvac_energy_estimates": estimates,
            "alerts": alerts,
        }

    def zones(self) -> list[dict]:
        return [self._mapper.zone(zone) for zone in self._repository.zones()]

    def alerts(self) -> dict:
        return {
            "active": [self._mapper.alert(alert) for alert in self._repository.active_alerts(self.ACTIVE_ALERTS_LIMIT)],
            "history": [
                self._mapper.alert(alert)
                for alert in self._repository.resolved_alerts(days=self._history_days, limit=self._history_limit)
            ],
            "history_days": self._history_days,
        }
