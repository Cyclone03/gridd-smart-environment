from dt_data_management.data_storage.models import Sensor
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.known_sensor import KnownSensor


class SensorRepository:
    """Lecture des capteurs connus (lecture seule).

    Adaptateur du port ``KnownSensorReader``.
    """

    def find(self, sensor, metric) -> KnownSensor | None:
        row = (
            Sensor.objects.filter(node_id=sensor, sensor_type=metric)
            .values("zone__code", "unit", "active")
            .first()
        )
        if row is None:
            return None
        return KnownSensor(zone_code=row["zone__code"], unit=row["unit"], active=row["active"])
