# Topics et événements Kafka

Tous les noms de topics sont configurables (voir `backend/.env.example`).

## Topics

| Topic (défaut) | Producteur | Consommateurs | Clé |
|---|---|---|---|
| `gridd.obs.environmental.temperature`, `…humidity`, `…co2`, `gridd.obs.acoustic.sound_level`, `gridd.obs.occupancy.count` | capteurs, simulateur | `ingestion` (connexion `sensors`) | nœud |
| `gridd.backend.ingestion.observations` | `ingestion` | `database` | zone |
| `gridd.backend.alarms.events` | `alarms` | `database` | zone ou `rule:<id>` |
| `gridd.backend.alarms.commands` | `alarms` (API) | `database` | `rule:<id>` |
| `gridd.backend.database.events` | `database` | `alarms`, `realtime` | zone ou `rule:<id>` |
| `gridd.backend.database.replies` | `database` | émetteur de la commande | `correlation_id` |
| `gridd.backend.ai_prediction.events` | `ia` (source `ai_prediction_service`) | `database` | zone ou `weather` |

Par défaut, `database` lit aussi `gridd.backend.ai_prediction.events`.
`DATABASE_SUBSCRIBED_TOPICS`, lorsqu'il est défini, remplace la liste par défaut
et doit donc inclure ce topic pour activer la persistance des prédictions.
`run_consumers` crée les topics internes manquants si
`KAFKA_AUTO_CREATE_TOPICS=true` (`KAFKA_TOPIC_PARTITIONS`,
`KAFKA_TOPIC_REPLICATION_FACTOR`).

## Message capteur

Inchangé par rapport à la version précédente :

```json
{
  "node_id": "environmental-node01",
  "type": "temperature",
  "value": 22.4,
  "unit": "C",
  "timestamp": "2026-10-27T08:00:00-04:00",
  "metadata": { "zone": { "id": "professors-office", "label": "Bureau des professeurs" } }
}
```

`nodeId`, `observed_at` et `observedAt` sont aussi acceptés. Le capteur
enregistré est celui de la zone pour cette mesure (`<zone>-<mesure>`) ; le
`node_id` n'est qu'une provenance : un nœud déplacé alimente sa nouvelle zone. Sans horodatage,
celui du broker est utilisé. Un message invalide est journalisé puis ignoré.

## Enveloppe des événements internes

```json
{
  "type": "observation.validated",
  "payload": { "…": "…" },
  "source": "ingestion",
  "event_id": "6c1d…",
  "occurred_at": "2026-11-04T19:58:02.103+00:00",
  "correlation_id": null,
  "reply_to": null
}
```

`correlation_id` et `reply_to` ne sont renseignés que pour les commandes.

## Catalogue

### `ingestion` → `database`

**`observation.validated`**

```json
{
  "event_id": "uuid (stable pour un message Kafka donné)",
  "node_id": "environmental-node01", "metric": "temperature",
  "value": 22.4, "unit": "C",
  "observed_at": "ISO 8601 | null", "received_at": "ISO 8601",
  "metadata": { "zone": {…}, "_kafka": {…}, "timestamp_source": "payload" },
  "sensor_metadata": { "zone": {…} },
  "quality_status": "normal | suspicious | invalid", "quality_reason": "",
  "zone": { "code": "professors-office", "name": "Bureau des professeurs", "type": "office | null" }
}
```

### `alarms` → `database`

| Type | Contenu | Effet |
|---|---|---|
| `alert.raised` | `zone_code`, `code`, `rule_id`, `severity`, `message`, `trigger_value`, `observation_id`, `refresh_fields` | ouvre l'alerte, ou met à jour les champs `refresh_fields` de l'alerte active |
| `alert.resolved` | `zone_code`, `code`, `resolution`, `observation_id` | clôt l'alerte active |
| `alarm_state.saved` | `rule_id`, `zone_code`, `status`, `pending_since`, `last_value`, `last_observed_at` | enregistre l'état (règle, zone) |
| `alarm_rule.reset` | `rule_id`, `alert_code`, `resolution` | clôt les alertes de la règle et efface ses états |
| `alarm_rule.severity_propagated` | `rule_id`, `alert_code`, `severity` | reporte la gravité sur les alertes actives |

### Commandes (réponse attendue)

| Type | Topic | Contenu | Réponse `data` |
|---|---|---|---|
| `alarm_rule.create` | `alarms.commands` | `fields`, `user_id` | `rule_id` |
| `alarm_rule.update` | `alarms.commands` | `rule_id`, `fields`, `user_id` | `rule_id`, `changed_fields` |
| `alarm_rule.delete` | `alarms.commands` | `rule_id` | `rule_id` |

`fields` désigne la zone par son code (`null` = toutes les zones).

