from datetime import timedelta

from django.db.models import Prefetch
from django.utils import timezone

from dt_data_management.data_storage.models import Alert, HVACEnergyEstimate, Observation, Sensor, Zone
from shared.kernel.metrics import MetricCatalog


class DashboardRepository:
    """Lecture (seule) des données affichées par les tableaux de bord temps réel.

    Adaptateur Django du port ``DashboardReader``.
    """

    def zones(self):
        """Zones actives triées par nom, avec leurs capteurs actifs et leur profil."""
        return list(
            Zone.objects.filter(active=True)
            .select_related("threshold_profile")
            .prefetch_related(
                Prefetch("sensors", queryset=Sensor.objects.filter(active=True), to_attr="active_sensors")
            )
            .order_by("name")
        )

    def latest_observations(self, zones):
        """Dernière observation de chaque zone et de chaque type de mesure.

        Une requête par couple (zone, type) via l'index ``zone, type, -observed_at`` :
        un capteur très bavard ne masque pas une mesure moins fréquente.
        Pas de ``NULLS LAST`` : sous PostgreSQL ce tri n'utilise pas l'index et
        lisait toutes les mesures de la zone (≈ 5 s par requête, instantané
        WebSocket au-delà de 15 s).
        """
        latest = []
        for zone in zones:
            for metric in self._metrics_of(zone):
                observations = Observation.objects.filter(zone=zone, type=metric).select_related("zone", "sensor")
                observation = observations.filter(observed_at__isnull=False).order_by("-observed_at").first()
                if observation is None:
                    observation = observations.filter(observed_at__isnull=True).order_by("-pk").first()
                if observation is not None:
                    latest.append(observation)
        return sorted(latest, key=lambda item: item.observed_at or item.received_at, reverse=True)

    @staticmethod
    def _metrics_of(zone):
        """Mesures des capteurs actifs de la zone (préchargés par ``zones()``) :
        inutile d'interroger les ~35 couples zone × mesure sans capteur."""
        sensors = getattr(zone, "active_sensors", None)
        if sensors is None:
            return list(MetricCatalog.keys())
        known = set(MetricCatalog.keys())
        return sorted({sensor.sensor_type for sensor in sensors} & known)

    def latest_hvac_energy_estimates(self, zones):
        """Dernière estimation de chaque zone : une requête par zone via l'index
        ``zone, -generated_at``. (Avant : lecture de toutes les estimations de la
        table en Python, des dizaines de milliers de lignes, au-delà du délai de
        15 s de l'instantané WebSocket.)"""
        latest = []
        for zone in zones:
            estimate = (
                HVACEnergyEstimate.objects.filter(zone=zone).select_related("zone").order_by("-generated_at", "-pk").first()
            )
            if estimate is not None:
                latest.append(estimate)
        return latest

    def active_alerts(self, limit):
        return list(
            Alert.objects.filter(active=True).select_related("zone", "rule").order_by("-created_at")[:limit]
        )

    def resolved_alerts(self, *, days, limit):
        since = timezone.now() - timedelta(days=days)
        return list(
            Alert.objects.filter(active=False, created_at__gte=since)
            .select_related("zone", "rule")
            .order_by("-created_at")[:limit]
        )
