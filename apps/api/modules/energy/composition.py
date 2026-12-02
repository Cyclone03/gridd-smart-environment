"""Racine de composition du module Energy."""

from django.conf import settings

from modules.energy.adapters.messaging.energy_consumer import EnergyConsumer
from modules.energy.adapters.messaging.energy_estimate_producer import EnergyEstimateProducer
from shared.messaging import Messaging


def energy_consumer():
    return EnergyConsumer(
        producer=EnergyEstimateProducer(Messaging.current().publisher()),
        parameters_by_zone=settings.HVAC_PARAMETERS_BY_ZONE,
    )
