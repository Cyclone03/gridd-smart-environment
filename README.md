# GRIDD — Environnement intelligent

GRIDD collecte et analyse les conditions d'un environnement intérieur. Le
projet relie les capteurs, les traitements métier, le stockage et une
application web pour consulter les mesures, les alertes, les prévisions
climatiques et les estimations énergétiques.

## Fonctionnement

```text
Capteurs GRIDD ─► Kafka capteurs ─► Ingestion et validation ─┐
                                                             │
Open-Meteo ─────► Acquisition météo ─────────────────────────┤
                                                             ▼
                                                   Kafka interne
                                                             │
                                                             ▼
                                                  Data Storage ─► PostgreSQL
                                                             │
                   ┌─────────────────────────────────────────┤
                   ▼                    ▼                    ▼
          Historique et alertes   Climate Prediction   HVAC Energy Estimation
                   └──────────────────────────┬────────────────┘
                                              ▼
                                   API REST et WebSocket
                                              ▼
                                     Interface React
```

1. **Acquisition** — les mesures des capteurs arrivent sur les topics Kafka
   configurés. Le service d'ingestion vérifie leur format, leur unité, leur
   zone, leur valeur et leur qualité. L'acquisition météo publie séparément
   des instantanés issus d'Open-Meteo.
2. **Distribution et stockage** — les événements validés passent par Kafka.
   Data Storage les vérifie, les enregistre dans PostgreSQL et publie des
   événements de persistance. Le traitement des observations est idempotent.
3. **Services métier** — l'historique agrège les mesures, le service d'alarmes
   évalue les règles configurées, Climate Prediction produit des prévisions
   intérieures, et HVAC calcule des estimations à partir des données
   disponibles.
4. **Consultation** — l'API Django expose les ressources REST. Le WebSocket
   transmet au tableau de bord les nouvelles observations, alertes, zones,
   prédictions météo et estimations persistées.

L'occupation correspond à un comptage pour l'espace **Laboratoire GRIDD**
(`gridd`), distinct des six zones climatiques. Sans observation du capteur
d'occupation, l'espace reste visible, mais sa valeur est indisponible.

Les prévisions climatiques sont expérimentales. Les estimations HVAC peuvent
être partielles : elles ne représentent pas une consommation totale mesurée.
Le chargement des scalers IA est soumis à la validation d'intégrité et à une
approbation explicite de leurs empreintes; une correspondance SHA-256 seule
n'établit pas la provenance d'un artefact.

## Organisation du dépôt

| Chemin | Responsabilité |
|---|---|
| [`ui/`](ui/README.md) | Interface React : tableau de bord, espaces, historique et alertes |
| [`backend/`](backend/README.md) | Configuration Django, API, noyau partagé, outils et images Docker |
| [`dt_data_management/`](dt_data_management/data_acquisition/README.md) | Ingestion des mesures, acquisition météo et stockage |
| [`dt_data_distribution/`](dt_data_distribution/README.md) | Bus Kafka, abonnements et contrats de distribution |
| [`dt_services/`](dt_services/README.md) | Historique, alertes, prédiction climatique et estimation HVAC |
| [`docs/`](docs/architecture.md) | Documentation d'architecture, d'installation, d'API et d'événements |
| [`docker-compose.yml`](docker-compose.yml) | Pile Docker locale complète |
| [`docker-compose.integration.yml`](docker-compose.integration.yml) | Environnement Docker d'intégration isolé |

Les services Django sont déployables comme processus distincts. Kafka transporte
les événements entre eux; PostgreSQL est la persistance métier; Redis sert à la
diffusion temps réel entre les processus Django et les connexions WebSocket.

## Démarrage Docker local

Prérequis : Docker avec Docker Compose. Le Compose racine démarre PostgreSQL,
Redis, Kafka, l'API, les consommateurs, l'acquisition météo, Climate Prediction
et l'interface web.

Avant le démarrage, préparez les deux fichiers de configuration locaux :

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

Renseignez `DB_PASSWORD` dans le `.env` racine. Dans `backend\.env`, configurez
les paramètres runtime nécessaires. Pour recevoir les données réelles GRIDD,
configurez les paramètres `KAFKA_SENSORS_*` et placez le certificat CA à
`backend\secret\gridd-kafka-ca.crt`. L'acquisition météo communique avec
Open-Meteo. Le démarrage complet ci-dessous lance cette acquisition externe :
vérifiez les destinations et l'autorisation réseau avant de l'utiliser.