Réponses sur `database.replies` :

- `command.succeeded` : `{"data": {…}}` ;
- `command.failed` : `{"error": {"code": "not_found | invalid | error", "message": "…", "errors": {"champ": ["…"]}}}`.

### `ia` → `database`

Topic : `gridd.backend.ai_prediction.events`. Les prédictions sont publiées par
Climate Prediction (`dt_services/climate_prediction`) et les snapshots
météo par `dt_data_management/data_acquisition/external_data_acquisition`. Pour préserver le contrat historique, le
champ `source` reste `ai_prediction_service` (valeur contrôlée par le module
Database).

**`climate_prediction.generated`** utilise la même enveloppe que les autres
événements internes. `occurred_at` est l'instant de génération; `generated_at`
dans le payload le répète explicitement. Les deux horodatages sont UTC.

```json
{
  "type": "climate_prediction.generated",
  "payload": {
    "zone_code": "open-workspace",
    "generated_at": "2026-11-15T19:00:00+00:00",
    "target_at": "2026-11-15T20:00:00+00:00",
    "predicted_temperature_c": 23.5,
    "predicted_humidity_percent": 45.0,
    "model_version": "modelZone1:sha256:…",
    "prediction_mode": "operational"
  },
  "source": "ai_prediction_service",
  "event_id": "uuid",
  "occurred_at": "2026-11-15T19:00:00+00:00",
  "correlation_id": null,
  "reply_to": null
}
```

`prediction_mode` vaut obligatoirement `experimental` ou `operational`.
Les essais expérimentaux ne doivent pas être publiés sur le Kafka partagé.
La clé Kafka est `zone_code`; le producteur attend un accusé de livraison.
`database` valide le contrat, vérifie que la zone existe et est active, puis
persiste l'événement de façon idempotente via `event_id`. Après insertion, il
publie `climate_prediction.persisted` sur `database.events`, avec la même clé
Kafka de zone et `prediction_event_id` pour référencer l'événement source.
`realtime` valide ce fait puis diffuse `climate_prediction.created` au groupe du
tableau de bord et au groupe WebSocket de la zone concernée. La persistance et
la publication Kafka ne forment pas une transaction distribuée : une panne
après le commit en base peut laisser la prédiction enregistrée sans événement
reçu par `realtime`; une livraison de bout en bout n'est donc pas garantie.

**`weather_snapshot.generated`** publie les conditions courantes et la prévision
météo Open-Meteo pour l'heure suivante. Le worker d'acquisition externe le
publie indépendamment du chargement des modèles IA. Le consommateur Database
le valide et le persiste de façon idempotente via `event_id`, puis publie
`weather_snapshot.persisted` sur `database.events`. La prévision météo H+1 est
une référence externe pour l'interface et n'est pas une prédiction intérieure
ni une entrée du modèle.

```json
{
  "type": "weather_snapshot.generated",
  "payload": {
    "generated_at": "2026-11-15T18:00:00+00:00",
    "provider": "open-meteo",
    "current_at": "2026-11-15T18:00:00+00:00",
    "current_temperature_c": 18.5,
    "current_relative_humidity_percent": 55.0,
    "forecast_h1_at": "2026-11-15T19:00:00+00:00",
    "forecast_h1_temperature_c": 19.0,
    "forecast_h1_relative_humidity_percent": 57.0
  },
  "source": "ai_prediction_service",
  "event_id": "uuid",
  "occurred_at": "2026-11-15T18:00:00+00:00",
  "correlation_id": null,
  "reply_to": null
}
```

### `energy_estimation_service` → `database`

Le service énergétique consomme sur `database.events` les observations
persistées (`temperature`, `humidity`, `occupancy`), l'instantané Open-Meteo et
les prédictions intérieures H+1. Il publie ses résultats sur
`gridd.backend.energy.events`; `database` valide et persiste l'événement avant
de le republier sur `database.events` sous le type
`hvac_energy_estimate.persisted`. La clé Kafka est `zone_code`.

