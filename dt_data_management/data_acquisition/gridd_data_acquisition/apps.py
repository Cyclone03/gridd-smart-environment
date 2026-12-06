from shared.module_config import ModuleConfig


class GriddDataAcquisitionConfig(ModuleConfig):
    """Lit les topics capteurs, valide et qualifie chaque
    mesure, publie les observations validées."""

    name = "dt_data_management.data_acquisition.gridd_data_acquisition"
    label = "gridd_data_acquisition"
    verbose_name = "GRIDD — acquisition des données GRIDD"

    def subscriptions(self):
        from dt_data_distribution.contracts.topics import Topics
        from dt_data_distribution.messaging import Subscription

        from .composition import sensor_reading_consumer

        return [
            Subscription(
                name="ingestion",
                topics=tuple(Topics.sensors()),
                handler_factory=sensor_reading_consumer,
                connection="sensors",
                start_at_live_edge=True,
                # La caméra ne publie qu'aux changements du nombre de personnes :
                # sans relire son dernier message, l'occupation restait vide
                # après chaque redémarrage jusqu'au prochain changement.
                state_topics=tuple(
                    topic for topic, metric in Topics.sensors().items() if metric in ("occupancy", "door")
                ),
            )
        ]
