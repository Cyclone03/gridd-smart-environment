# Architecture

## Vue d'ensemble

GRIDD LAB DT est organisé en quatre couches logiques : DT Services, DT Data
Management, DT Data Distribution et DT UI. Le code technique Django est dans
`backend/`; les couches métier sont à la racine dans `dt_services/`,
`dt_data_management/` et `dt_data_distribution/`. Le frontend est dans
`ui/`.

```text
Capteurs GRIDD ──► GRIDD Data Acquisition ──┐
Open-Meteo ──────► External Data Acquisition├──► DT Data Distribution (Kafka)
                                              │                  │
                 Data Storage (PostgreSQL) ◄──┴──────────────────┘
                      │
                      ├──► Monitoring and History
                      ├──► Anomaly Detection and Alerts
                      ├──► Climate Prediction
                      └──► HVAC Energy Estimation
                                │
                      API REST / WebSocket
                                │
                 Climate Optimization UI (React)
```

## Analyse de l'existant et décisions

Avant la refonte, une seule application Django `core` réunissait modèles, API
REST, ingestion Kafka, moteur d'alarmes, temps réel et authentification.
L'ingestion était un appel synchrone (`consume_kafka` → `services.ingest_observation`)
qui, dans une même transaction, créait zones et capteurs, contrôlait la
qualité, écrivait l'observation, évaluait les règles, écrivait les alertes et
diffusait. Kafka n'était utilisé qu'en entrée et tous les composants
écrivaient directement en base.

| Élément existant | Décision | Destination |
|---|---|---|
| Modèles et migrations `core` | **Conservés** à l'identique (label `core` gardé : tables, historique des migrations et permissions `core.*_alarmrule` inchangés). Ajout d'`Observation.event_id` (idempotence). | `dt_data_management/data_storage/models/`, `dt_data_management/data_storage/migrations/` |
| Catalogue des mesures (`metrics.py`) | **Déplacé** dans le noyau partagé, découpé en classes | `backend/shared/kernel/metrics/` |
| `services.ingest_observation` (ingestion + qualité + alarmes + diffusion) | **Refactorisé** : ingestion et qualité dans `ingestion`, persistance dans `database`, alarmes dans `alarms`, diffusion dans `realtime`, reliés par Kafka | 4 modules |
| `kafka.py`, `consume_kafka` | **Supprimés**, remplacés par `SensorMessageParser` (même format accepté) et `run_consumers` (tous les modules) | `dt_data_management/data_acquisition/gridd_data_acquisition/`, `dt_data_distribution/messaging/` |
| `alarm_engine.py` | **Conservé** dans sa logique, découpé : évaluation pure (`ConditionEvaluator`, `AlarmStateMachine`, `RuleChangePolicy`) et services qui publient les décisions | `dt_services/anomaly_detection_and_alerts/` |
| `history.py`, vue `zone_history` | **Conservés**, découpés : `PeriodParser`, `BucketAggregator`, `HistoryStatistics`, service, contrôleur | `dt_services/monitoring_and_history/history/` |
| `api.py`, `alarm_api.py` | **Refactorisés** en contrôleurs minces + services (cœur) + repositories (adaptateurs), contrat REST identique | `observations`, `alarms`, `health` |
| `auth_api.py`, jetons, permissions | **Supprimés** (pas d'authentification pour le moment) ; page de connexion retirée du frontend | — |
| Confort thermique et estimation énergétique | Retirés des services actifs; schéma historique conservé pour préserver les données | — |
| Validation métier des règles dans le serializer | **Déplacée** dans `AlarmRuleValidator` (logique pure) | `dt_services/anomaly_detection_and_alerts/core/domain/` |
| `realtime.py`, `consumers.py` (Channels) | **Déplacés** ; la diffusion part désormais des faits persistés | `dt_services/monitoring_and_history/realtime/` |
| Simulateur (écrivait en base) | **Refactorisé** : publie sur les topics capteurs comme un vrai capteur | `backend/tools/simulator/` |
| Admin Django | **Conservé**, une classe par fichier | `dt_data_management/data_storage/admin/` |
| Frontend `web/` | Déployé séparément; les routes confort thermique et énergie ont été retirées | — |

## Composants de l'architecture cible

| Couche | Package physique | Responsabilité |
|---|---|---|
| DT Services | `dt_services/monitoring_and_history/` | Consultation, historique, agrégations et WebSocket |
| DT Services | `dt_services/anomaly_detection_and_alerts/` | Règles, détection, génération et résolution des alertes |
| DT Services | `dt_services/climate_prediction/` | Modèles IA, inférence et prédictions H+1 |
| DT Services | `dt_services/hvac_energy_estimation/` | Estimations énergétiques HVAC |
| DT Data Management | `dt_data_management/data_acquisition/gridd_data_acquisition/` | Réception et validation des mesures des capteurs GRIDD |
| DT Data Management | `dt_data_management/data_acquisition/external_data_acquisition/` | Collecte Open-Meteo et publication des snapshots |
| DT Data Management | `dt_data_management/data_storage/` | Modèles, migrations et persistance PostgreSQL; seul écrivain métier |
| DT Data Distribution | `dt_data_distribution/` | Client Kafka, bus, abonnements et commandes de distribution |
| DT UI | `ui/` | Interface React existante |
| Transversal | `backend/support/health/`, `backend/tools/simulator/`, `backend/shared/` | Santé, simulateur de développement, contrats et noyau commun |

`backend/shared/` contient les composants transversaux. `backend/shared/kernel/` est le noyau
pur (bibliothèque standard uniquement) et fournit les types d'événements,
catalogues, périodes, statuts et horodatages. `dt_data_distribution/`
porte le bus Kafka et mémoire; les adaptateurs propres à chaque service gardent
leurs producteurs et consommateurs.

Chaque composant métier décrit son contrat dans le `README.md` de son package.

### Organisation interne des services (architecture hexagonale)

Les cœurs métier ne connaissent ni Django, ni Kafka, ni les autres services.
Les adaptateurs relient les cas d'usage aux infrastructures de ce projet.

```text
<service>/
├── README.md        contrat : rôle, ports, événements entrants/sortants, endpoints, réglages
├── apps.py          déclaration Django + abonnements Kafka (subscriptions())
├── composition.py   racine de composition : construit les services avec leurs adaptateurs
├── core/            Python pur (vérifié par les tests)
│   ├── domain/      règles métier et valeurs (aucune E/S)
│   ├── ports/       interfaces (typing.Protocol) dont le cœur a besoin
│   └── services/    cas d'usage ; dépendances reçues par le constructeur
├── adapters/        implémentations des ports pour ce projet
│   ├── persistence/ lectures ORM (repositories), vues locales (stores) ;
│   │                écritures (writers) dans le seul module database
│   ├── messaging/   consommateur Kafka (point d'entrée), producteurs, parseurs
│   ├── http/        contrôleurs DRF, serializers, urls.py
│   └── websocket/   consommateurs Channels, routing.py (realtime)
├── management/      commandes Django (emplacement imposé par Django)
└── tests/
```

`dt_data_management/data_storage/` possède en plus `models/`, `migrations/` et `admin/`
(emplacements imposés par Django). `climate_prediction/` ajoute
`core/inference/` et `artifacts/`. Les applications Django internes à
`monitoring_and_history` restent des sous-packages d'une même couche logique.

Sens des dépendances : `adapters/` → `core/` ← `composition.py` ; `apps.py`,
les contrôleurs et les commandes obtiennent leurs services par
`composition.py`. Le cœur reçoit tout ce qui touche l'extérieur (horloge,
fuseau, transaction, publication, lecture) par injection.

