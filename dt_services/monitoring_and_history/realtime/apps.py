from shared.module_config import ModuleConfig


class RealtimeConfig(ModuleConfig):
    """Module Realtime : WebSocket des tableaux de bord (mesures et alertes),
    alimenté par les faits persistés (``database.events``)."""

    name = "dt_services.monitoring_and_history.realtime"
    label = "realtime"
    verbose_name = "GRIDD — temps réel"

    def subscriptions(self):
        from dt_data_distribution.contracts.topics import Topics
        from dt_data_distribution.messaging import Subscription

        from .composition import realtime_consumer

        return [
            Subscription(
                name="realtime",
                topics=(Topics.database_events(),),
                handler_factory=realtime_consumer,
                # Un navigateur reçoit l'état complet à sa connexion : rejouer
                # l'arriéré après un redémarrage ne ferait que retarder le direct.
                start_at_live_edge=True,
            )
        ]
