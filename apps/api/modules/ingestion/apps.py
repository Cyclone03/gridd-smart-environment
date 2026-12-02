from shared.module_config import ModuleConfig


class IngestionConfig(ModuleConfig):
    """Module Ingestion : lit les topics capteurs, valide et qualifie chaque
    mesure, publie les observations validées."""

    name = "modules.ingestion"
    label = "ingestion"
    verbose_name = "GRIDD — ingestion des mesures"

    def subscriptions(self):
        from shared.contracts.topics import Topics
        from shared.messaging import Subscription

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
