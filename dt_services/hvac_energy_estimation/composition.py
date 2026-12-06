"""Racine de composition du module Energy."""

from django.conf import settings

from dt_services.hvac_energy_estimation.adapters.messaging.energy_consumer import EnergyConsumer
from dt_services.hvac_energy_estimation.adapters.messaging.energy_estimate_producer import EnergyEstimateProducer
from dt_services.hvac_energy_estimation.adapters.persistence.energy_state_loader import EnergyStateLoader
from dt_data_distribution.messaging import Messaging


def energy_consumer():
    return EnergyConsumer(
        producer=EnergyEstimateProducer(Messaging.current().publisher()),
        parameters_by_zone=settings.HVAC_PARAMETERS_BY_ZONE,
        state_loader=EnergyStateLoader().load,
    )
