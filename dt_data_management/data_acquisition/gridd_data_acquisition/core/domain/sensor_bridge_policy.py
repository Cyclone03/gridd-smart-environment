from shared.kernel.events import MessageRejected

from .zone_resolver import ZoneResolver


class SensorBridgePolicy:
    ENVIRONMENTAL_METRICS = frozenset({"temperature", "humidity", "co2"})
    ALLOWED_METRICS = ENVIRONMENTAL_METRICS | {"sound_level"}

    def __init__(self, *, node_zones, allowed_zones):
        self._node_zones = dict(node_zones)
        self._allowed_zones = frozenset(allowed_zones)
        self._message_zone_resolver = ZoneResolver()

    def validate(self, reading):
        if reading.metric not in self.ALLOWED_METRICS:
            raise MessageRejected(f"mesure hors périmètre du pont: {reading.metric}")

        if reading.metric == "sound_level":
            zone = self._message_zone_resolver.resolve(reading.source_metadata, reading.node_id)
            if zone is None:
                raise MessageRejected(f"zone acoustique absente pour le nœud {reading.node_id}")
            self._validate_zone(zone.code)
            return

        expected_zone = self._node_zones.get(reading.node_id)
        if expected_zone is None:
            raise MessageRejected(f"nœud environnemental non confirmé: {reading.node_id}")
        declared_zone = self._message_zone_resolver.resolve(reading.source_metadata, reading.node_id)
        if declared_zone is not None and declared_zone.code != expected_zone:
            raise MessageRejected(
                f"zone déclarée incohérente pour {reading.node_id}: "
                f"{declared_zone.code} != {expected_zone}"
            )
        self._validate_zone(expected_zone)

    def _validate_zone(self, zone_code):
        if zone_code not in self._allowed_zones:
            raise MessageRejected(f"zone hors périmètre du pont: {zone_code}")
