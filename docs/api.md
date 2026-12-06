# Contrat de l'API

Base : `GRIDD_API_URL` (ex. `https://api.gridd.example.org`). Toutes les
réponses sont en JSON ; les dates suivent ISO 8601 avec décalage horaire,
exprimées dans le fuseau du serveur (`TIME_ZONE`, défaut `America/Toronto`).

## Généralités

### Accès

Les lectures restent publiques. Les modifications des règles d'alarme
requièrent un utilisateur Django authentifié avec `is_staff=true` et un jeton
CSRF valide. La connexion d'administration utilise une session Django.

### Format des erreurs

```json
{ "detail": "Message lisible", "errors": { "champ": ["message", "…"] } }
```

`errors` n'est présent que pour les erreurs de validation (400).

| Code | Signification |
|---|---|
| 400 | Paramètres ou données invalides (`errors` par champ) |
| 404 | Ressource inconnue |
| 405 | Méthode non disponible (ex. `PUT` sur une règle) |
| 503 | `GET /api/health/` : base de données indisponible ; écriture d'une règle : Kafka ou module Database sans réponse |

### CORS et WebSocket

Les origines listées dans `CORS_ALLOWED_ORIGINS` peuvent appeler l'API depuis
un navigateur. Les WebSocket acceptent ces mêmes origines ainsi que les hôtes de
`ALLOWED_HOSTS` ; toute autre origine reçoit un refus 403.
Pour l'administration depuis un frontend séparé, autoriser son origine dans
`CORS_ALLOWED_ORIGINS` et `CSRF_TRUSTED_ORIGINS`. Les requêtes d'administration
utilisent des cookies avec credentials et l'en-tête `X-CSRFToken`.

## Zones, capteurs, observations

### `GET /api/zones/`

Zones actives, triées par nom.

```json
{
  "id": 3,
  "name": "Bureau des professeurs",
  "code": "professors-office",
  "zone_type": "office",
  "description": "",
  "active": true,
  "metrics": ["temperature", "humidity", "sound_level"],
  "threshold_profile": {
    "enabled": false,
    "max_temperature_delta_per_minute": 1.0,
    "max_humidity_delta_per_minute": 5.0,
    "max_co2_delta_per_minute": 800.0,
    "stuck_after_minutes": 15,
    "max_sound_delta_per_minute": null
  }
}
```

`metrics` liste les types de mesure ayant un capteur actif dans la zone
(nouveau). `threshold_profile` ne contient plus que les réglages de qualité
des données : les seuils d'alarme sont des [règles](#règles-dalarme).

### `GET /api/zones/<code>/latest/` — dernière mesure de chaque type pour une zone

### `GET /api/sensors/?zone=<code>` — capteurs actifs

### `GET /api/observations/?zone=<code>&type=<type>` — 1 000 dernières observations

### `GET /api/observations/latest/` — dernière observation de chaque zone et type

### `GET /api/climate-predictions/latest/` — dernière prédiction par zone active

Retourne un tableau contenant au plus une prédiction par zone active. Chaque
objet reprend exactement les champs `data` de l'événement WebSocket
`climate_prediction.created` ; une réponse vide est un tableau vide.

```json
[
  {
    "prediction_id": 17,
    "prediction_event_id": "4b9ab2a9-98a8-47d1-92d0-b794957ca4a7",
    "zone_code": "open-workspace",
    "generated_at": "2026-11-15T18:00:00+00:00",
    "target_at": "2026-11-15T19:00:00+00:00",
    "predicted_temperature_c": 23.5,
    "predicted_humidity_percent": 45.0,
    "model_version": "zone-1-v1",
    "prediction_mode": "experimental"
  }
]
```

### `GET /api/weather/latest/` — dernier instantané Open-Meteo

Retourne le dernier instantané météo commun à tous les espaces, ou `null` si
aucun instantané n'a encore été persisté. Les valeurs H+1 sont une référence
météo externe ; elles ne sont pas des prédictions de température ou d'humidité
intérieures et ne sont pas utilisées comme entrées du modèle.

