import re
import unicodedata

from shared.kernel.vocabulary import ZoneType

from .reference_zone import ReferenceZone


class ZoneCatalog:
    """Correspondance code de zone → nom de référence (français) et type.

    Utilisée à l'enregistrement des mesures : une zone reçoit son nom de
    référence dès sa première mesure, quel que soit le libellé envoyé par le
    capteur (les nœuds acoustiques envoient « Meeting room », les nœuds
    environnementaux « Salle de réunion »).
    """

    ZONES = (
        ReferenceZone("professors-office", "Bureau des professeurs", ZoneType.OFFICE),
        ReferenceZone("meeting-room", "Salle de réunion", ZoneType.MEETING_ROOM),
        ReferenceZone("open-workspace", "Espace de travail ouvert", ZoneType.OPEN_WORKSPACE),
        ReferenceZone("server-equipment-room", "Salle des serveurs et équipements", ZoneType.SERVER_ROOM),
        ReferenceZone("gridd", "Laboratoire GRIDD", ZoneType.LAB),
    )
    # Cubicules numérotés : individual-work-cubicle-01, -02…
    CUBICLE = re.compile(r"^individual-work-cubicle-(\d+)$")
    CUBICLE_NAME = "Cubicule de travail individuel {number}"

    @classmethod
    def get(cls, code) -> ReferenceZone | None:
        for zone in cls.ZONES:
            if zone.code == code:
                return zone
        match = cls.CUBICLE.match(code or "")
        if match:
            return ReferenceZone(code, cls.CUBICLE_NAME.format(number=match.group(1)), ZoneType.CUBICLE)
        return None

    @classmethod
    def name_for(cls, code, label=None) -> str | None:
        """Nom de référence ; à défaut, le libellé reçu."""
        reference = cls.get(code)
        return reference.name if reference else label

    @classmethod
    def type_for(cls, code) -> str | None:
        reference = cls.get(code)
        return reference.zone_type if reference else None

    @staticmethod
    def is_provisional(name, code) -> bool:
        """Nom qui n'est que le code reformulé (« meeting-room », « Meeting room »,
        « Individual work cubicle 01 ») : il peut être remplacé par un vrai nom.
        Un nom choisi (« Salle de réunion », renommage dans l'administration)
        ne l'est jamais."""
        if not name:
            return True
        ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower().replace("'", "")).strip("-")
        return slug == (code or "").lower()
