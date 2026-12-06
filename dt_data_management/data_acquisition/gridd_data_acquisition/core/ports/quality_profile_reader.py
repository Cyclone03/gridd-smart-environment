from typing import Protocol

from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.quality_profile import QualityProfile


class QualityProfileReader(Protocol):
    """Paramètres de contrôle de qualité d'une zone, ou ``None``."""

    def for_zone(self, zone_code) -> QualityProfile | None: ...
