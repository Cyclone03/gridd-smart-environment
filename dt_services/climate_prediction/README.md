# Climate Prediction

Prédiction climatique **H+1** (température et humidité intérieures) pour chacune
des six zones GRIDD, avec un modèle Keras par zone. Les résultats sont publiés
sur le bus d'événements ; Data Storage les persiste et Monitoring and History
les pousse aux navigateurs. Les snapshots Open-Meteo sont produits par
`dt_data_management/data_acquisition/external_data_acquisition` et lus depuis Data Storage.

Le service fait partie des services DT (`dt_services/climate_prediction`)
et tourne dans un conteneur dédié (cible Docker `climate-prediction`, avec
TensorFlow) : l'image de l'API reste
légère et n'importe jamais TensorFlow ni numpy.

## Contrat

| | |
|---|---|
| Commandes | `python manage.py run_ai_predictions` (planificateur de prédictions) ; `--once [--zone <code>]` (un cycle de prédiction) ; `python manage.py ai_prediction_healthcheck` |
| Kafka sortie | `KAFKA_TOPIC_AI_PREDICTIONS` (`gridd.backend.ai_prediction.events`) : `climate_prediction.generated` (clé : zone), source `ai_prediction_service` — voir `docs/events.md` |
| Kafka entrée | aucune |
| Données lues | dernières mesures `temperature` et `humidity` des zones actives (base, ou API REST avec `AI_OBSERVATION_SOURCE=api`) et dernier snapshot météo persisté |
| État local | registre SQLite des publications et battement de cœur dans `AI_STATE_DIR` (volume persistant) |

### Réglages

