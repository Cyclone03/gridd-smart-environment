"""Racine de composition du module Simulator."""

from django.utils import timezone

from tools.simulator.adapters.messaging.sensor_topic_publisher import SensorTopicPublisher
from tools.simulator.adapters.persistence.simulated_sensor_repository import SimulatedSensorRepository
from tools.simulator.core.services.simulator_service import SimulatorService
from dt_data_distribution.messaging import Messaging


def simulator_service() -> SimulatorService:
    return SimulatorService(
        sensors=SimulatedSensorRepository(),
        publisher=SensorTopicPublisher(Messaging.current().publisher("sensors")),
        clock=timezone.now,
    )
