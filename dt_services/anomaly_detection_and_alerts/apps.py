from shared.module_config import ModuleConfig


class AnomalyDetectionAndAlertsConfig(ModuleConfig):
    """Règles d'alarme (API), évaluation des mesures et
    alertes de qualité, consultation des alertes."""

    name = "dt_services.anomaly_detection_and_alerts"
    label = "anomaly_detection_and_alerts"
    verbose_name = "GRIDD — alarmes"

    def subscriptions(self):
        from dt_data_distribution.contracts.topics import Topics
        from dt_data_distribution.messaging import Subscription

        from .composition import alarms_consumer

        return [Subscription(name="alarms", topics=(Topics.database_events(),), handler_factory=alarms_consumer)]
