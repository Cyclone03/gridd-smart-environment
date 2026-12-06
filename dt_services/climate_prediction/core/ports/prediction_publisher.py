from typing import Protocol

from dt_services.climate_prediction.core.domain.climate_prediction_event import ClimatePredictionEvent
from dt_services.climate_prediction.core.domain.publication_receipt import PublicationReceipt


class PredictionPublisher(Protocol):
    """Publication confirmée des événements du module IA.

    Ne rend la main qu'après l'accusé de réception ; lève
    ``PredictionPublicationError`` sinon (la prédiction sera rejouée avec le
    même ``event_id`` au cycle suivant).
    """

    def publish_prediction(self, event: ClimatePredictionEvent) -> PublicationReceipt: ...
