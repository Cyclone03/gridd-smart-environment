"""Racine de composition du module Ingestion."""

from django.conf import settings

from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.sensor_message_parser import SensorMessageParser
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.sensor_reading_consumer import SensorReadingConsumer
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.validated_observation_producer import ValidatedObservationProducer
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.persistence.quality_profile_repository import QualityProfileRepository
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.persistence.sensor_history_repository import SensorHistoryRepository
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.persistence.sensor_history_store import SensorHistoryStore
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.persistence.sensor_repository import SensorRepository
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.quality_assessor import QualityAssessor
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.reading_validator import ReadingValidator
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.zone_resolver import ZoneResolver
from dt_data_management.data_acquisition.gridd_data_acquisition.core.services.ingestion_service import IngestionService
from shared.caching.local_cache import LocalCache
from dt_data_distribution.contracts.topics import Topics
from dt_data_distribution.messaging import Messaging


def ingestion_service() -> IngestionService:
    return IngestionService(
        zone_resolver=ZoneResolver(settings.GRIDD_NODE_ZONES),
        sensors=SensorRepository(),
        validator=ReadingValidator(),
        history=SensorHistoryStore(SensorHistoryRepository(), LocalCache.for_event_bus()),
        profiles=QualityProfileRepository(),
        assessor=QualityAssessor(),
        producer=ValidatedObservationProducer(Messaging.current().publisher()),
    )


def sensor_reading_consumer() -> SensorReadingConsumer:
    return SensorReadingConsumer(SensorMessageParser(Topics.sensors()), ingestion_service())