Quand `HVAC_PARAMETERS_BY_ZONE` n'est pas configuré, le scénario expérimental
utilise les hypothèses explicites `Vdot=480 CFM`, `v=400 CFM` (référence
d'airflow des corrections existantes) et `mode=heating`. Elles ne sont pas des
paramètres réels du bâtiment. Les rôles de `v` et `Vdot` sont déduits des
ratios existants; cette interprétation reste une hypothèse puisque le notebook
source n'est pas dans le dépôt. Le ventilateur suit
`P_fan_W = 22.48 × (airflow_cfm × 0.00047194745 / 0.3)^2.75`; sa puissance est
convertie de W en kW avant toute addition. Le compresseur et l'auxiliaire sont
en kW; le bac de condensats vaut `0.150 kW` lorsqu'il est activé. `motor_speed`
n'est pas utilisé comme débit. Les composantes négatives ou non finies sont
indisponibles; le terme additif `0.001` est exclu car son sens et son unité ne
sont pas établis. Le statut `partial` contient un sous-total expérimental
(`partial_subtotal_*`), jamais un total de consommation. Le contrat liste les
composantes incluses, les indisponibles, les unités, les hypothèses et la
provenance `*_source`. L'occupation reste inconnue sans capteur et n'est pas
requise pour calculer les composantes HVAC.

L'actuel utilise les observations de température/humidité GRIDD et la météo
actuelle Open-Meteo. `current_at` est conservé tel que fourni et accepté
jusqu'à 15 minutes d'âge, conformément à la résolution de 15 minutes documentée
pour ses conditions courantes; le snapshot lui-même doit rester frais. Les
mesures intérieures conservent leurs contrôles de qualité, de fraîcheur et de
cohérence de 5 minutes entre elles. H+1 utilise les prédictions intérieures IA
et la météo Open-Meteo prévue à `target_at`; l'alignement reste à 5 minutes
près et les vérifications de fraîcheur sont conservées. Sans correspondance,
H+1 est indisponible.

```json
{
  "type": "hvac_energy_estimate.generated",
  "payload": {
    "zone_code": "open-workspace",
    "generated_at": "2026-11-15T18:00:00+00:00",
    "calculation_mode": "experimental",
    "current_status": "unavailable",
    "current_missing_inputs": ["indoor_temperature"],
    "current": null,
    "future_h1_status": "unavailable",
    "future_h1_missing_inputs": ["indoor_h1_prediction"],
    "future_h1": null,
    "validation_warnings": ["estimate_is_experimental_and_not_a_metered_energy_reading"]
  },
  "source": "energy_estimation_service",
  "event_id": "uuid",
  "occurred_at": "2026-11-15T18:00:00+00:00",
  "correlation_id": null,
  "reply_to": null
}
```

Les températures des capteurs et d'Open-Meteo restent en °C dans leurs
événements d'origine. Le calcul convertit les températures absolues en °F à sa
frontière; `T_iwb` est estimée depuis la température sèche intérieure et
l'humidité relative avec l'approximation empirique de Stull (pression standard),
et n'est pas assimilée à la température sèche. Le statut `partial` n'inclut
aucun champ de puissance/énergie totale. Pour H+1, l'occupation reste inconnue
car elle n'est pas prédite; elle n'est pas remplacée par une observation
ancienne ni par une valeur par défaut.

### `database` → modules

| Type | Contenu | Consommateurs |
|---|---|---|
| `observation.persisted` | observation enregistrée (`id`, `zone`, `zone_code`, `zone_name`, `sensor`, `sensor_node_id`, `type`, `value`, `unit`, `observed_at`, `received_at`, `quality_status`, `quality_reason`, `metadata`) | `alarms`, `energy`, `realtime` |
| `climate_prediction.persisted` | prédiction enregistrée (`prediction_id`, `prediction_event_id`, `zone_code`, `generated_at`, `target_at`, `predicted_temperature_c`, `predicted_humidity_percent`, `model_version`, `prediction_mode`) | `energy`, `realtime` |
| `weather_snapshot.persisted` | instantané Open-Meteo enregistré (`weather_snapshot_id`, `weather_snapshot_event_id`, `generated_at`, températures et humidités actuelles et H+1) | `energy`, `realtime` |
| `hvac_energy_estimate.persisted` | estimation HVAC persistée, ses statuts, résultats, entrées manquantes et avertissements | `realtime` |
| `alerts.changed` | `zone_code` (ou `null`) | `realtime` |
| `zones.changed` | `zone_code` (ou `null`) — zone créée / renommée, capteur créé, modification dans l'admin | `realtime` |
| `alarm_rule.changed` | `rule_id`, `action` (`created`, `updated`, `deleted`), `changed_fields`, `enabled`, `severity` | `alarms` |

`observation.persisted` est relayé tel quel aux navigateurs
(`{"event": "observation.created", "data": …}` sur `/ws/dashboard/`).
`weather_snapshot.persisted` est relayé sous la forme
`{"event": "weather_snapshot.created", "data": …}`.
`hvac_energy_estimate.persisted` est relayé sous la forme
`{"event": "hvac_energy_estimate.created", "data": …}` au tableau de bord et à
la zone correspondante.
Pour `alerts.changed` et `zones.changed`, le module `realtime` lit une seule
fois la nouvelle liste (alertes actives + historique récent, ou zones) et la
diffuse avec le message : les navigateurs ne refont aucune requête HTTP.
