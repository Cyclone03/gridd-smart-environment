"""Racine de composition du module IA : assemble le cœur avec les adaptateurs
choisis par les réglages ``AI_*`` (voir README.md)."""

from pathlib import Path

from django.conf import settings

from dt_services.climate_prediction.adapters.http.gridd_api_observation_source import GriddApiObservationSource
from dt_services.climate_prediction.adapters.inference.keras_artifact_loaders import load_keras_model, load_scaler
from dt_services.climate_prediction.adapters.messaging.event_bus_prediction_publisher import EventBusPredictionPublisher
from dt_services.climate_prediction.adapters.persistence.database_observation_source import DatabaseObservationSource
from dt_services.climate_prediction.adapters.persistence.database_weather_source import DatabaseWeatherSource
from dt_services.climate_prediction.adapters.persistence.file_heartbeat import FileHeartbeat
from dt_services.climate_prediction.adapters.persistence.sqlite_prediction_ledger import SQLitePredictionLedger
from dt_services.climate_prediction.core.domain.scheduler_settings import SchedulerSettings
from dt_services.climate_prediction.core.inference.artifact_registry import ArtifactRegistry
from dt_services.climate_prediction.core.inference.scaler_approval import parse_approved_scaler_digests
from dt_services.climate_prediction.core.services.data_collection_service import DataCollectionService
from dt_services.climate_prediction.core.services.prediction_cycle import PredictionCycle
from dt_services.climate_prediction.core.services.prediction_scheduler import PredictionScheduler
from dt_data_distribution.messaging import Messaging

OBSERVATION_SOURCES = ("database", "api")


def observation_source():
    """``AI_OBSERVATION_SOURCE`` : ``database`` (lecture directe, par défaut)
    ou ``api`` (API REST GRIDD à ``GRIDD_API_BASE_URL``)."""
    if settings.AI_OBSERVATION_SOURCE == "api":
        return GriddApiObservationSource(settings.GRIDD_API_BASE_URL, timeout_seconds=settings.AI_HTTP_TIMEOUT_SECONDS)
    if settings.AI_OBSERVATION_SOURCE == "database":
        return DatabaseObservationSource()
    raise ValueError(f"AI_OBSERVATION_SOURCE must be one of {OBSERVATION_SOURCES}.")


def weather_source() -> DatabaseWeatherSource:
    """Lit le dernier snapshot météo persisté avant de construire les prédictions."""
    return DatabaseWeatherSource()


def data_collection_service() -> DataCollectionService:
    return DataCollectionService(weather=weather_source(), observations=observation_source())


def prediction_publisher() -> EventBusPredictionPublisher:
    return EventBusPredictionPublisher(Messaging.current().publisher())


def prediction_cycle() -> PredictionCycle:
    return PredictionCycle(
        registry=ArtifactRegistry(Path(settings.AI_ARTIFACT_MANIFEST_PATH)),
        approved_scaler_sha256=parse_approved_scaler_digests(settings.AI_APPROVED_SCALER_SHA256),
        isolated_environment=settings.AI_ISOLATED_ENVIRONMENT,
        model_loader=load_keras_model,
        scaler_loader=load_scaler,
        collection=data_collection_service(),
        publisher=prediction_publisher(),
        ledger_factory=lambda: SQLitePredictionLedger(settings.AI_PREDICTION_LEDGER_PATH),
    )


def scheduler_settings() -> SchedulerSettings:
    return SchedulerSettings(
        heartbeat_interval_seconds=settings.AI_PREDICTION_HEARTBEAT_INTERVAL_SECONDS,
        heartbeat_max_age_seconds=settings.AI_PREDICTION_HEARTBEAT_MAX_AGE_SECONDS,
        heartbeat_path=Path(settings.AI_PREDICTION_HEARTBEAT_PATH),
    )


def heartbeat() -> FileHeartbeat:
    return FileHeartbeat(settings.AI_PREDICTION_HEARTBEAT_PATH)


def prediction_scheduler(run_cycle) -> PredictionScheduler:
    return PredictionScheduler(run_cycle, scheduler_settings(), heartbeat())
