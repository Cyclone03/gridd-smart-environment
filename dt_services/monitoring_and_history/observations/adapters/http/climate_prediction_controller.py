from rest_framework.response import Response
from rest_framework.views import APIView

from dt_services.monitoring_and_history.observations.adapters.http.climate_prediction_serializer import ClimatePredictionSerializer
from dt_services.monitoring_and_history.observations.composition import observation_service


class ClimatePredictionController(APIView):
    """``/api/climate-predictions/latest/`` : dernière prédiction par zone active."""

    def get(self, request):
        predictions = observation_service().latest_climate_predictions()
        return Response(ClimatePredictionSerializer(predictions, many=True).data)