## Flux

### Mesure capteur

1. `ingestion` lit un topic capteur, valide la mesure, évalue sa qualité et
   publie `observation.validated` (clé : zone).
2. `database` crée au besoin la zone et le capteur, enregistre l'observation
   (idempotent grâce à `event_id`) puis publie `observation.persisted`.
3. `alarms` met à jour les alertes de qualité et évalue les règles ; il publie
   ses décisions (`alert.raised`, `alert.resolved`, `alarm_state.saved`).
4. `database` les enregistre et publie `alerts.changed` si la liste des
   alertes actives a changé.
5. `realtime` relaie les mesures persistées aux navigateurs et, après
   `alerts.changed` / `zones.changed`, leur pousse la nouvelle liste
   d'alertes ou de zones. À la connexion, `/ws/dashboard/` envoie un
   instantané complet : le tableau de bord ne fait aucun appel HTTP
   périodique.

### Requête de lecture (frontend)

`Controller` (adaptateur HTTP) → `composition` → `Service` (cœur) → port →
`Repository` (adaptateur, lecture seule) → réponse. Aucune écriture, aucune
logique métier dans le contrôleur.

### Requête d'écriture (frontend)

Exemple : `POST /api/alarm-rules/`.

1. Le contrôleur valide la forme des données (serializer + `AlarmRuleValidator`).
2. Le service envoie la commande `alarm_rule.create` sur `alarms.commands`
   avec un `correlation_id` et attend la réponse (`CommandGateway`).
3. `database` enregistre la règle, publie `alarm_rule.changed`, puis répond
   `command.succeeded` sur `database.replies`.
4. Le service relit la règle enregistrée ; le contrôleur la renvoie (201).

Sans réponse dans `KAFKA_COMMAND_TIMEOUT_SECONDS`, l'API répond 503 ; une
commande refusée donne 400 ou 404. Les effets sur les alertes en cours
(règle désactivée, modifiée, supprimée) sont décidés par `alarms` à la
réception de `alarm_rule.changed`.

## Règles de conception (vérifiées par les tests)

`backend/tests/test_architecture.py` échoue si :

- un fichier contient plus d'une classe ;
- un service importe un autre service (seule la lecture du schéma
  `dt_data_management.data_storage.models` est autorisée, et seulement hors du cœur) ;
- le cœur d'un service (`core/`) importe Django, DRF, Channels, Kafka, un autre
  service ou l'infrastructure `shared` (seul `shared.kernel` est permis) ;
- `backend/shared/kernel/` importe autre chose que la bibliothèque standard ;
- un composant autre que Data Storage écrit en base (`save`, `create`, `update`,
  `delete`…) ;