```json
{
  "weather_snapshot_id": 8,
  "weather_snapshot_event_id": "88b8053b-634b-4a43-92b0-c22bed310001",
  "generated_at": "2026-11-15T18:00:00+00:00",
  "provider": "open-meteo",
  "current_at": "2026-11-15T18:00:00+00:00",
  "current_temperature_c": 18.5,
  "current_relative_humidity_percent": 55.0,
  "forecast_h1_at": "2026-11-15T19:00:00+00:00",
  "forecast_h1_temperature_c": 19.0,
  "forecast_h1_relative_humidity_percent": 57.0
}
```

Types de mesure : `temperature`, `humidity`, `sound_level`, `occupancy`, `co2`.

## Historique

### `GET /api/zones/<code>/history/`

| Paramètre | Obligatoire | Description |
|---|---|---|
| `type` | non (défaut `temperature`) | Type de mesure |
| `start`, `end` | ensemble | Bornes ISO 8601. Sans fuseau, interprétées dans `TIME_ZONE`. `end` > `start`, `start` ≤ maintenant, durée ≤ `HISTORY_MAX_RANGE_DAYS` (31 j). |
| `bucket_minutes` | non | Granularité parmi 1, 5, 15, 30, 60, 180, 360, 720, 1440 ; au plus `HISTORY_MAX_POINTS` (3 000) créneaux. Absente : la plus fine produisant au plus `HISTORY_TARGET_POINTS` (400) créneaux. |
| `hours` | compatibilité | 1, 6, 24 ou 168 (granularité 5, 5, 15, 60 min) |
| `date` | compatibilité | `AAAA-MM-JJ` : journée locale complète, créneaux de 15 min |

Priorité : `start`/`end`, puis `date`, puis `hours` (défaut 24).

Exemple : `GET /api/zones/meeting-room/history/?type=temperature&start=2026-10-27T08:00:00-04:00&end=2026-10-27T12:00:00-04:00`

```json
{
  "zone_code": "meeting-room",
  "type": "temperature",
  "start": "2026-10-27T08:00:00-04:00",
  "end": "2026-10-27T12:00:00-04:00",
  "timezone": "America/Toronto",
  "hours": 4,
  "date": null,
  "bucket_minutes": 1,
  "unit": "°C",
  "points": [
    { "time": "2026-10-27T08:00:00-04:00", "average": 22.41, "minimum": 22.3, "maximum": 22.5,
      "count": 2, "suspicious_count": 0 }
  ],
  "statistics": { "minimum": 21.9, "maximum": 23.4, "average": 22.6, "count": 236, "trend": "rising" }
}
```

- Une observation appartient à la période selon `observed_at`, ou
  `received_at` si l'horodatage capteur est absent ; borne de fin exclue.
- Les créneaux sont alignés sur l'heure locale (minuit pour 1 jour).
- `unit` est l'unité canonique (`°C`, `%`, `dBA`, `personnes`, `ppm`).
- `trend` compare le premier et le dernier créneau à une tolérance propre à
  chaque mesure.

### `GET /api/zones/<code>/hvac-energy-history/?start=<ISO>&end=<ISO>`

Retourne les estimations HVAC expérimentales persistées pour la zone, des plus
récentes aux plus anciennes. Les bornes `start`/`end` suivent le même contrat
que l'historique des mesures; l'API inclut aussi les événements générés dans
l'heure précédant `start` afin de conserver les prévisions H+1 dont l'heure
cible tombe dans la période. `limit` est facultatif, plafonné à
`HISTORY_MAX_POINTS`. Le champ `generated_at` donne l'heure de génération et
`future_h1.target_at` l'heure cible de la prévision. Une réponse vide signifie
qu'aucune estimation n'a été persistée; aucune série n'est reconstituée à
partir d'autres données.

Erreurs 400, par exemple :

```json
{ "detail": "La période demandée dépasse la limite de 31 jours.",
  "errors": { "end": ["La période demandée dépasse la limite de 31 jours."] } }
```

## Règles d'alarme

Voir [`alarms.md`](alarms.md) pour la sémantique.

| Méthode | Chemin | Accès |
|---|---|---|
| `GET` | `/api/alarm-rules/?zone=<code>\|all&metric=<type>&enabled=true\|false` | public |
| `GET` | `/api/alarm-rules/metadata/` | public |
| `GET` | `/api/alarm-rules/<id>/` | public |
| `POST` | `/api/alarm-rules/` | utilisateur `is_staff`, session + CSRF |
| `PATCH` | `/api/alarm-rules/<id>/` | utilisateur `is_staff`, session + CSRF |
| `DELETE` | `/api/alarm-rules/<id>/` | utilisateur `is_staff`, session + CSRF |

