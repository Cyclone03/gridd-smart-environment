import json
import uuid
from datetime import datetime
from datetime import timezone as datetime_timezone

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.sensor_reading import SensorReading
from dt_data_distribution.messaging import MessageRejected


class SensorMessageParser:
    """Transforme un message brut d'un topic capteur en ``SensorReading``.

    Format attendu (JSON) : ``node_id`` (ou ``nodeId``), ``value``, ``unit``,
    ``type`` facultatif mais cohérent avec le topic, horodatage facultatif et
    emplacement dans ``metadata`` et/ou ``location`` (objets).

    Formats GRIDD observés (décembre 2026) :

    - environnement : ``node_id``, ``metadata.zone = {id, label}``, sans horodatage ;
    - acoustique : ``nodeId``, ``timestamp`` ISO, ``location.zone = {id, label}`` ;
    - portes : ``nodeId``, ``observedAt`` ISO et ``timestamp`` en millisecondes ;
    - occupation : ``node_id``, ``metadata.observed_at`` (heure locale naïve,
      ignorée : l'horodatage du broker est exact), sans zone.

    Horodatage : ``observed_at`` / ``observedAt`` / ``timestamp`` (ISO 8601 ou
    epoch en secondes ou millisecondes) ; à défaut, celui du broker Kafka.
    """

    def __init__(self, topic_metrics):
        self._topic_metrics = dict(topic_metrics)

    def parse(self, message, received_at) -> SensorReading:
        payload = self._decode(message.value)
        expected_metric = self._topic_metrics.get(message.topic)
        if expected_metric is None:
            raise MessageRejected(f"topic inconnu: {message.topic}")

        metric = payload.get("type", expected_metric)
        if metric != expected_metric:
            raise MessageRejected(f"type/topic incohérent: type={metric}, topic={message.topic}")

        node_id = payload.get("node_id") or payload.get("nodeId")
        if not node_id:
            raise MessageRejected(f"node_id manquant sur topic={message.topic}")
        for field in ("value", "unit"):
            if field not in payload:
                raise MessageRejected(f"{field} manquante: {node_id}")

        source_metadata = payload.get("metadata") or {}
        if not isinstance(source_metadata, dict):
            raise MessageRejected("metadata doit être un objet JSON")
        location = payload.get("location") or {}
        if not isinstance(location, dict):
            raise MessageRejected("location doit être un objet JSON")
        # ``location`` (format acoustique) complète ``metadata`` sans l'écraser.
        source_metadata = {**location, **source_metadata}
        source_metadata = self._with_top_level_zone(source_metadata, payload)

        observed_raw = next(
            (payload[key] for key in ("observed_at", "observedAt", "timestamp") if payload.get(key) not in (None, "")),
            None,
        )
        observed_at = self._observed_at(observed_raw, message.timestamp_ms)
        metadata = dict(source_metadata)
        metadata["_kafka"] = {
            "topic": message.topic,
            "partition": message.partition,
            "offset": message.offset,
            "timestamp_ms": message.timestamp_ms,
        }
        metadata["timestamp_source"] = "payload" if observed_raw else "kafka_broker" if observed_at else "received_at"

        return SensorReading(
            event_id=self._event_id(message),
            node_id=node_id,
            metric=metric,
            value=payload["value"],
            unit=payload["unit"],
            observed_at=observed_at,
            received_at=received_at,
            source_metadata=dict(source_metadata),
            metadata=metadata,
        )

    ZONE_KEYS = ("zone", "zone_id", "zoneId", "zone_code", "zoneCode")

    @classmethod
    def _with_top_level_zone(cls, metadata, payload):
        """Certains nœuds placent la zone à la racine du message plutôt que
        dans ``metadata`` : elle est reprise dans les métadonnées."""
        if any(key in metadata for key in cls.ZONE_KEYS):
            return metadata
        found = {key: payload[key] for key in cls.ZONE_KEYS if payload.get(key)}
        return {**metadata, **found} if found else metadata

    @staticmethod
    def _decode(raw):
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (AttributeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MessageRejected("JSON Kafka invalide") from exc
        if not isinstance(payload, dict):
            raise MessageRejected("Le message capteur doit être un objet JSON")
        return payload

    # Au-delà, un epoch numérique est en millisecondes (1e11 s ≈ an 5138).
    EPOCH_MILLISECONDS_THRESHOLD = 100_000_000_000

    @classmethod
    def _observed_at(cls, raw, broker_timestamp_ms):
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            seconds = raw / 1000 if abs(raw) >= cls.EPOCH_MILLISECONDS_THRESHOLD else raw
            try:
                return datetime.fromtimestamp(seconds, tz=datetime_timezone.utc)
            except (OverflowError, OSError, ValueError) as exc:
                raise MessageRejected(f"timestamp invalide: {raw}") from exc
        if raw:
            observed_at = parse_datetime(str(raw))
            if observed_at is None:
                raise MessageRejected(f"timestamp invalide: {raw}")
            return timezone.make_aware(observed_at) if timezone.is_naive(observed_at) else observed_at
        if broker_timestamp_ms is not None and broker_timestamp_ms >= 0:
            return datetime.fromtimestamp(broker_timestamp_ms / 1000, tz=datetime_timezone.utc)
        return None

    @staticmethod
    def _event_id(message):
        # Identifiant stable pour un message Kafka donné : une relivraison
        # produit le même identifiant et n'est pas enregistrée deux fois.
        if message.partition is not None and message.offset is not None:
            return str(uuid.uuid5(uuid.NAMESPACE_URL, f"kafka:{message.topic}:{message.partition}:{message.offset}"))
        return str(uuid.uuid4())
