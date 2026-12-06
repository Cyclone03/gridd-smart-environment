"""Racine de composition du module Database."""

from dt_data_management.data_storage.adapters.messaging.command_reply_producer import CommandReplyProducer
from dt_data_management.data_storage.adapters.messaging.database_events_producer import DatabaseEventsProducer
from dt_data_management.data_storage.adapters.messaging.persistence_consumer import PersistenceConsumer
from dt_data_management.data_storage.adapters.persistence.alarm_rule_state_writer import AlarmRuleStateWriter
from dt_data_management.data_storage.adapters.persistence.alarm_rule_writer import AlarmRuleWriter
from dt_data_management.data_storage.adapters.persistence.alert_writer import AlertWriter
from dt_data_management.data_storage.adapters.persistence.climate_prediction_writer import ClimatePredictionWriter
from dt_data_management.data_storage.adapters.persistence.django_unit_of_work import DjangoUnitOfWork
from dt_data_management.data_storage.adapters.persistence.hvac_energy_estimate_writer import HVACEnergyEstimateWriter
from dt_data_management.data_storage.adapters.persistence.observation_payload_mapper import ObservationPayloadMapper
from dt_data_management.data_storage.adapters.persistence.observation_writer import ObservationWriter
from dt_data_management.data_storage.adapters.persistence.sensor_writer import SensorWriter
from dt_data_management.data_storage.adapters.persistence.weather_snapshot_writer import WeatherSnapshotWriter
from dt_data_management.data_storage.adapters.persistence.zone_writer import ZoneWriter
from dt_data_management.data_storage.core.services.alarm_rule_persistence_service import AlarmRulePersistenceService
from dt_data_management.data_storage.core.services.alert_persistence_service import AlertPersistenceService
from dt_data_management.data_storage.core.services.climate_prediction_persistence_service import ClimatePredictionPersistenceService
from dt_data_management.data_storage.core.services.hvac_energy_estimate_persistence_service import HVACEnergyEstimatePersistenceService
from dt_data_management.data_storage.core.services.observation_persistence_service import ObservationPersistenceService
from dt_data_management.data_storage.core.services.weather_snapshot_persistence_service import WeatherSnapshotPersistenceService
from shared.caching.local_cache import LocalCache
from dt_data_distribution.messaging import Messaging


def persistence_consumer(publisher=None) -> PersistenceConsumer:
    publisher = publisher or Messaging.current().publisher()
    producer = DatabaseEventsProducer(publisher)
    unit_of_work = DjangoUnitOfWork()
    zone_writer = ZoneWriter()
    return PersistenceConsumer(
        observations=ObservationPersistenceService(
            unit_of_work=unit_of_work,
            zone_writer=zone_writer,
            sensor_writer=SensorWriter(),
            observation_writer=ObservationWriter(),
            mapper=ObservationPayloadMapper(),
            producer=producer,
            cache_references=LocalCache.for_event_bus().enabled,
        ),
        alerts=AlertPersistenceService(
            unit_of_work=unit_of_work,
            zone_writer=zone_writer,
            alert_writer=AlertWriter(),
            state_writer=AlarmRuleStateWriter(),
            producer=producer,
        ),
        predictions=ClimatePredictionPersistenceService(
            unit_of_work=unit_of_work,
            zone_writer=zone_writer,
            prediction_writer=ClimatePredictionWriter(),
            producer=producer,
        ),
        weather_snapshots=WeatherSnapshotPersistenceService(
            unit_of_work=unit_of_work,
            snapshot_writer=WeatherSnapshotWriter(),
            producer=producer,
        ),
        hvac_energy_estimates=HVACEnergyEstimatePersistenceService(
            unit_of_work=unit_of_work, zone_writer=zone_writer, writer=HVACEnergyEstimateWriter(), producer=producer,
        ),
        rules=AlarmRulePersistenceService(unit_of_work=unit_of_work, rule_writer=AlarmRuleWriter(), producer=producer),
        replies=CommandReplyProducer(publisher),
    )