### Session d'administration des alarmes

- `GET /api/alarm-admin/session/` : vérifie la session et pose le cookie CSRF.
- `POST /api/alarm-admin/session/` : corps `{"username": "...", "password": "..."}` ;
  seuls les comptes actifs `is_staff` obtiennent une session.
- `DELETE /api/alarm-admin/session/` : ferme la session.

Les comptes administrateurs sont gérés par l'administration Django; aucune
inscription publique ni attribution de rôle depuis l'interface GRIDD n'est
exposée.

Filtre `zone=<code>` : règles de cette zone **et** éventuelles règles globales
héritées ; `zone=all` : règles globales uniquement. Les nouvelles règles
doivent toujours cibler un espace précis.

### Représentation

```json
{
  "id": 3,
  "name": "Température élevée",
  "description": "",
  "zone": "meeting-room",
  "zone_name": "Salle de réunion",
  "metric": "temperature",
  "operator": "outside_range",
  "threshold": 18.0,
  "threshold_high": 28.0,
  "unit": "°C",
  "condition_label": "> 28 °C",
  "enabled": true,
  "severity": "warning",
  "min_duration_seconds": 0,
  "hysteresis": 0.0,
  "active_alerts": 0,
  "created_at": "…", "updated_at": "…", "created_by": "gestion", "updated_by": "gestion"
}
```

Champs modifiables : `name`, `description`, `zone` (code d'un espace
obligatoire), `metric` (`temperature`, `humidity`, `occupancy`),
`operator` (`outside_range` uniquement), `threshold` (minimum),
`threshold_high` (maximum),
`enabled`, `severity` (`info`, `warning`, `critical`),
`min_duration_seconds` (0–86 400), `hysteresis` (doit rester à `0`). Lecture seule :
`unit`, `condition_label`, `active_alerts`, métadonnées.

### Validation (400)

- seules `temperature`, `humidity` et `occupancy` sont configurables ; une
  alarme est déclenchée sous le minimum ou au-dessus du maximum ;
- les deux bornes sont inclusivement limitées à 15–30 °C, 30–60 % et 0–46
  personnes, respectivement ; les seuils d'occupation sont entiers ;
- la borne haute doit dépasser la borne basse d'au moins une unité ; une seule
  plage est autorisée par paramètre et par espace ;
- une mesure revenue dans l'intervalle inclusif `[minimum, maximum]` résout
  l'alarme ; aucune hystérésis supplémentaire n'est appliquée.

### Effets des modifications

| Action | Effet sur les alertes en cours de la règle |
|---|---|
| `PATCH {"enabled": false}` | résolues (`resolution: "rule_disabled"`) |
| `PATCH` d'un champ de condition (`zone`, `metric`, `operator`, seuils, durée, hystérésis) | résolues (`"rule_updated"`) ; réévaluation à la prochaine mesure |
| `PATCH {"severity": …}` | gravité mise à jour |
| `DELETE` | résolues (`"rule_deleted"`), puis règle supprimée |

### `GET /api/alarm-rules/metadata/`

Catalogue utilisé par le formulaire : `metrics` (clé, libellé, unité,
`integer`, `min`, `max`, opérateurs). Ici `min` et `max` sont les bornes
extérieures des curseurs minimum et maximum. `operators` contient uniquement
`outside_range`; `severities`
et `max_duration_seconds` complètent le catalogue.

## Alertes et événements

### `GET /api/alerts/`

Chaque alerte est un épisode : déclenchement puis éventuelle résolution. C'est
l'historique des événements d'alarme (règles) et des alertes de qualité des
données (`rule: null`, code `DATA_QUALITY_<TYPE>`).

| Paramètre | Description |
|---|---|
| `active` | `true` / `false` |
| `zone` | code de zone |
| `rule` | identifiant de règle |
| `severity` | `info`, `warning`, `critical` |
| `since`, `until` | bornes ISO 8601 sur `created_at` |
| `limit` | 1–1 000 (défaut 500) ; tri du plus récent au plus ancien |

