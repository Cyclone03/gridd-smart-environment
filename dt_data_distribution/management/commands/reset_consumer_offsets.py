from datetime import datetime

from confluent_kafka import ConsumerGroupTopicPartitions, TopicPartition
from confluent_kafka.admin import OffsetSpec
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from dt_data_distribution.messaging.consumer_group_inspector import ConsumerGroupInspector
from dt_data_distribution.messaging.kafka_client_factory import KafkaClientFactory
from dt_data_distribution.messaging.kafka_connection_config import KafkaConnectionConfig
from dt_data_distribution.messaging.subscription_registry import SubscriptionRegistry


class Command(BaseCommand):
    """Déplace la position (offsets validés) d'un consumer group de module.

    Usage typique, après une remise à zéro de la base : sauter un arriéré
    devenu inutile (anciennes estimations, anciennes alertes) pour que les
    messages récents soient traités tout de suite. Sans ``--execute``, affiche
    seulement ce qui serait fait. Le groupe doit être arrêté (aucun membre).

    Exemples :
      reset_consumer_offsets --module database --topic gridd.backend.energy.events --to latest
      reset_consumer_offsets --module database --to 2026-12-02T15:00:00-05:00 --execute
    """

    help = "Déplace les offsets d'un consumer group GRIDD (début, fin ou date). Simulation sans --execute."

    TIMEOUT_SECONDS = 15

    def add_arguments(self, parser):
        parser.add_argument("--module", action="append", dest="modules", required=True, help="Module (répétable).")
        parser.add_argument("--topic", action="append", dest="topics", help="Topic (répétable) ; défaut : tous.")
        parser.add_argument("--to", required=True, help="latest, earliest ou date ISO 8601 avec fuseau.")
        parser.add_argument("--execute", action="store_true", help="Appliquer (sinon simulation).")

    def handle(self, *args, **options):
        if settings.EVENT_BUS != "kafka":
            raise CommandError("EVENT_BUS=kafka requis.")
        spec, label = self._target(options["to"])
        try:
            subscriptions = SubscriptionRegistry().select(options["modules"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        for subscription in subscriptions:
            topics = list(subscription.topics)
            if options["topics"]:
                unknown = sorted(set(options["topics"]) - set(topics))
                if unknown and len(subscriptions) == 1:
                    raise CommandError(f"{subscription.name} ne lit pas : {', '.join(unknown)} (lus : {', '.join(topics)})")
                topics = [topic for topic in topics if topic in options["topics"]]
            if topics:
                self._reset(subscription, topics, spec, label, options["execute"])

        if not options["execute"]:
            self.stdout.write(self.style.WARNING("\nSimulation : rien n'a été modifié. Ajouter --execute pour appliquer."))

    def _reset(self, subscription, topics, spec, label, execute):
        group = f"{settings.KAFKA_CONSUMER_GROUP_PREFIX}.{subscription.name}"
        admin = KafkaClientFactory(KafkaConnectionConfig.from_settings(subscription.connection)).admin()
        status = ConsumerGroupInspector(admin).inspect(group, topics)
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n{group} → {label}"))
        if status.members:
            raise CommandError(
                f"{group} a {len(status.members)} membre(s) actif(s) : arrêter tous les run_consumers "
                "(et le service kafka-consumer) qui utilisent ce groupe, puis relancer la commande."
            )

        partitions = [TopicPartition(item.topic, item.partition) for item in status.partitions]
        futures = admin.list_offsets({tp: spec for tp in partitions}, request_timeout=self.TIMEOUT_SECONDS)
        targets = {}
        for tp, future in futures.items():
            offset = future.result().offset
            if offset is None or offset < 0:  # aucune donnée après la date : fin du topic
                offset = next(item.end for item in status.partitions if (item.topic, item.partition) == (tp.topic, tp.partition))
            targets[(tp.topic, tp.partition)] = offset

        for item in status.partitions:
            target = targets[(item.topic, item.partition)]
            current = item.committed if item.committed is not None else "-"
            delta = target - (item.committed or 0)
            effect = f"{-delta} message(s) sauté(s)" if delta > 0 else f"{abs(delta)} message(s) relu(s)" if delta else "inchangé"
            self.stdout.write(f"  {item.topic} p{item.partition}  validé={current}  → {target}  ({effect})")

        if execute:
            request = ConsumerGroupTopicPartitions(
                group, [TopicPartition(topic, partition, offset) for (topic, partition), offset in sorted(targets.items())]
            )
            admin.alter_consumer_group_offsets([request], request_timeout=self.TIMEOUT_SECONDS)[group].result()
            self.stdout.write(self.style.SUCCESS(f"  Offsets de {group} mis à jour."))

    @staticmethod
    def _target(value):
        if value == "latest":
            return OffsetSpec.latest(), "fin des topics (arriéré ignoré)"
        if value == "earliest":
            return OffsetSpec.earliest(), "début des topics (tout relire)"
        try:
            moment = datetime.fromisoformat(value)
        except ValueError as exc:
            raise CommandError("--to : latest, earliest ou date ISO 8601 (ex. 2026-12-02T15:00:00-05:00)") from exc
        if moment.tzinfo is None:
            raise CommandError("--to : préciser le fuseau (ex. -05:00 ou Z).")
        return OffsetSpec.for_timestamp(int(moment.timestamp() * 1000)), f"messages depuis {moment.isoformat()}"
