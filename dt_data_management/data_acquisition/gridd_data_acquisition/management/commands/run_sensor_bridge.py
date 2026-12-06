import logging
from pathlib import Path

from confluent_kafka import OFFSET_END
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from dt_data_distribution.contracts.topics import Topics
from dt_data_distribution.messaging import InboundMessage, MessageRejected, Messaging
from dt_data_distribution.messaging.kafka_client_factory import KafkaClientFactory
from dt_data_distribution.messaging.kafka_connection_config import KafkaConnectionConfig
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.sensor_message_parser import (
    SensorMessageParser,
)
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.messaging.sensor_reading_consumer import (
    SensorReadingConsumer,
)
from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.persistence.sensor_bridge_offset_store import (
    SensorBridgeOffsetStore,
)
from dt_data_management.data_acquisition.gridd_data_acquisition.composition import ingestion_service
from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.sensor_bridge_policy import (
    SensorBridgePolicy,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Transmet en continu les nouvelles mesures GRIDD vers le Kafka interne."

    def handle(self, *args, **options):
        if not Messaging.current().is_kafka:
            raise CommandError("Le pont capteurs exige EVENT_BUS=kafka.")

        allowed_zones = set(settings.GRIDD_SENSOR_BRIDGE_ALLOWED_ZONES)
        if not allowed_zones:
            raise CommandError("GRIDD_SENSOR_BRIDGE_ALLOWED_ZONES doit définir les zones autorisées.")

        policy = SensorBridgePolicy(
            node_zones=settings.GRIDD_NODE_ZONES,
            allowed_zones=allowed_zones,
        )
        topics = {
            topic: metric
            for topic, metric in Topics.sensors().items()
            if metric in policy.ALLOWED_METRICS
        }
        missing_metrics = policy.ALLOWED_METRICS - set(topics.values())
        if missing_metrics:
            raise CommandError(
                f"Topics capteurs manquants pour : {', '.join(sorted(missing_metrics))}."
            )

        consumer_factory = KafkaClientFactory(KafkaConnectionConfig.from_settings("sensors"))
        group_id = f"{settings.KAFKA_CONSUMER_GROUP_PREFIX}.sensor-bridge"
        consumer = consumer_factory.consumer(
            group_id,
            **{
                "auto.offset.reset": "latest",
                "enable.auto.commit": False,
                "enable.auto.offset.store": False,
            },
        )
        offset_store = SensorBridgeOffsetStore(settings.SENSOR_BRIDGE_STATE_PATH)
        heartbeat = Path(settings.SENSOR_BRIDGE_HEARTBEAT_PATH)
        heartbeat.parent.mkdir(parents=True, exist_ok=True)
        handler = SensorReadingConsumer(
            SensorMessageParser(topics),
            ingestion_service(),
            reading_policy=policy,
        )

        def assign_from_local_checkpoints(client, partitions):
            for partition in partitions:
                last_offset = offset_store.last_offset(partition.topic, partition.partition)
                partition.offset = OFFSET_END if last_offset is None else last_offset + 1
            client.assign(partitions)

        consumer.subscribe(list(topics), on_assign=assign_from_local_checkpoints)
        self.stdout.write(
            f"Pont actif : {len(topics)} topics, groupe dédié {group_id}; "
            "aucun offset Kafka ne sera validé."
        )

        try:
            while True:
                message = consumer.poll(1.0)
                heartbeat.touch()
                if message is None:
                    continue
                if message.error():
                    raise CommandError(f"Erreur de lecture Kafka capteurs : {message.error()}")

                topic = message.topic()
                value = message.value()
                if topic is None:
                    raise CommandError("Message Kafka capteurs sans topic.")
                partition_id = message.partition()
                offset = message.offset()
                if value is None:
                    logger.warning(
                        "Message Kafka capteurs sans valeur ignoré : topic=%s partition=%s offset=%s",
                        topic,
                        partition_id,
                        offset,
                    )
                    offset_store.advance(topic, partition_id, offset)
                    continue
                timestamp_type, timestamp_ms = message.timestamp()
                inbound = InboundMessage(
                    topic=topic,
                    value=value,
                    key=message.key(),
                    partition=partition_id,
                    offset=offset,
                    timestamp_ms=timestamp_ms if timestamp_type >= 0 and timestamp_ms >= 0 else None,
                )
                close_old_connections()
                try:
                    handler.handle(inbound)
                except MessageRejected as exc:
                    logger.warning("Mesure capteur rejetée : %s", exc)
                else:
                    logger.debug(
                        "Mesure capteur transmise : topic=%s partition=%s offset=%s",
                        topic,
                        partition_id,
                        offset,
                    )
                finally:
                    close_old_connections()

                offset_store.advance(topic, partition_id, offset)
        finally:
            consumer.close()
            offset_store.close()
