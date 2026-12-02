from dataclasses import dataclass


@dataclass(frozen=True)
class ReferenceZone:
    """Zone connue : code envoyé par les capteurs, nom affiché, type."""

    code: str
    name: str
    zone_type: str
