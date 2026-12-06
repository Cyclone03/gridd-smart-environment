from dt_data_management.data_storage.models import WeatherSnapshot


class WeatherSnapshotRepository:
    """Lecture du dernier instantané météo persisté.

    Adaptateur du port ``WeatherSnapshotReader``.
    """

    def latest(self):
        return WeatherSnapshot.objects.order_by("-generated_at", "-pk").first()
