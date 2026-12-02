from shared.module_config import ModuleConfig


class EnergyConfig(ModuleConfig):
    """Consomme les faits persistés et publie des estimations HVAC expérimentales."""

    name = "modules.energy"
    label = "energy"
    verbose_name = "GRIDD — estimation énergétique HVAC"

    def subscriptions(self):
        from shared.contracts.topics import Topics
        from shared.messaging import Subscription

        from .composition import energy_consumer

        return [
            Subscription(
                name="energy",
                topics=(Topics.database_events(),),
                handler_factory=energy_consumer,
                # Les estimations ne valent que pour l'instant présent : un
                # nouveau groupe ne rejoue pas tout l'historique de database.events.
                start_at_live_edge=True,
            )
        ]