```json
{
  "id": 4,
  "zone": 4, "zone_code": "meeting-room", "zone_name": "Salle de réunion",
  "observation": 23631,
  "rule": 5, "rule_name": "Salle de réunion trop chaude",
  "code": "RULE_5",
  "message": "Salle de réunion trop chaude — Salle de réunion : 24,9 °C (condition > 20,5 °C)",
  "severity": "warning",
  "trigger_value": 24.9,
  "created_at": "2026-10-27T16:07:20-04:00",
  "resolved_at": "2026-10-27T16:07:26-04:00",
  "resolution": "rule_disabled",
  "active": false
}
```

`resolution` : `returned_to_normal`, `rule_disabled`, `rule_updated`,
`rule_deleted`, `migrated`, ou vide. `observation` pointe vers la dernière
mesure ayant maintenu l'alerte. Si la règle est supprimée, `rule` devient
`null` mais `code` (`RULE_<id>`) et `message` restent.

## Fonctionnalités retirées

Les API de confort thermique (`/api/comfort/`) et d'estimation énergétique
(`/api/energy/`) ne sont plus routées et répondent 404. Les tables et
migrations historiques correspondantes sont conservées afin de préserver les
données déjà enregistrées.

## Santé

### `GET /api/health/`

```json
{ "status": "ok", "database": "connected", "channel_layer": "RedisChannelLayer",
  "event_bus": "kafka", "timestamp": "2026-10-27T20:04:33+00:00" }
```

503 avec `"status": "degraded"` si la base ne répond pas.

## WebSocket

### `/ws/dashboard/`

Source unique des données du tableau de bord (zones, dernières mesures,
alertes). Le frontend ne les demande pas à l'API REST : il reçoit un
instantané à chaque (re)connexion puis les changements avec leurs données.
Les routes REST correspondantes restent disponibles pour d'autres clients.

Messages envoyés par le serveur :

| Message | Quand |
|---|---|
| `{"event": "realtime.connected"}` | à l'ouverture |
| `{"event": "dashboard.snapshot", "data": {"zones": […], "latest": […], "alerts": {"active": […], "history": […], "history_days": 7}, "hvac_energy_estimates": […]}}` | juste après l'ouverture, et en réponse à `{"action": "snapshot"}` |
| `{"event": "observation.created", "data": {…}}` | chaque nouvelle observation validée (même forme que `/api/observations/`, plus `zone_code`) |
| `{"event": "climate_prediction.created", "data": {…}}` | une prédiction persistée, diffusée au groupe global et au groupe de sa zone |
| `{"event": "weather_snapshot.created", "data": {…}}` | un instantané météo Open-Meteo persisté, diffusé au groupe global |
| `{"event": "hvac_energy_estimate.created", "data": {…}}` | estimation HVAC persistée, diffusée au groupe global et au groupe de sa zone; toujours expérimentale |
| `{"event": "alerts.changed", "data": {"active": […], "history": […], "history_days": 7}}` | une alerte a été créée, résolue ou modifiée |
| `{"event": "zones.changed", "data": […]}` | une zone ou un capteur a été créé ou modifié (ingestion ou admin) |
| `{"event": "dashboard.error", "detail": "…"}` | l'instantané n'a pas pu être lu (base indisponible) |
| `{"event": "pong"}` | réponse à `{"action": "ping"}` |

Formes : `zones` comme `GET /api/zones/`, `latest` comme
`GET /api/observations/latest/`, alertes comme `GET /api/alerts/`.
`history` contient les alertes résolues des `REALTIME_ALERT_HISTORY_DAYS`
derniers jours (au plus `REALTIME_ALERT_HISTORY_LIMIT`).

Exemple `climate_prediction.created` :

```json
{
  "event": "climate_prediction.created",
  "data": {
    "prediction_id": 17,
    "prediction_event_id": "4b9ab2a9-98a8-47d1-92d0-b794957ca4a7",
    "zone_code": "open-workspace",
    "generated_at": "2026-11-15T18:00:00+00:00",
    "target_at": "2026-11-15T19:00:00+00:00",
    "predicted_temperature_c": 23.5,
    "predicted_humidity_percent": 45.0,
    "model_version": "modelZone1:sha256:…",
    "prediction_mode": "operational"
  }
}
```

Le même événement de prédiction est envoyé sur `/ws/dashboard/` et sur
`/ws/zones/<zone_code>/` pour la zone correspondante uniquement.
`prediction_mode` vaut `experimental` ou `operational`. Le message représente
un fait reçu après persistance dans Database; la livraison de bout en bout
n'est pas garantie en cas de panne Kafka entre le commit PostgreSQL et la
publication sur `database.events`.