| Variable | Défaut | Rôle |
|---|---|---|
| `AI_APPROVED_SCALER_SHA256` | vide | les 12 empreintes `scaler_x`/`scaler_y` approuvées (voir Dépannage) ; vide = modèles non chargés, aucune prédiction publiée |
| `AI_ISOLATED_ENVIRONMENT` | `false` (`true` dans l'image `climate-prediction`) | confirmation que les artefacts sont chargés dans un conteneur isolé |
| `AI_ARTIFACT_MANIFEST_PATH` | `dt_services/climate_prediction/artifacts/manifest.json` | manifeste des artefacts |
| `AI_STATE_DIR` | `~/.gridd-ai-prediction` (`/var/lib/ai-predictions` dans l'image) | dossier du registre et du battement de cœur |
| `AI_PREDICTION_LEDGER_PATH`, `AI_PREDICTION_HEARTBEAT_PATH` | dans `AI_STATE_DIR` | chemins explicites |
| Planification | fixe | un cycle à chaque heure entière UTC ; les cycles ne sont pas configurables par intervalle |
| `AI_PREDICTION_HEARTBEAT_INTERVAL_SECONDS` / `_MAX_AGE_SECONDS` | `30` / `180` | battement de cœur et seuil du healthcheck |
| `AI_OBSERVATION_SOURCE` | `database` | `database` (lecture directe) ou `api` (`GRIDD_API_BASE_URL`) |
| `EVENT_BUS`, `KAFKA_*` | ceux de l'API | bus interne du backend (pas `KAFKA_SENSORS_*`) |

## Structure

```text
core/                              Python pur : bibliothèque standard, numpy à l'inférence
  domain/        observations, météo, événements (ClimatePredictionEvent,
                 résultats, registre (PredictionClaim), SchedulerSettings, zones
  inference/     contrat X/Y, manifeste et registre d'artefacts, approbation des
                 scalers, ArtifactLoader (vérifications SHA-256), ModelPredictor
  errors/        une exception par fichier
  ports/         ObservationSource, WeatherSource, PredictionPublisher,
                 PredictionLedger, Heartbeat
  services/      DataCollectionService, PredictionOrchestrator, PredictionCycle,
                 PredictionScheduler
adapters/
  persistence/   DatabaseObservationSource (ORM), SQLitePredictionLedger, FileHeartbeat
  http/          GriddApiObservationSource, http_json
  messaging/     EventBusPredictionPublisher (bus partagé dt_data_distribution.messaging)
  inference/     keras_artifact_loaders (TensorFlow / joblib, imports tardifs)
artifacts/       manifest.json + zone1…zone6 (modèle .h5, scalers .joblib)
composition.py   assemble le cœur et les adaptateurs selon les réglages AI_*
management/      run_ai_predictions, ai_prediction_healthcheck
```

Dépendances d'inférence : `requirements-climate-prediction.txt` (installé
seulement dans l'image `climate-prediction`).

## Fonctionnement

1. `PredictionCycle` charge les six modèles. Avant toute désérialisation,
   `ArtifactLoader` exige `AI_ISOLATED_ENVIRONMENT=true`, l'approbation des deux
   empreintes de scaler de la zone et vérifie le SHA-256 de chaque fichier.
   Une zone en échec n'empêche pas les autres ; sans modèle utilisable,
   l'inférence est ignorée et le cycle se termine en erreur.
2. `external_data_acquisition` acquiert et publie périodiquement les snapshots
   Open-Meteo; Database les persiste. Le module IA lit le dernier snapshot
   persisté une fois par cycle et exige que son point horaire prévisionnel
   corresponde exactement à la cible.
3. Pour chaque zone, dans l'ordre du mapping confirmé :
   - les dernières mesures intérieures doivent avoir `quality_status=normal`,
     des unités °C/C et %, des horodatages capteur explicites et moins de
     10 minutes. Température et humidité doivent appartenir à la même heure
     entière UTC que le cycle et rester à 5 minutes l'une de l'autre. Les
     timestamps capteur restent inchangés ; aucune mesure n'est rééchantillonnée
     ni substituée si elle ne correspond pas à cette heure ;
   - le point courant Open-Meteo conserve son `current.time` d'origine et est
     accepté jusqu'à 15 minutes d'âge. Le point horaire réel
     `forecast_h1.time` doit être exactement à l'heure cible ; aucune
     interpolation météo n'est faite ;
   - les caractéristiques sont produites dans l'ordre X confirmé
     `[indoor_temperature, indoor_humidity, outdoor_temperature, outdoor_humidity]`
     (conditions météo courantes, jamais la prévision) ; la sortie est
     `[indoor_temperature, indoor_humidity]` ;
   - `target_at` = heure entière UTC de référence du cycle + 1 h. Les entrées
     conservent leurs timestamps réels ; les publications restent marquées
     `experimental`, car l'horizon d'entraînement des modèles n'est pas confirmé.
     Cette planification horaire est une convention opérationnelle et ne valide
     pas scientifiquement un horizon appris de 60 minutes.
   - la version publiée contient le numéro du modèle et le SHA-256 du H5.
4. Chaque échec est journalisé et isolé à sa zone.

Mapping confirmé (`core/domain/zones.py`) :

| Modèle | Code de zone |
|---|---|
| `modelZone1` | `open-workspace` |
| `modelZone2` | `server-equipment-room` |
| `modelZone3` | `professors-office` |
| `modelZone4` | `individual-work-cubicle-01` |
| `modelZone5` | `meeting-room` |
| `modelZone6` | `individual-work-cubicle-02` |

Restent à confirmer auprès de l'auteur des modèles : le reshape
`(batch, 4, 1)` utilisé à l'entraînement, l'horizon exact H+1 des cibles et les
versions d'entraînement (TensorFlow, Python, NumPy, joblib).

### Déduplication et reprise

`SQLitePredictionLedger` utilise la zone et l'instant d'entrée UTC comme clé et
en dérive un UUID stable. Une entrée déjà publiée est ignorée ; après une erreur
ou un redémarrage, une prédiction en attente est republiée avec le même UUID et
le même contenu, que le module Database déduplique par `event_id`. **Le dossier
d'état doit être un volume persistant** (`ai-prediction-state` dans le
docker-compose), sinon une prédiction peut être recalculée et republiée.

La publication attend l'accusé du broker (`acks=all`, idempotence) via
`dt_data_distribution.messaging` ; le planificateur ne lance jamais deux cycles en parallèle,
exécute chaque cycle dans un processus neuf (mémoire de TensorFlow rendue) et
continue après un cycle en erreur. Le battement de cœur indique que le
planificateur est vivant, pas que le dernier cycle a réussi.

## Exécution

Docker (depuis la racine du dépôt) : service `climate-prediction` de
`backend/docker-compose.yml`, image construite avec `target: climate-prediction`, même
`backend/.env` que l'API.

Hors Docker :

```bash
cd backend
pip install -r requirements.txt -r requirements-climate-prediction.txt
export AI_STATE_DIR=./state AI_ISOLATED_ENVIRONMENT=true
python manage.py run_ai_predictions --once          # un cycle
python manage.py run_ai_predictions                 # planificateur
```

Avec `EVENT_BUS=memory`, le processus persiste lui-même les événements (bus
synchrone) : pratique pour un essai local sans Kafka.

Tests : `python manage.py test dt_services.climate_prediction` (les tests de `ModelPredictor`
sont ignorés si numpy n'est pas installé).

## Réutiliser le module

Le cœur ne connaît ni Django, ni Kafka, ni TensorFlow : il reçoit ses
dépendances par ses ports et deux fonctions de chargement
(`model_loader`, `scaler_loader`). Pour l'intégrer ailleurs, copier `core/`,
`artifacts/` et `shared/kernel/`, puis fournir une source d'observations,
une source météo (l'adaptateur `DatabaseWeatherSource` lit les snapshots
persistés), un publieur et, si besoin, `SQLitePredictionLedger` et
`FileHeartbeat`.

## Dépannage

### `ArtifactTrustError: Both scaler SHA-256 values require explicit provenance approval`

Comportement voulu : les scalers `.joblib` sont des pickles, dont la lecture
peut exécuter du code. Ils ne sont chargés que si leurs empreintes figurent
dans `AI_APPROVED_SCALER_SHA256`. Le message indique la zone, les empreintes
non approuvées et le nombre d'empreintes reçues : `0 approved digest(s)
configured` signifie que la variable est vide ou absente du conteneur.

Approuver est une décision de confiance, à prendre après revue :

1. vérifier que chaque fichier correspond au manifeste (SHA-256) et au blob Git
   enregistré (`git hash-object <fichier>` = `git_blob`) ;
2. confirmer auprès de l'auteur des modèles que le commit source
   (`source.commit` du manifeste) est bien celui de l'entraînement ;
3. renseigner les 12 empreintes `scaler_x`/`scaler_y`, par exemple :

```bash
python -c "import json;m=json.load(open('dt_services/climate_prediction/artifacts/manifest.json'));print(','.join(z['files'][k]['sha256'] for z in m['zones'].values() for k in ('scaler_x','scaler_y')))"
```

Séparateurs acceptés : virgule, point-virgule, espace ou retour à la ligne ;
majuscules (sortie de `Get-FileHash`) et guillemets tolérés. Une valeur qui
n'est pas une empreinte SHA-256 fait échouer le démarrage. Les modèles `.h5`
sont vérifiés par leur SHA-256 à chaque chargement.

### Approbation humaine rapportée pour l'intégration

L'autorisation communiquée pour le projet `gridd-itest-20261205-1539` est
consignée dans `docker/integration.climate-approval.json` comme approbation
humaine rapportée : le demandeur indique que Karina, responsable des modèles,
a confirmé leur origine et autorisé leur chargement dans cet environnement de
test. Le registre lie cette décision aux douze empreintes de scalers du
manifeste. Il ne contient ni signature ni attestation cryptographique.

Le validateur d'intégration n'accepte cette approbation que pour ce projet, avec
les douze empreintes exactes, l'isolation réseau et les protections du
conteneur. Le statut du manifeste reste
`provenance_status=not_cryptographically_verified` et
`joblib_deserialization_approved=false` : cette approbation rapportée n'est pas
une preuve cryptographique et ne vaut pas autorisation de production.

### `Indoor and outdoor timestamps differ by more than five minutes`

Les conditions courantes Open-Meteo sont basées sur des données météo de
résolution 15 minutes ([documentation Open-Meteo](https://open-meteo.com/en/docs)).
Leur horodatage `current.time` est conservé tel quel et le point est accepté
jusqu'à 15 minutes d'âge; il n'entre pas dans le contrôle de cohérence entre
les deux mesures intérieures. Le planificateur déclenche à chaque heure entière
UTC. Les deux dernières mesures intérieures doivent appartenir à cette heure,
et le point horaire Open-Meteo doit être exactement à l'heure cible suivante.
Dans le cas contraire, la zone est indisponible avec une raison explicite.
Un cycle manuel (`--once`) applique les mêmes contrôles.

### `temperature observation are stale (… seconds old)`

Aucune mesure récente (moins de 10 minutes) pour la zone : le capteur
n'émet plus, ou ses mesures sont rejetées par l'ingestion (voir les journaux
`[ingestion] message rejeté` du service `kafka-consumer`). Les mesures
manquantes d'une période se récupèrent avec `replay_sensor_topics`.

### `Artifact loading requires an isolated environment`

`AI_ISOLATED_ENVIRONMENT` n'est pas `true`. L'image `climate-prediction` et le docker-compose
le fixent ; hors Docker, le définir explicitement.

### `Inference dependencies are missing`

Le cycle tourne dans un environnement sans TensorFlow / joblib (image `api`
ou poste local) : utiliser l'image `climate-prediction` ou
`requirements-climate-prediction.txt`.

### Publication impossible / `Disconnected ... in state APIVERSION_QUERY`

Le module publie sur le **bus interne du backend** (`KAFKA_*`, le même que
`kafka-consumer`), jamais sur le cluster des capteurs (`KAFKA_SENSORS_*`). Un
listener `SASL_SSL` exige `KAFKA_SECURITY_PROTOCOL=SASL_SSL`,
`KAFKA_SASL_MECHANISM`, `KAFKA_USERNAME`, `KAFKA_PASSWORD` et
`KAFKA_CA_CERT_PATH` (certificat monté en lecture seule), avec un compte
autorisé à écrire sur `gridd.backend.ai_prediction.events`.
