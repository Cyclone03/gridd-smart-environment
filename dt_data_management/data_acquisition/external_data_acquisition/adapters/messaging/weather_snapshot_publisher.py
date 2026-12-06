import logging

from dt_data_management.data_acquisition.external_data_acquisition.core.domain.weather_snapshot_event import WeatherSnapshotEvent
from dt_data_distribution.contracts.topics import Topics
from dt_data_distribution.messaging import MessagingUnavailable

logger = logging.getLogger(__name__)


class EventBusWeatherSnapshotPublisher:
    """Publie les snapshots Open-Meteo sur le topic historique des prédictions."""

    def __init__(self, publisher):
        self._publisher = publisher

    def publish(self, event: WeatherSnapshotEvent) -> None:
        topic = Topics.ai_prediction_events()
        try:
            self._publisher.publish(topic, event.to_event(), key="weather")
        except MessagingUnavailable:
            logger.exception("Weather snapshot publication failed (topic=%s, event_id=%s).", topic, event.event_id)
            raise
        logger.info(
            "Open-Meteo snapshot published: event_id=%s current_at=%s forecast_h1_at=%s topic=%s",
            event.event_id,
            event.current_at,
            event.forecast_h1_at,
            topic,
        )
