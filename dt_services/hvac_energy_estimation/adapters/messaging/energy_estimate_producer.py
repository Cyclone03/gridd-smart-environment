from dt_data_distribution.contracts.topics import Topics
from shared.kernel.events.event_types import EventTypes
from dt_data_distribution.messaging import Event


class EnergyEstimateProducer:
    SOURCE = "energy_estimation_service"

    def __init__(self, publisher):
        self._publisher = publisher

    def generated(self, *, payload, event_id, occurred_at):
        event = Event(
            type=EventTypes.HVAC_ENERGY_ESTIMATE_GENERATED,
            payload=payload,
            source=self.SOURCE,
            event_id=event_id,
            occurred_at=occurred_at,
        )
        self._publisher.publish(Topics.hvac_energy_estimates(), event, key=payload["zone_code"])
