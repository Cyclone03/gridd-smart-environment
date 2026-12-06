from shared.module_config import ModuleConfig


class DataStorageConfig(ModuleConfig):
    """Data Storage : seul composant autorisé à écrire en base.

    Le label ``core`` conserve les noms de tables et l'historique des
    migrations existants.
    """

    name = "dt_data_management.data_storage"
    label = "core"
    verbose_name = "GRIDD — Data Storage"

    def subscriptions(self):
        from dt_data_distribution.contracts.topics import Topics
        from dt_data_distribution.messaging import Subscription

        from .composition import persistence_consumer

        # Les commandes ont leur propre consommateur : une réponse attendue par
        # l'API ne doit jamais patienter derrière un arriéré de mesures.
        topics = Topics.database_subscriptions()
        commands = tuple(topic for topic in topics if topic in Topics.commands())
        events = tuple(topic for topic in topics if topic not in commands)
        return [
            Subscription(name=name, topics=group, handler_factory=persistence_consumer)
            for name, group in (("database", events), ("database-commands", commands))
            if group
        ]
