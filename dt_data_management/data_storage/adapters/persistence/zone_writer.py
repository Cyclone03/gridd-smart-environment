from dt_data_management.data_storage.models import ThresholdProfile, Zone
from shared.kernel.vocabulary import ZoneType
from shared.kernel.zones import ZoneCatalog


class ZoneWriter:
    """Création et mise à jour des zones (et de leur profil de qualité).

    Adaptateur du port ``ZoneStore``.
    """

    def upsert(self, code, name=None, zone_type=None) -> tuple[Zone, bool]:
        """Retourne ``(zone, changed)`` : ``changed`` est vrai si la zone vient
        d'être créée ou si son nom / son type ont été complétés.

        Le nom reçu (nom de référence ``ZoneCatalog`` pour les zones GRIDD) ne
        remplace qu'un nom provisoire : le code ou sa reformulation
        (« Meeting room »). Un nom choisi (« Salle de réunion », renommage dans
        l'administration) n'est jamais remplacé : avant, chaque message
        renommait la zone selon la langue du capteur.
        """
        zone, created = Zone.objects.get_or_create(
            code=code,
            defaults={"name": name or code, "zone_type": zone_type or ZoneType.OTHER},
        )
        changed_fields = []
        if (
            name
            and name != zone.name
            and ZoneCatalog.is_provisional(zone.name, zone.code)
            and not ZoneCatalog.is_provisional(name, zone.code)
        ):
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