Validez la configuration, puis démarrez la pile depuis la racine :

```powershell
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Le service API du Compose local exécute les migrations et `seed_gridd` au
démarrage. Cette configuration est destinée à un environnement local dédié :
ne la lancez pas contre une base existante si ces opérations n'y sont pas
autorisées. Le Compose ne génère pas de mesures simulées; sans données entrantes,
les mesures et les prédictions correspondantes restent indisponibles.

Adresses locales par défaut :

| Composant | Adresse |
|---|---|
| Interface web | <http://localhost:3000> |
| API Django | <http://localhost:8001/api/> |
| Santé de l'API | <http://localhost:8001/api/health/> |
| Administration Django | <http://localhost:8001/admin/> |
| WebSocket du tableau de bord | `ws://localhost:8001/ws/dashboard/` |
| Kafka local depuis l'hôte | `localhost:19092` |

Pour suivre les services et journaux :

```powershell
docker compose ps
docker compose logs -f api kafka-consumer external-data-acquisition climate-prediction web
```

Arrêtez les conteneurs en conservant les volumes :

```powershell
docker compose down
```

Les volumes PostgreSQL, Redis, Kafka et l'état des prédictions sont persistants.
`docker compose down -v` les supprime; ne l'utilisez que si leur effacement est
voulu.

### Démarrer un service de la pile locale

Toutes les commandes ci-dessous sont à lancer depuis la racine du dépôt, après
avoir préparé `.env` et `backend\.env`. Compose démarre automatiquement les
dépendances déclarées (`depends_on`) du service demandé.

| Service | Rôle | Commande |
|---|---|---|
| `postgres` | Base de données métier | `docker compose up -d postgres` |
| `redis` | Diffusion temps réel | `docker compose up -d redis` |
| `kafka` | Bus d'événements interne | `docker compose up -d kafka` |
| `api` | API Django, WebSocket et admin; exécute migrations et `seed_gridd` au démarrage | `docker compose up -d api` |
| `kafka-consumer` | Consommateurs ingestion, database, alarmes et autres modules | `docker compose up -d kafka-consumer` |
| `climate-prediction` | Prédictions climatiques | `docker compose up -d climate-prediction` |
| `external-data-acquisition` | Acquisition météo Open-Meteo (Internet) | `docker compose up -d external-data-acquisition` |
| `web` | Interface React | `docker compose up -d web` |

Pour reconstruire l'image d'un service après un changement de code, ajoutez
`--build` avant `-d`, par exemple `docker compose up --build -d web`. Pour
suivre ou redémarrer un service :

```powershell
docker compose ps
docker compose logs -f api
docker compose restart api
```

Le Compose racine démarre `external-data-acquisition` avec la pile complète et
peut appeler Open-Meteo. Si cette acquisition n'est pas autorisée, démarrez
uniquement les services voulus avec les commandes du tableau et omettez
`external-data-acquisition`.

### Démarrer l'environnement d'intégration isolé

L'environnement d'intégration utilise un projet Docker et des volumes distincts
de `gridd-local`. Il ne lance pas de migration ni de seed (`RUN_MIGRATIONS=false`)
et utilise la passerelle `http://127.0.0.1:18081`.

Le fichier `backend\.env` est nécessaire aux commandes Compose d'intégration.
S'il n'existe pas, créez-le une fois, puis renseignez les valeurs locales sans
versionner le fichier :