- un contrôleur importe un adaptateur de persistance, des modèles ou `django.db` ;
- un service installé n'a pas `README.md`, `apps.py`, `composition.py`,
  `core/` et `adapters/`.

`backend/tests/test_shared_vocabulary.py` vérifie que les valeurs du noyau
(`QualityStatus`, `AlertSeverity`, `ZoneType`…) sont exactement celles des
`TextChoices` des modèles.

## Bus d'événements

| `EVENT_BUS` | Usage | Fonctionnement |
|---|---|---|
| `kafka` | production, Docker | publication sur Kafka ; `manage.py run_consumers` exécute les abonnements (un thread et un consumer group par nom d'abonnement existant) |
| `memory` | tests, développement sans Kafka | bus synchrone en mémoire : tous les abonnements sont branchés dans le processus qui publie |

Les services ne voient que des abstractions (`EventPublisher`, `EventHandler`,
`CommandGateway`) : passer de l'un à l'autre ne change aucun contrat métier.

Livraison **au moins une fois** : un consommateur valide l'offset après
traitement ; une erreur transitoire est réessayée (`KAFKA_MAX_ATTEMPTS`), un
message invalide est journalisé puis ignoré. La persistance est idempotente
(`event_id` des observations, une seule alerte active par zone et code).

### Cohérence

Avec Kafka, la base n'est mise à jour qu'après le passage par Data Storage.
Un service qui dépend de son propre état publié (état des règles dans
Anomaly Detection and Alerts, historique récent d'un capteur dans GRIDD Data Acquisition) garde donc une
vue locale (stores, dans `adapters/persistence/`), initialisée depuis la base et alimentée par ses propres
décisions. Les messages d'une même zone partagent la même clé de partition et
sont traités dans l'ordre. Avec le bus mémoire, la base est déjà à jour et
cette vue locale est désactivée.

Conséquences :

- GRIDD Data Acquisition et Anomaly Detection and Alerts tournent chacun en **une seule instance** (un
  événement `alarm_rule.changed` n'est remis qu'à une instance du groupe) ;
- avec Kafka, la réponse à une modification de règle est renvoyée dès que la
  règle est enregistrée ; la clôture des alertes en cours suit quelques
  millisecondes plus tard et le frontend en est notifié par `alerts.changed`.

## Décisions conservées de la version précédente

- **Une alerte = un épisode** (`created_at` → `resolved_at`, `resolution`).
- **Les mesures invalides n'alimentent pas les règles** : elles déclenchent
  déjà une alerte de qualité.
- **Pas d'authentification pour le moment** : l'API et l'interface sont ouvertes ; à protéger par le réseau ou un proxy.

## Climate Optimization UI

Le frontend React est dans
[`ui/`](../ui/README.md) :
`View` → `composable` → `service` → `requests/httpClient` → API.

## Climate Prediction et acquisition météo

Climate Prediction (`dt_services/climate_prediction`) charge les modèles,
lit les observations et snapshots météo persistés, puis publie
`climate_prediction.generated`. External Data Acquisition
(`dt_data_management/data_acquisition/external_data_acquisition`) acquiert périodiquement
Open-Meteo et publie `weather_snapshot.generated` sur le topic historique.
Data Storage persiste les deux événements et Monitoring and History distribue
les données persistées.

Les services Compose `external-data-acquisition` et `climate-prediction`
fonctionnent dans des conteneurs distincts : le premier utilise l'image légère
`api`, le second l'image `climate-prediction` et
`requirements-climate-prediction.txt`. Les noms des topics, groupes de
consommateurs et payloads Kafka sont inchangés. Détails :
`dt_services/climate_prediction/README.md` et
`dt_data_management/data_acquisition/external_data_acquisition/README.md`.

## Évolutivité

- **Nouveau paramètre mesuré** : choix dans `Sensor.SensorType`, entrée dans
  `backend/shared/kernel/metrics/metric_catalog.py`, topic capteur dans la
  configuration ; côté frontend, `constants/metrics.ts`.
- **Nouvel opérateur** : `backend/shared/kernel/metrics/operator.py` et
  `dt_services/anomaly_detection_and_alerts/core/domain/condition_evaluator.py`.
- **Nouveau service métier** : dossier sous `dt_services/` ou
  `dt_data_management/data_acquisition/`, avec `README.md`, `apps.py`
  (`ModuleConfig`, abonnements dans `subscriptions()`), `composition.py`,
  `core/` et `adapters/` ; inscription dans `INSTALLED_APPS`, routes
  (`adapters/http/urls.py`) ajoutées à `backend/config/urls.py`. Pour écrire en
  base, le service publie un événement et Data Storage le persiste.
- **Réutiliser un service ailleurs** : copier le package correspondant et
  `backend/shared/kernel/` ; garder le cœur et réécrire les adaptateurs (ou garder ceux
  de Django avec `dt_data_distribution/` et `backend/shared/` si le projet hôte
  est aussi un projet Django).
- **Séparer les consommateurs** : `run_consumers --module database`, etc.,
  un processus par module si la charge le demande (voir « Cohérence »).
