from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.past_reading import PastReading
from shared.kernel.events import MessageRejected
from shared.kernel.sensor_identity import sensor_key


class IngestionService:
    """Logique métier de l'ingestion d'une mesure capteur.

    1. rattachement à une zone (déduite des métadonnées du message) ;
    2. cohérence avec le capteur de la zone pour cette mesure (unité,
       activation) et avec le type ;
    3. contrôle de qualité (valeur impossible, capteur bloqué, variation rapide) ;
    4. publication de l'observation validée — sa persistance est assurée par
       le module Database.

    Lève ``MessageRejected`` pour une mesure à écarter.

    Ports : ``KnownSensorReader`` (``sensors``), ``SensorHistory`` (``history``),
    ``QualityProfileReader`` (``profiles``), ``ObservationPublisher`` (``producer``).
    """

    def __init__(self, *, zone_resolver, sensors, validator, history, profiles, assessor, producer):
        self._zone_resolver = zone_resolver
        self._sensors = sensors
        self._validator = validator
        self._history = history
        self._profiles = profiles
        self._assessor = assessor
        self._producer = producer

    def ingest(self, reading) -> dict:
        zone = self._zone_resolver.resolve(reading.source_metadata, reading.node_id)
        if zone is None:
            raise MessageRejected(
                f"zone absente pour le nœud {reading.node_id}: aucune zone dans metadata "
                f"(clés : {', '.join(sorted(reading.source_metadata)) or 'aucune'}) "
                "et nœud absent de GRIDD_NODE_ZONES"
            )
        # Un capteur par zone et par mesure : le nœud physique peut changer.
        sensor = sensor_key(zone.code, reading.metric)
        value = self._validator.validate(reading, zone.code, self._sensors.find(sensor, reading.metric))
        quality = self._assessor.assess(
            metric=reading.metric,
            value=value,
            observed_at=reading.observed_at,
            now=reading.received_at,
            history=self._history.recent(sensor, reading.metric),
            profile=self._profiles.for_zone(zone.code),
        )

        payload = {
            "event_id": reading.event_id,
            "node_id": reading.node_id,
            "metric": reading.metric,
            "value": value,
            "unit": reading.unit,
            "observed_at": reading.observed_at.isoformat() if reading.observed_at else None,
            "received_at": reading.received_at.isoformat(),
            "metadata": reading.metadata,
            "sensor_metadata": reading.source_metadata,
            "quality_status": quality.status,
            "quality_reason": quality.reason,
            "zone": {"code": zone.code, "name": zone.name, "type": zone.zone_type},
        }
        self._producer.publish(payload)
        self._history.record(sensor, reading.metric, PastReading(value, reading.observed_at, reading.received_at))
        return payload