```powershell
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

Le Compose vérifie les variables `KAFKA_SENSORS_*` et le chemin du certificat
même si le profil `sensor-bridge` n'est pas activé. Renseignez donc dans ce
fichier `KAFKA_SENSORS_BOOTSTRAP_SERVERS`, `KAFKA_SENSORS_SECURITY_PROTOCOL`,
`KAFKA_SENSORS_SASL_MECHANISM`, `KAFKA_SENSORS_USERNAME`,
`KAFKA_SENSORS_PASSWORD` et `KAFKA_SENSORS_CA_CERT_PATH`. Le dernier doit
désigner le certificat CA local; les identifiants ne doivent pas apparaître
dans les commandes ni dans Git. Ces paramètres sont utilisés par le pont
lorsqu'il est activé pour lire les capteurs GRIDD.

Pour activer le pont de capteurs GRIDD, gardez ces variables correctement
configurées et vérifiez que le certificat est accessible au chemin indiqué.

Démarrage des services applicatifs, de leurs dépendances et du pont capteurs :

```powershell
docker compose --env-file backend\.env -p gridd-itest-20261205-1539 -f docker-compose.integration.yml --profile application --profile sensor-bridge up -d
```

Ajoutez `--build` avant `-d` si les images doivent être construites ou
reconstruites. La commande n'active pas le profil `open-meteo`.

Pour démarrer un service d'intégration seul, utilisez le même préfixe puis le
profil et le nom du service indiqués ici :

```powershell
docker compose --env-file backend\.env -p gridd-itest-20261205-1539 -f docker-compose.integration.yml <profils> up -d <service>
```

Remplacez `<profils>` et `<service>` par les valeurs du tableau (omettre
`<profils>` pour les services sans profil).

Le service `sensor-bridge` n'a pas de dépendances Compose déclarées et son
profil n'active pas `application`. Pour le lancer seul, démarrez d'abord
explicitement les services internes nécessaires; la commande complète ci-dessus
active les deux profils et démarre les services applicatifs avec leurs
dépendances.

| Service(s) | Profil à ajouter avant `up -d` | Dépendances `depends_on` démarrées automatiquement |
|---|---|---|
| `postgres`, `redis`, `kafka` | aucun | aucune |
| `api` | `--profile application` | PostgreSQL, Redis et Kafka |
| `gateway` | `--profile application` | API |
| `kafka-consumer` | `--profile application` | API et Kafka |
| `climate-prediction` | `--profile application` | API, consommateur et Kafka |
| `web` | `--profile application` | API |
| `sensor-bridge` | `--profile sensor-bridge` | aucune; les dépendances doivent être démarrées séparément |
| `external-data-acquisition` | `--profile application --profile open-meteo` | API et Kafka; accès Internet requis |

Exemple pour démarrer uniquement l'API d'intégration et ses dépendances :

```powershell
docker compose --env-file backend\.env -p gridd-itest-20261205-1539 -f docker-compose.integration.yml --profile application up -d api
```

Le profil `open-meteo` est facultatif : ne l'ajoutez que si l'acquisition
externe est autorisée. Pour consulter l'état et les journaux de l'intégration :

```powershell
docker compose --env-file backend\.env -p gridd-itest-20261205-1539 -f docker-compose.integration.yml ps
docker compose --env-file backend\.env -p gridd-itest-20261205-1539 -f docker-compose.integration.yml logs -f api web
```

N'utilisez pas `down -v` pour arrêter l'intégration : l'option supprime ses
volumes persistants. Gardez les deux Compose séparés; `docker-compose.yml`
correspond à `gridd-local`, tandis que `docker-compose.integration.yml` utilise
le projet `gridd-itest-20261205-1539`.

## Développement et tests

Les instructions d'installation locale, y compris les modes sans Docker et
avec Kafka, sont dans [`docs/installation.md`](docs/installation.md).

Tests backend :

```powershell
Push-Location backend
python manage.py check
python manage.py test
Pop-Location
```

Tests frontend :

```powershell
Push-Location ui
npm ci
npm run typecheck
npm test
npm run build
Pop-Location
```

Le simulateur de développement publie des observations synthétiques; il ne
représente pas une mesure de capteur réel. Consultez la documentation avant de
l'utiliser avec un broker partagé.

## Documentation

| Document | Sujet |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Composants et flux de données |
| [`docs/events.md`](docs/events.md) | Topics Kafka et formats des événements |
| [`docs/api.md`](docs/api.md) | API REST et WebSocket |
| [`docs/installation.md`](docs/installation.md) | Installation et développement local |
| [`docs/deployment.md`](docs/deployment.md) | Déploiement |
| [`docs/alarms.md`](docs/alarms.md) | Règles d'alarme |
| [`docs/charts.md`](docs/charts.md) | Graphiques et périodes d'observation |
| [`dt_services/climate_prediction/README.md`](dt_services/climate_prediction/README.md) | Modèles, artefacts et prédictions |
| [`dt_services/hvac_energy_estimation/README.md`](dt_services/hvac_energy_estimation/README.md) | Entrées et estimations HVAC |

## Sécurité

L'API et l'interface ne fournissent pas encore d'authentification. En
production, limitez leur accès par le réseau ou un proxy sécurisé. Ne versionnez
jamais les fichiers `.env`, les certificats, les identifiants Kafka ou d'autres
secrets. Toute configuration transmise au navigateur est publique.