Exemple `weather_snapshot.created` (mêmes champs que
`GET /api/weather/latest/`) :

```json
{
  "event": "weather_snapshot.created",
  "data": {
    "weather_snapshot_id": 8,
    "weather_snapshot_event_id": "88b8053b-634b-4a43-92b0-c22bed310001",
    "generated_at": "2026-11-15T18:00:00+00:00",
    "provider": "open-meteo",
    "current_at": "2026-11-15T18:00:00+00:00",
    "current_temperature_c": 18.5,
    "current_relative_humidity_percent": 55.0,
    "forecast_h1_at": "2026-11-15T19:00:00+00:00",
    "forecast_h1_temperature_c": 19.0,
    "forecast_h1_relative_humidity_percent": 57.0
  }
}
```

L'instantané météo est diffusé au groupe `/ws/dashboard/` uniquement, après
avoir été persisté par Database.

Exemple `hvac_energy_estimate.created` :

```json
{
  "event": "hvac_energy_estimate.created",
  "data": {
    "hvac_energy_estimate_id": 25,
    "hvac_energy_estimate_event_id": "9e94d913-9560-4b10-8f37-74675555bb00",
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
  }
}
```

`estimated_energy_kwh` reste réservé à un total expérimental complet. Le mode
partiel utilise uniquement `partial_subtotal_power_kw` et
`partial_subtotal_energy_kwh`, avec les composantes calculées, les composantes
indisponibles, leurs unités et leurs hypothèses; il n'est jamais agrégé ni
présenté comme une consommation totale. Les cartes du tableau de bord séparent
les résultats actuels et H+1 et affichent `—` dans les synthèses de totaux
lorsque seules des estimations partielles sont disponibles.

Quand `HVAC_PARAMETERS_BY_ZONE` n'est pas configuré, le scénario expérimental
utilise les hypothèses explicites `Vdot=480 CFM`, `v=400 CFM` (référence
d'airflow des corrections existantes) et `mode=heating`. Ces valeurs ne sont
pas des mesures du bâtiment. Les rôles de `v` et `Vdot` sont déduits des ratios
existants; cette interprétation reste une hypothèse puisque le notebook source
n'est pas dans le dépôt. Le compresseur et l'auxiliaire sont en kW; le
ventilateur suit `P_fan_W = 22.48 × (V_mode_m3_s / 0.3)^2.75`, avec
`V_mode_m3_s = airflow_cfm × 0.00047194745`, puis W → kW avant les additions.
Le bac à condensats vaut `0.150 kW` lorsqu'il est activé. Les composantes
négatives ou non finies sont indisponibles, sans correction artificielle; le
terme additif `0.001` reste exclu car son sens et son unité ne sont pas établis.
L'occupation reste inconnue si aucun capteur ne la mesure et n'est pas
nécessaire au sous-total.

L'actuel utilise température/humidité observées par GRIDD et météo actuelle
Open-Meteo. `current_at` est conservé tel que fourni et accepté jusqu'à 15
minutes d'âge, conformément à la résolution de 15 minutes documentée pour les
conditions courantes Open-Meteo; le snapshot lui-même doit rester frais. Les
mesures intérieures conservent leurs contrôles de qualité, de fraîcheur et de
cohérence de 5 minutes entre elles. H+1 utilise les prédictions intérieures IA
et la prévision Open-Meteo; le forecast doit correspondre à `target_at` à
5 minutes près et rester frais. Sinon H+1 est indisponible. Le champ `*_source`
indique la provenance des entrées expérimentales.

Actions acceptées du client :

| Action | Effet |
|---|---|
| `{"action": "snapshot"}` | renvoie `dashboard.snapshot` (bouton « Rafraîchir ») |
| `{"action": "ping"}` | renvoie `pong` et renouvelle l'inscription de la connexion (toutes les 25 s). Sans ping pendant `CHANNEL_GROUP_EXPIRY_SECONDS` (120 s), la connexion ne reçoit plus les diffusions |

### `/ws/zones/<code>/`

Observations et prédictions d'une seule zone (`observation.created` et
`climate_prediction.created`, `hvac_energy_estimate.created`).
