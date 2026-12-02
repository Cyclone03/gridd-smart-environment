# Contrat de l'API

Base : `GRIDD_API_URL` (ex. `https://api.gridd.example.org`). Toutes les
réponses sont en JSON ; les dates suivent ISO 8601 avec décalage horaire,
exprimées dans le fuseau du serveur (`TIME_ZONE`, défaut `America/Toronto`).

## Généralités

### Accès

Pas d'authentification pour le moment : toutes les requêtes, lectures et
écritures, sont acceptées sans jeton. En production, restreindre l'accès à
l'API par le réseau ou un proxy.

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
| `POST` | `/api/alarm-rules/` | libre |
| `PATCH` | `/api/alarm-rules/<id>/` | libre |
| `DELETE` | `/api/alarm-rules/<id>/` | libre |

Filtre `zone=<code>` : règles de cette zone **et** règles globales ;
`zone=all` : règles globales uniquement.

### Représentation

```json
{
  "id": 3,
  "name": "Niveau sonore élevé",
  "description": "",
  "zone": null,
  "zone_name": null,
  "metric": "sound_level",
  "operator": "gte",
  "threshold": 50.0,
  "threshold_high": null,
  "unit": "dBA",
  "condition_label": "≥ 50 dBA",
  "enabled": true,
  "severity": "warning",
  "min_duration_seconds": 0,
  "hysteresis": 0.0,
  "active_alerts": 0,
  "created_at": "…", "updated_at": "…", "created_by": "gestion", "updated_by": "gestion"
}
```

Champs modifiables : `name`, `description`, `zone` (code ou `null` = toutes
les zones), `metric`, `operator` (`gt`, `gte`, `lt`, `lte`, `outside_range`,
`inside_range`), `threshold`, `threshold_high` (intervalles uniquement),
`enabled`, `severity` (`info`, `warning`, `critical`),
`min_duration_seconds` (0–86 400), `hysteresis` (≥ 0). Lecture seule :
`unit`, `condition_label`, `active_alerts`, métadonnées.

### Validation (400)

- `name` non vide ; `metric` connu ; `operator` autorisé pour la mesure ;
- intervalles : `threshold_high` obligatoire et > `threshold` ; seuil simple :
  `threshold_high` doit être absent ou `null` (un passage d'intervalle à seuil
  simple l'efface automatiquement) ;
- seuils dans les limites physiques de la mesure (ex. 0–100 % pour
  l'humidité) ; entiers pour `occupancy` ;
- `hysteresis` ≥ 0, entière pour `occupancy`, et inférieure à la moitié de
  l'intervalle pour `outside_range`.

### Effets des modifications

| Action | Effet sur les alertes en cours de la règle |
|---|---|
| `PATCH {"enabled": false}` | résolues (`resolution: "rule_disabled"`) |
| `PATCH` d'un champ de condition (`zone`, `metric`, `operator`, seuils, durée, hystérésis) | résolues (`"rule_updated"`) ; réévaluation à la prochaine mesure |
| `PATCH {"severity": …}` | gravité mise à jour |
| `DELETE` | résolues (`"rule_deleted"`), puis règle supprimée |

### `GET /api/alarm-rules/metadata/`

Catalogue utilisé par le formulaire : `metrics` (clé, libellé, unité,
`integer`, `min`, `max`, opérateurs), `operators` (clé, libellé, symbole,
`range`), `severities`, `max_duration_seconds`.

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
    "current_missing_inputs": ["hvac_parameters.airflow_cfm"],
    "current": null,
    "future_h1_status": "unavailable",
    "future_h1_missing_inputs": ["indoor_h1_prediction"],
    "future_h1": null,
    "validation_warnings": ["estimate_is_experimental_and_not_a_metered_energy_reading"]
  }
}
```

Les résultats `estimated_energy_kwh` sont des estimations pour la durée
`duration_hours`, pas des relevés de compteur. Les cartes HVAC du tableau de
bord affichent un total uniquement lorsque toutes les zones visibles ont une
estimation; elles indiquent « expérimental, non mesuré » et affichent `—` si
des entrées ou paramètres sont absents. Aucune valeur n'est présentée comme
fiable tant que les unités et coefficients de la fiche énergétique ne sont pas
confirmés. Depuis la vérification de `gitlab/deploiment` au commit `59e0b3d`,
les calculs occupés sont bloqués : la fiche ne concilie pas
`22.48 × (80 × V̇actual / 480)^2.75` avec la puissance spécifique déclarée
`0.281 W/cfm` et ne précise pas les unités de sortie. L'événement reste
`unavailable` avec `official_pdf_power_units_unresolved` dans les entrées
manquantes. Le paramètre `motor_speed` n'est pas utilisé : les équations
emploient un débit `V̇`, dont l'unité de référence doit encore être confirmée.

Actions acceptées du client :

| Action | Effet |
|---|---|
| `{"action": "snapshot"}` | renvoie `dashboard.snapshot` (bouton « Rafraîchir ») |
| `{"action": "ping"}` | renvoie `pong` et renouvelle l'inscription de la connexion (toutes les 25 s). Sans ping pendant `CHANNEL_GROUP_EXPIRY_SECONDS` (120 s), la connexion ne reçoit plus les diffusions |

### `/ws/zones/<code>/`

Observations et prédictions d'une seule zone (`observation.created` et
`climate_prediction.created`, `hvac_energy_estimate.created`).
