from django.http import JsonResponse
from rest_framework.views import APIView

from dt_services.monitoring_and_history.observations.adapters.http.weather_snapshot_serializer import WeatherSnapshotSerializer
from dt_services.monitoring_and_history.observations.composition import weather_snapshot_service


class WeatherSnapshotController(APIView):
    """``/api/weather/latest/`` : dernier instantané Open-Meteo."""

    def get(self, request):
        snapshot = weather_snapshot_service().latest()
        payload = WeatherSnapshotSerializer(snapshot).data if snapshot else None
        return JsonResponse(payload, safe=False)
