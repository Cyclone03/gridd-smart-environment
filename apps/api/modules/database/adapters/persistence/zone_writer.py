from modules.database.models import ThresholdProfile, Zone
from shared.kernel.vocabulary import ZoneType


class ZoneWriter:
    """Création et mise à jour des zones (et de leur profil de qualité).

    Adaptateur du port ``ZoneStore``.
    """

    def upsert(self, code, name=None, zone_type=None) -> tuple[Zone, bool]:
        """Retourne ``(zone, changed)`` : ``changed`` est vrai si la zone vient
        d'être créée ou si son nom / son type ont été complétés.

        Le nom annoncé par un capteur ne sert qu'à nommer une zone qui n'en a
        pas encore (création, ou nom provisoire égal au code). Un nom existant
        (``seed_gridd``, administration) n'est jamais remplacé : les nœuds
        acoustiques envoient des libellés anglais (« Meeting room ») et les
        nœuds environnementaux des libellés français, et chaque message
        renommait la zone.
        """
        zone, created = Zone.objects.get_or_create(
            code=code,
            defaults={"name": name or code, "zone_type": zone_type or ZoneType.OTHER},
        )
        changed_fields = []
        if name and zone.name == zone.code and name != zone.code:
            zone.name = name
            changed_fields.append("name")
        if zone_type and zone.zone_type == ZoneType.OTHER and zone_type != ZoneType.OTHER:
            zone.zone_type = zone_type
            changed_fields.append("zone_type")
        if changed_fields:
            zone.save(update_fields=changed_fields)

        # Toute zone possède un profil de qualité, désactivé par défaut.
        ThresholdProfile.objects.get_or_create(zone=zone, defaults={"enabled": False})
        return zone, created or bool(changed_fields)

    def find(self, code) -> Zone | None:
        return Zone.objects.filter(code=code).first()

    def find_active(self, code) -> Zone | None:
        return Zone.objects.filter(code=code, active=True).first()
