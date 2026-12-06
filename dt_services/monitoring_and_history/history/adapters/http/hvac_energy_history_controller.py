from django.conf import settings
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from dt_services.monitoring_and_history.history.composition import history_service


class HVACEnergyHistoryController(APIView):
    """Lecture des estimations énergétiques HVAC réellement persistées."""

    def get(self, request, zone_code):
        raw_limit = request.query_params.get("limit", str(settings.HISTORY_MAX_POINTS))
        try:
            limit = int(raw_limit)
        except ValueError as exc:
            raise ValidationError({"limit": ["La limite doit être un entier."]}) from exc
        if not 1 <= limit <= settings.HISTORY_MAX_POINTS:
            raise ValidationError(
                {"limit": [f"La limite doit être comprise entre 1 et {settings.HISTORY_MAX_POINTS}."]}
            )

        history = history_service().energy_history(zone_code, request.query_params, limit)
        if history is None:
            raise NotFound("Zone introuvable.")
        return Response(history)
