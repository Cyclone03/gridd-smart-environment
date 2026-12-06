from django.apps import AppConfig


class ModuleConfig(AppConfig):
    """Configuration commune des applications qui exposent des abonnements.

    ``SubscriptionRegistry`` collecte les abonnements déclarés dans les
    applications Django installées, sans coupler leurs implémentations.
    """

    default_auto_field = "django.db.models.BigAutoField"

    def subscriptions(self):
        """Abonnements de l'application, sous forme de ``Subscription``."""
        return []
