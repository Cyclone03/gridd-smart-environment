import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from dt_data_management.data_acquisition.gridd_data_acquisition.core.services.message_shape_summary import MessageShapeSummary
from dt_data_distribution.contracts.topics import Topics
from dt_data_distribution.messaging.kafka_client_factory import KafkaClientFactory
from dt_data_distribution.messaging.kafka_connection_config import KafkaConnectionConfig

TAIL_TIMEOUT_SECONDS = 30


class Command(BaseCommand):
    """Outil de diagnostic : lit les topics capteurs sans rien publier, enregistrer
    ni valider (aucun offset de groupe n'est modifié).

    Exemples :
      inspect_kafka --list                      topics du cluster, volume, dernier message
      inspect_kafka                             5 derniers messages par partition + structure
      inspect_kafka --pattern '^gridd\\.obs\\.'  tous les topics correspondants
      inspect_kafka --last 0 --seconds 60       écoute en direct pendant 60 s
      inspect_kafka --output kafka.json         rapport complet dans un fichier
    """

    help = "Inspecte les messages des topics capteurs GRIDD (structure, exemples) sans les traiter."

    def add_arguments(self, parser):
        parser.add_argument("--list", action="store_true", help="Lister les topics du cluster et quitter")
        parser.add_argument("--topics", default="", help="Topics à lire, séparés par des virgules")
        parser.add_argument("--pattern", default="", help="Expression régulière sur les noms de topics du cluster")
        parser.add_argument("--last", type=int, default=5, help="Derniers messages lus par partition (défaut 5)")
        parser.add_argument("--seconds", type=int, default=0, help="Puis écoute en direct pendant N secondes")
        parser.add_argument("--show", type=int, default=3, help="Messages affichés en entier par topic (défaut 3)")
        parser.add_argument("--output", default="", help="Écrire aussi le rapport JSON dans ce fichier")

    def handle(self, *args, **options):
        factory = KafkaClientFactory(KafkaConnectionConfig.from_settings("sensors"))
        consumer = factory.consumer(
            f"{settings.KAFKA_CONSUMER_GROUP_PREFIX}.inspect",
            **{"enable.auto.commit": False, "enable.partition.eof": False},
        )
        try:
            try:
                cluster = consumer.list_topics(timeout=15).topics
            except Exception as exc:  # KafkaException : réseau, TLS, SASL…
                raise CommandError(
                    f"Connexion au Kafka capteurs impossible ({exc}). Vérifier KAFKA_SENSORS_* "
                    "(ou KAFKA_*), le chemin du certificat CA et l'accès réseau au port du broker."
                ) from exc
            available = sorted(name for name in cluster if not name.startswith("__"))
            if options["list"]:
                self._list(consumer, cluster, available, options["pattern"])
                return
            topics = self._selected_topics(options, available)
            report = self._inspect(consumer, cluster, topics, options)
        finally:
            consumer.close()
        if options["output"]:
            with open(options["output"], "w", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2, default=str)
            self.stdout.write(f"\nRapport écrit dans {options['output']}")

    # -- sélection --------------------------------------------------------

    def _selected_topics(self, options, available):
        if options["topics"]:
            topics = [topic.strip() for topic in options["topics"].split(",") if topic.strip()]
        elif options["pattern"]:
            topics = [topic for topic in available if re.search(options["pattern"], topic)]
        else:
            topics = list(Topics.sensors())
        missing = [topic for topic in topics if topic not in available]
        for topic in missing:
            self.stderr.write(f"Topic absent du cluster : {topic}")
        topics = [topic for topic in topics if topic in available]
        if not topics:
            raise CommandError("Aucun topic à lire. Essayez --list pour voir les topics du cluster.")
        return topics

    # -- --list -----------------------------------------------------------

    def _list(self, consumer, cluster, available, pattern):
        names = [name for name in available if not pattern or re.search(pattern, name)]
        last_seen = self._last_timestamps(consumer, cluster, names)
        self.stdout.write(f"{'topic':<55} {'part.':>5} {'messages':>12}  dernier message")
        for name in names:
            partitions = cluster[name].partitions
            total = sum(high - low for low, high in (self._watermarks(consumer, name, p) for p in partitions))
            stamp = last_seen.get(name)
            self.stdout.write(f"{name:<55} {len(partitions):>5} {total:>12}  {stamp.isoformat() if stamp else '—'}")

    def _last_timestamps(self, consumer, cluster, names):
        latest = {}
        for message in self._tail(consumer, cluster, names, last=1):
            stamp = self._timestamp(message)
            if stamp and (message.topic() not in latest or stamp > latest[message.topic()]):
                latest[message.topic()] = stamp
        return latest

    # -- lecture ----------------------------------------------------------

    def _inspect(self, consumer, cluster, topics, options):
        shapes = defaultdict(MessageShapeSummary)
        nodes = defaultdict(Counter)
        samples = defaultdict(list)
        undecodable = Counter()
        self.stdout.write("Topics lus :\n" + "\n".join(f"  - {topic}" for topic in topics))

        def record(message):
            topic = message.topic()
            entry = self._describe(message)
            if entry["value"] is None:
                undecodable[topic] += 1
            else:
                shapes[topic].add(entry["value"])
                if isinstance(entry["value"], dict):
                    nodes[topic][str(self._node(entry["value"]))] += 1
            if len(samples[topic]) < options["show"]:
                samples[topic].append(entry)
                self.stdout.write(f"\n--- {topic} [p{entry['partition']} @{entry['offset']}] {entry['timestamp']}")
                if entry["key"] is not None:
                    self.stdout.write(f"clé : {entry['key']}")
                if entry["headers"]:
                    self.stdout.write(f"en-têtes : {json.dumps(entry['headers'], ensure_ascii=False)}")
                if entry["value"] is None:
                    self.stdout.write(f"valeur non JSON : {entry['raw']}")
                else:
                    self.stdout.write(json.dumps(entry["value"], ensure_ascii=False, indent=2))

        if options["last"] > 0:
            for message in self._tail(consumer, cluster, topics, last=options["last"]):
                record(message)
        if options["seconds"] > 0:
            self.stdout.write(f"\nÉcoute en direct pendant {options['seconds']} s…")
            self._follow(consumer, cluster, topics, options["seconds"], record)

        self.stdout.write("\n===== STRUCTURE =====")
        report = {"generated_at": datetime.now(timezone.utc).isoformat(), "topics": {}}
        for topic in topics:
            shape = shapes[topic]
            self.stdout.write(f"\n{topic} — {shape.messages} messages JSON" + (
                f", {undecodable[topic]} non JSON" if undecodable[topic] else ""))
            if nodes[topic]:
                self.stdout.write("  nœuds : " + ", ".join(f"{node} ({count})" for node, count in sorted(nodes[topic].items())))
            for line in shape.lines():
                self.stdout.write("  " + line)
            report["topics"][topic] = {
                "messages": shape.messages,
                "non_json": undecodable[topic],
                "nodes": dict(nodes[topic]),
                "fields": shape.fields(),
                "samples": samples[topic],
            }
        return report

    def _tail(self, consumer, cluster, topics, last):
        """Les ``last`` derniers messages de chaque partition (sans groupe ni commit)."""
        from confluent_kafka import TopicPartition

        assignment, remaining = [], {}
        for topic in topics:
            for partition in cluster[topic].partitions:
                low, high = self._watermarks(consumer, topic, partition)
                if high > low:
                    start = max(low, high - last)
                    assignment.append(TopicPartition(topic, partition, start))
                    remaining[(topic, partition)] = high - 1
        if not assignment:
            return
        consumer.assign(assignment)
        deadline = time.time() + TAIL_TIMEOUT_SECONDS
        try:
            while remaining and time.time() < deadline:
                message = consumer.poll(1.0)
                if message is None:
                    continue
                if message.error():
                    self.stderr.write(f"Erreur Kafka : {message.error()}")
                    continue
                key = (message.topic(), message.partition())
                if key in remaining and message.offset() >= remaining[key]:
                    del remaining[key]
                yield message
        finally:
            consumer.unassign()
        for topic, partition in remaining:
            self.stderr.write(f"Délai dépassé : lecture incomplète de {topic} [p{partition}]")

    def _follow(self, consumer, cluster, topics, seconds, record):
        from confluent_kafka import OFFSET_END, TopicPartition

        consumer.assign([TopicPartition(t, p, OFFSET_END) for t in topics for p in cluster[t].partitions])
        deadline = time.time() + seconds
        try:
            while time.time() < deadline:
                message = consumer.poll(1.0)
                if message is None:
                    continue
                if message.error():
                    self.stderr.write(f"Erreur Kafka : {message.error()}")
                    continue
                record(message)
        except KeyboardInterrupt:
            self.stdout.write("Écoute interrompue.")
        finally:
            consumer.unassign()

    # -- utilitaires ------------------------------------------------------

    @staticmethod
    def _watermarks(consumer, topic, partition):
        from confluent_kafka import TopicPartition

        return consumer.get_watermark_offsets(TopicPartition(topic, partition), timeout=10, cached=False)

    @staticmethod
    def _timestamp(message):
        kind, millis = message.timestamp()
        if kind == 0 or millis is None or millis < 0:  # TIMESTAMP_NOT_AVAILABLE
            return None
        return datetime.fromtimestamp(millis / 1000, tz=timezone.utc)

    @classmethod
    def _describe(cls, message):
        raw = message.value() or b""
        try:
            value = json.loads(raw.decode("utf-8"))
            preview = None
        except (UnicodeDecodeError, ValueError):
            value = None
            preview = cls._binary_preview(raw)
        key = message.key()
        stamp = cls._timestamp(message)
        return {
            "partition": message.partition(),
            "offset": message.offset(),
            "timestamp": stamp.isoformat() if stamp else None,
            "key": key.decode("utf-8", "replace") if isinstance(key, bytes) else key,
            "headers": {
                name: (data.decode("utf-8", "replace") if isinstance(data, bytes) else data)
                for name, data in (message.headers() or [])
            },
            "value": value,
            "raw": preview,
        }

    @staticmethod
    def _binary_preview(raw: bytes) -> str:
        # Octet magique 0 + identifiant de schéma sur 4 octets : format du
        # Schema Registry Confluent (Avro, Protobuf ou JSON Schema).
        if len(raw) > 5 and raw[0] == 0:
            schema_id = int.from_bytes(raw[1:5], "big")
            return f"Schema Registry (schéma {schema_id}), {len(raw)} octets : {raw[:48].hex()}"
        return f"{len(raw)} octets : {raw[:48]!r}"

    @staticmethod
    def _node(value):
        metadata = value.get("metadata") if isinstance(value.get("metadata"), dict) else {}
        for source in (value, metadata):
            for key in ("node_id", "nodeId", "node", "device_id", "deviceId", "sensor_id", "sensorId"):
                if source.get(key):
                    return source[key]
        return "inconnu"
