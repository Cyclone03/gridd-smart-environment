from django.core.management.base import BaseCommand

from modules.database.models import AlarmRule, Sensor, ThresholdProfile, Zone
from shared.kernel.metrics import MetricCatalog
from shared.kernel.sensor_identity import sensor_key


class Command(BaseCommand):
    """Données de démonstration (écriture directe : commande du module Database)."""

    help = "Crée des zones, capteurs et règles d'alarme de démonstration"

    ZONES = [
        ("Bureau des professeurs", "professors-office", Zone.ZoneType.OFFICE),
        ("Cubicule de travail individuel 01", "individual-work-cubicle-01", Zone.ZoneType.CUBICLE),
        ("Cubicule de travail individuel 02", "individual-work-cubicle-02", Zone.ZoneType.CUBICLE),
        ("Espace de travail ouvert", "open-workspace", Zone.ZoneType.OPEN_WORKSPACE),
        ("Salle de réunion", "meeting-room", Zone.ZoneType.MEETING_ROOM),
        ("Salle des serveurs et équipements", "server-equipment-room", Zone.ZoneType.SERVER_ROOM),
        # Laboratoire entier : occupation mesurée par la caméra GRIDD
        # (GRIDD_NODE_ZONES=occupancy-camera=gridd), capacité de référence 30.
        ("Laboratoire GRIDD", "gridd", Zone.ZoneType.LAB),
    ]

    SENSORS = [
        ("temperature", "°C"),
        ("humidity", "%"),
        ("co2", "ppm"),
        ("sound_level", "dBA"),
    ]

    SENSORS_BY_ZONE = {
        "server-equipment-room": [
            ("temperature", "°C"),
            ("humidity", "%"),
        ],
        "gridd": [
            ("occupancy", "person"),
        ],
    }

    # Créées seulement si aucune règle n'existe. Valeurs illustratives.
    DEMO_RULES = [
        dict(name="Température hors plage", metric="temperature", operator="outside_range",
             threshold=18, threshold_high=28, severity="warning", hysteresis=0.5),
        dict(name="Humidité hors plage", metric="humidity", operator="outside_range",
             threshold=30, threshold_high=60, severity="warning", hysteresis=2),
        dict(name="Niveau sonore élevé", metric="sound_level", operator="gt",
             threshold=70, severity="warning", min_duration_seconds=60, hysteresis=3),
        dict(name="Capacité dépassée", metric="occupancy", operator="gt",
             threshold=30, severity="critical"),
    ]

    def add_arguments(self, parser):
        parser.add_argument(
            "--renommer",
            action="store_true",
            help="Redonner leur nom de référence (français) aux zones GRIDD existantes.",
        )

    def handle(self, *args, **options):
        renamed = []
        for name, code, zone_type in self.ZONES:
            zone, _ = Zone.objects.get_or_create(code=code, defaults={"name": name, "zone_type": zone_type})
            if options["renommer"] and zone.name != name:
                renamed.append(f"{zone.name} → {name}")
                zone.name = name
                zone.save(update_fields=["name"])
            profile, _ = ThresholdProfile.objects.get_or_create(zone=zone)
            if not profile.enabled:
                profile.enabled = True
                profile.save(update_fields=["enabled"])
            sensors = self.SENSORS_BY_ZONE.get(code, self.SENSORS)
            for sensor_type, unit in sensors:
                self._seed_sensor(zone, name, sensor_type, unit)
            configured_types = {sensor_type for sensor_type, _ in sensors}
            unused = [sensor_type for sensor_type, _ in self.SENSORS if sensor_type not in configured_types]
            if "occupancy" not in configured_types:
                unused.append("occupancy")
            for sensor_type in unused:
                # Capteurs de démonstration sans aucune mesure : désactivés. Un
                # capteur qui reçoit des mesures réelles n'est jamais désactivé.
                Sensor.objects.filter(
                    zone=zone,
                    node_id=sensor_key(code, sensor_type),
                    sensor_type=sensor_type,
                    observations__isnull=True,
                ).update(active=False)

        if not AlarmRule.objects.exists():
            for rule in self.DEMO_RULES:
                AlarmRule.objects.create(description="Règle de démonstration créée par seed_gridd.", **rule)
            self.stdout.write("Règles d'alarme de démonstration créées.")

        for change in renamed:
            self.stdout.write(f"Zone renommée : {change}")
        self.stdout.write(self.style.SUCCESS("Zones et capteurs de démonstration créés."))

    @staticmethod
    def _seed_sensor(zone, zone_name, sensor_type, unit):
        """Capteur de la zone pour cette mesure (même identifiant que les
        capteurs créés à la réception des mesures réelles)."""
        sensor, _ = Sensor.objects.get_or_create(
            node_id=sensor_key(zone.code, sensor_type),
            sensor_type=sensor_type,
            defaults={"label": f"{zone_name} — {MetricCatalog.get(sensor_type).label}", "zone": zone, "unit": unit},
        )
        if not sensor.active:
            sensor.active = True
            sensor.save(update_fields=["active"])
