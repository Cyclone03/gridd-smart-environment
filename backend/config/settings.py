"""Configuration Django de l'API GRIDD.

Toute la configuration propre à un environnement provient des variables
d'environnement (voir ``.env.example``). Un fichier ``.env`` placé à la racine
de ``backend`` est chargé en développement ; en conteneur, les variables sont
fournies par Docker Compose ou l'orchestrateur.
"""

import json
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} doit être un entier.") from exc


def env_float(name, default):
    try:
        return float(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} doit être un nombre.") from exc


DEBUG = env_bool("DEBUG", False)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY est obligatoire lorsque DEBUG=false."
        )
    SECRET_KEY = "dev-only-secret-key"

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "127.0.0.1,localhost")


INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "channels",
    # Services, acquisition, stockage et infrastructure de distribution.
    "dt_data_distribution.apps.DataDistributionConfig",
    "dt_data_management.data_storage.apps.DataStorageConfig",
    "dt_data_management.data_acquisition.gridd_data_acquisition.apps.GriddDataAcquisitionConfig",
    "dt_services.anomaly_detection_and_alerts.apps.AnomalyDetectionAndAlertsConfig",
    "dt_services.monitoring_and_history.observations.apps.ObservationsConfig",
    "dt_services.monitoring_and_history.history.apps.HistoryConfig",
    "dt_services.monitoring_and_history.realtime.apps.RealtimeConfig",
    "dt_services.hvac_energy_estimation.apps.HVACEnergyEstimationConfig",
    "support.health.apps.HealthConfig",
    "tools.simulator.apps.SimulatorConfig",
    "dt_services.climate_prediction.apps.ClimatePredictionConfig",
    "dt_data_management.data_acquisition.external_data_acquisition.apps.ExternalDataAcquisitionConfig",
]

TEST_RUNNER = "config.test_runner.LayeredDiscoverRunner"

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


ROOT_URLCONF = "config.urls"

# Le backend ne sert plus l'interface : seuls l'admin Django et l'API
# navigable utilisent des gabarits (fournis par les applications).
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


if os.getenv("DB_ENGINE", "sqlite").lower() == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "gridd"),
            "USER": os.getenv("DB_USER", "gridd"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5433"),
            "CONN_MAX_AGE": env_int("DB_CONN_MAX_AGE", 60),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.getenv("SQLITE_PATH", str(BASE_DIR / "db.sqlite3")),
            # API et run_consumers sont deux processus sur le même fichier : en
            # mode WAL, les lectures (tableau de bord) n'attendent plus la fin
            # des écritures par lots du module Database (instantané > 15 s).
            "OPTIONS": {
                "timeout": env_int("SQLITE_TIMEOUT_SECONDS", 20),
                "transaction_mode": "IMMEDIATE",
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
            },
        }
    }


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]


LANGUAGE_CODE = "fr-ca"
TIME_ZONE = os.getenv("TIME_ZONE", "America/Toronto")
USE_I18N = True
USE_TZ = True


STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Accès depuis le frontend (déployé séparément)
# ---------------------------------------------------------------------------

# Origines autorisées à appeler l'API depuis un navigateur, par exemple
# « https://gridd.example.org,http://localhost:5173 ».
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True

# Origines acceptées pour les WebSocket : hôtes de l'API + origines CORS.
WEBSOCKET_ALLOWED_ORIGINS = ALLOWED_HOSTS + CORS_ALLOWED_ORIGINS
if DEBUG:
    WEBSOCKET_ALLOWED_ORIGINS += ["localhost", "127.0.0.1", "[::1]"]

# Origines dont les requêtes d'écriture (POST, PATCH, DELETE) sont acceptées
# par la protection CSRF : celles de CSRF_TRUSTED_ORIGINS (ex. l'admin Django
# derrière HTTPS, « https://api.example.org ») et celles du frontend, déjà
# autorisées dans CORS_ALLOWED_ORIGINS. Sans ces dernières, la connexion à
# l'administration depuis l'interface est refusée (403 « Origin checking failed »).
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(env_list("CSRF_TRUSTED_ORIGINS") + CORS_ALLOWED_ORIGINS))
# Refus CSRF sur /api/ : réponse JSON lisible par le frontend.
CSRF_FAILURE_VIEW = "config.views.csrf_failure"

if env_bool("USE_X_FORWARDED_PROTO", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if not DEBUG:
    SESSION_COOKIE_SECURE = env_bool("SECURE_COOKIES", True)
    CSRF_COOKIE_SECURE = env_bool("SECURE_COOKIES", True)
    if SESSION_COOKIE_SECURE:
        SESSION_COOKIE_SAMESITE = "None"
    if CSRF_COOKIE_SECURE:
        CSRF_COOKIE_SAMESITE = "None"
    SECURE_CONTENT_TYPE_NOSNIFF = True


# ---------------------------------------------------------------------------
# Django Channels
# ---------------------------------------------------------------------------

REDIS_URL = os.getenv("REDIS_URL", "")

if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [
                    {
                        "address": REDIS_URL,
                        # DOIT rester supérieur à l'attente bloquante de
                        # channels_redis (BZPOPMIN de 5 s) : à 5 s, chaque attente
                        # sans message expirait (« Timeout reading from … »).
                        # La réactivité des WebSocket vient des délais applicatifs
                        # (5 s) de BroadcastWebSocket et RealtimeBroadcaster.
                        "socket_timeout": max(env_int("REDIS_SOCKET_TIMEOUT_SECONDS", 15), 10),
                        "socket_connect_timeout": 5,
                        "socket_keepalive": True,
                        # Vérifie une connexion restée inactive avant de la réutiliser.
                        "health_check_interval": 30,
                    }
                ],
                # Messages en attente par connexion avant rejet (défaut : 100).
                "capacity": env_int("CHANNEL_CAPACITY", 500),
                # Une connexion non renouvelée (ping toutes les 25 s) quitte ses
                # groupes après ce délai, au lieu de 24 h par défaut : les
                # connexions mortes après un redémarrage ne s'accumulent plus.
                "group_expiry": env_int("CHANNEL_GROUP_EXPIRY_SECONDS", 120),
            },
        },
    }
else:
    # Sans Redis, le temps réel ne fonctionne qu'à l'intérieur d'un même
    # processus : le consumer Kafka ou le simulateur ne pourront pas notifier
    # le serveur web. Réservé aux tests et au développement isolé.
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


# ---------------------------------------------------------------------------
# API REST
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    # Pas d'authentification pour le moment : l'API est ouverte en lecture
    # et en écriture (à protéger par le réseau ou un proxy en production).
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": (
        [
            "rest_framework.renderers.JSONRenderer",
            "rest_framework.renderers.BrowsableAPIRenderer",
        ]
        if DEBUG
        else ["rest_framework.renderers.JSONRenderer"]
    ),
    "EXCEPTION_HANDLER": "shared.http.api_exception_handler.api_exception_handler",
}


# ---------------------------------------------------------------------------
# Périodes d'analyse historique
# ---------------------------------------------------------------------------

# Étendue maximale d'une requête sur une période (start/end).
HISTORY_MAX_RANGE_DAYS = env_int("HISTORY_MAX_RANGE_DAYS", 31)
# Nombre de points visé lorsque la granularité est choisie automatiquement.
HISTORY_TARGET_POINTS = env_int("HISTORY_TARGET_POINTS", 400)
# Nombre maximal de points lorsqu'une granularité explicite est demandée.
HISTORY_MAX_POINTS = env_int("HISTORY_MAX_POINTS", 3000)


# ---------------------------------------------------------------------------
# Temps réel (/ws/dashboard/)
# ---------------------------------------------------------------------------

# Historique des alertes résolues poussé avec les alertes actives.
REALTIME_ALERT_HISTORY_DAYS = env_int("REALTIME_ALERT_HISTORY_DAYS", 7)
REALTIME_ALERT_HISTORY_LIMIT = env_int("REALTIME_ALERT_HISTORY_LIMIT", 50)


# ---------------------------------------------------------------------------
# Bus d'événements (Kafka)
# ---------------------------------------------------------------------------

# kafka : production — chaque module consomme ses topics (manage.py run_consumers).
# memory : bus synchrone dans le processus — tests et développement sans Kafka.
EVENT_BUS = os.getenv("EVENT_BUS", "memory").strip().lower()


def kafka_connection(prefix, fallback=None):
    """Paramètres d'une connexion Kafka ; une variable absente ou vide reprend ``fallback``."""

    def value(name, default=""):
        fallback_value = fallback[name] if fallback else default
        return os.getenv(f"{prefix}{name.upper()}") or fallback_value

    return {
        "bootstrap_servers": value("bootstrap_servers", "localhost:9092"),
        "security_protocol": value("security_protocol", "PLAINTEXT"),
        "sasl_mechanism": value("sasl_mechanism", "SCRAM-SHA-256"),
        "username": value("username"),
        "password": value("password"),
        "ca_cert_path": value("ca_cert_path"),
    }


# « main » : bus interne des services. « sensors » : topics des capteurs
# (par défaut le même cluster ; KAFKA_SENSORS_* pour lire le Kafka GRIDD).
_KAFKA_MAIN = kafka_connection("KAFKA_")
KAFKA_CONNECTIONS = {
    "main": _KAFKA_MAIN,
    "sensors": kafka_connection("KAFKA_SENSORS_", fallback=_KAFKA_MAIN),
}

# Topics capteurs (entrée du système) : topic → type de mesure.
KAFKA_SENSOR_TOPICS = {
    os.getenv("KAFKA_TOPIC_TEMPERATURE", "gridd.obs.environmental.temperature"): "temperature",
    os.getenv("KAFKA_TOPIC_HUMIDITY", "gridd.obs.environmental.humidity"): "humidity",
    os.getenv("KAFKA_TOPIC_CO2", "gridd.obs.environmental.co2"): "co2",
    os.getenv("KAFKA_TOPIC_SOUND", "gridd.obs.acoustic.sound_level"): "sound_level",
    os.getenv("KAFKA_TOPIC_OCCUPANCY", "gridd.obs.occupancy.count"): "occupancy",
}

# Nœuds GRIDD qui n'annoncent pas leur zone dans leurs messages : correspondance
# explicite « nœud=zone », séparée par des virgules (ex. node01=open-workspace).
# Sans zone connue, la mesure est rejetée (jamais d'« espace » nommé d'après un nœud).
# Par défaut, la caméra d'occupation (qui n'envoie aucune zone) couvre le
# laboratoire entier : zone « gridd », créée par seed_gridd. Surchargeable.
GRIDD_NODE_ZONES = {
    "occupancy-camera": "gridd",
    **{
        node.strip(): zone.strip()
        for node, _, zone in (item.partition("=") for item in env_list("GRIDD_NODE_ZONES"))
        if node.strip() and zone.strip()
    },
}
GRIDD_SENSOR_BRIDGE_ALLOWED_ZONES = env_list("GRIDD_SENSOR_BRIDGE_ALLOWED_ZONES")
SENSOR_BRIDGE_STATE_PATH = os.getenv(
    "SENSOR_BRIDGE_STATE_PATH", "/var/lib/gridd-sensor-bridge/offsets.sqlite3"
)
SENSOR_BRIDGE_HEARTBEAT_PATH = os.getenv(
    "SENSOR_BRIDGE_HEARTBEAT_PATH", "/tmp/gridd-sensor-bridge.heartbeat"
)

# Topics de sortie des modules (voir docs/events.md).
KAFKA_TOPICS = {
    "ingestion_observations": os.getenv("KAFKA_TOPIC_INGESTION_OBSERVATIONS", "gridd.backend.ingestion.observations"),
    "alarms_events": os.getenv("KAFKA_TOPIC_ALARMS_EVENTS", "gridd.backend.alarms.events"),
    "alarms_commands": os.getenv("KAFKA_TOPIC_ALARMS_COMMANDS", "gridd.backend.alarms.commands"),
    "database_events": os.getenv("KAFKA_TOPIC_DATABASE_EVENTS", "gridd.backend.database.events"),
    "database_replies": os.getenv("KAFKA_TOPIC_DATABASE_REPLIES", "gridd.backend.database.replies"),
    "ai_prediction_events": os.getenv(
        "KAFKA_TOPIC_AI_PREDICTIONS", "gridd.backend.ai_prediction.events"
    ),
    "hvac_energy_estimates": os.getenv(
        "KAFKA_TOPIC_HVAC_ENERGY_ESTIMATES", "gridd.backend.energy.events"
    ),
}

# Topics que le module Database persiste (vide = topics de sortie des modules métier).
DATABASE_SUBSCRIBED_TOPICS = env_list("DATABASE_SUBSCRIBED_TOPICS") or [
    KAFKA_TOPICS["ingestion_observations"],
    KAFKA_TOPICS["alarms_events"],
    KAFKA_TOPICS["alarms_commands"],
    KAFKA_TOPICS["ai_prediction_events"],
    KAFKA_TOPICS["hvac_energy_estimates"],
]

try:
    HVAC_PARAMETERS_BY_ZONE = json.loads(os.getenv("HVAC_PARAMETERS_BY_ZONE", "{}"))
except json.JSONDecodeError as exc:
    raise ImproperlyConfigured("HVAC_PARAMETERS_BY_ZONE doit être un objet JSON valide.") from exc
if not isinstance(HVAC_PARAMETERS_BY_ZONE, dict) or any(
    not isinstance(zone, str) or not isinstance(parameters, dict)
    for zone, parameters in HVAC_PARAMETERS_BY_ZONE.items()
):
    raise ImproperlyConfigured("HVAC_PARAMETERS_BY_ZONE doit associer chaque zone à un objet JSON.")

# Consumer group de chaque module : « <préfixe>.<module> ».
KAFKA_CONSUMER_GROUP_PREFIX = os.getenv("KAFKA_CONSUMER_GROUP_PREFIX", "gridd-backend")
# Attente de la réponse à une commande (création de règle, connexion…).
KAFKA_COMMAND_TIMEOUT_SECONDS = env_float("KAFKA_COMMAND_TIMEOUT_SECONDS", 10)
KAFKA_PUBLISH_TIMEOUT_SECONDS = env_float("KAFKA_PUBLISH_TIMEOUT_SECONDS", 10)
# Erreur transitoire pendant le traitement d'un message : nouvelles tentatives.
KAFKA_MAX_ATTEMPTS = env_int("KAFKA_MAX_ATTEMPTS", 5)
KAFKA_RETRY_DELAY_SECONDS = env_float("KAFKA_RETRY_DELAY_SECONDS", 2)
# Messages traités par lot (un seul aller-retour broker pour confirmer les
# publications et valider les offsets du lot).
KAFKA_BATCH_SIZE = env_int("KAFKA_BATCH_SIZE", 500)
# Messages préchargés par partition : petit pour que les partitions à jour ne
# restent pas derrière une partition en rattrapage (librdkafka : 100 000).
KAFKA_PREFETCH_MESSAGES = env_int("KAFKA_PREFETCH_MESSAGES", 1000)
# Un module dont la boucle n'avance plus depuis ce délai arrête le processus
# (redémarré par Docker) au lieu de rester bloqué sans rien traiter.
KAFKA_CONSUMER_STALL_SECONDS = env_float("KAFKA_CONSUMER_STALL_SECONDS", 300)
# Fichier mis à jour tant que tous les modules avancent (healthcheck Docker).
KAFKA_CONSUMER_HEARTBEAT_FILE = os.environ.get("KAFKA_CONSUMER_HEARTBEAT_FILE", "/tmp/gridd-consumers.heartbeat")
# /api/health/ : au-delà, « data.stale » et statut « degraded ».
HEALTH_MAX_DATA_AGE_SECONDS = env_int("HEALTH_MAX_DATA_AGE_SECONDS", 600)
# Création des topics internes manquants au démarrage de run_consumers.
KAFKA_AUTO_CREATE_TOPICS = env_bool("KAFKA_AUTO_CREATE_TOPICS", True)
KAFKA_TOPIC_PARTITIONS = env_int("KAFKA_TOPIC_PARTITIONS", 3)
KAFKA_TOPIC_REPLICATION_FACTOR = env_int("KAFKA_TOPIC_REPLICATION_FACTOR", 1)


# ---------------------------------------------------------------------------
# Climate Prediction and External Data Acquisition settings.
# ---------------------------------------------------------------------------


def env_optional_float(name):
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} doit être un nombre.") from exc


AI_STATE_DIR = Path(os.getenv("AI_STATE_DIR") or Path.home() / ".gridd-ai-prediction")
AI_ARTIFACT_MANIFEST_PATH = os.getenv("AI_ARTIFACT_MANIFEST_PATH") or str(
    BASE_DIR.parent / "dt_services" / "climate_prediction" / "artifacts" / "manifest.json"
)
# Empreintes SHA-256 des scalers (pickles) approuvées par l'équipe : rien n'est
# chargé sans approbation explicite (voir dt_services/climate_prediction/README.md).
AI_APPROVED_SCALER_SHA256 = os.getenv("AI_APPROVED_SCALER_SHA256", "")
# Confirmation que le chargement des artefacts se fait dans un conteneur isolé.
AI_ISOLATED_ENVIRONMENT = env_bool("AI_ISOLATED_ENVIRONMENT", False)
AI_PREDICTION_LEDGER_PATH = os.getenv("AI_PREDICTION_LEDGER_PATH") or str(AI_STATE_DIR / "predictions.sqlite3")
AI_PREDICTION_HEARTBEAT_PATH = os.getenv("AI_PREDICTION_HEARTBEAT_PATH") or str(AI_STATE_DIR / "heartbeat")
# Compatibilité : les déploiements existants peuvent encore définir ce nom.
AI_WEATHER_REFRESH_INTERVAL_SECONDS = env_int("AI_WEATHER_REFRESH_INTERVAL_SECONDS", 300)
OPEN_METEO_REFRESH_INTERVAL_SECONDS = env_int(
    "OPEN_METEO_REFRESH_INTERVAL_SECONDS",
    AI_WEATHER_REFRESH_INTERVAL_SECONDS,
)
OPEN_METEO_HTTP_TIMEOUT_SECONDS = env_float(
    "OPEN_METEO_HTTP_TIMEOUT_SECONDS",
    env_float("AI_HTTP_TIMEOUT_SECONDS", env_float("HTTP_TIMEOUT_SECONDS", 10)),
)
AI_PREDICTION_HEARTBEAT_INTERVAL_SECONDS = env_float("AI_PREDICTION_HEARTBEAT_INTERVAL_SECONDS", 30)
AI_PREDICTION_HEARTBEAT_MAX_AGE_SECONDS = env_float("AI_PREDICTION_HEARTBEAT_MAX_AGE_SECONDS", 180)
# Source des mesures intérieures : « database » (lecture directe) ou « api » (REST).
AI_OBSERVATION_SOURCE = os.getenv("AI_OBSERVATION_SOURCE", "database").strip().lower()
GRIDD_API_BASE_URL = os.getenv("GRIDD_API_BASE_URL", "http://localhost:8000").rstrip("/")
AI_HTTP_TIMEOUT_SECONDS = env_float("AI_HTTP_TIMEOUT_SECONDS", env_float("HTTP_TIMEOUT_SECONDS", 10))
OPEN_METEO_LATITUDE = env_optional_float("OPEN_METEO_LATITUDE")
OPEN_METEO_LONGITUDE = env_optional_float("OPEN_METEO_LONGITUDE")


# ---------------------------------------------------------------------------
# Journalisation (sortie standard, exploitée par Docker)
# ---------------------------------------------------------------------------

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "modules": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "shared": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        # Requêtes de robots avec un en-tête Host inconnu (IP publique, autre
        # domaine) : Django répond 400, la ligne d'accès de Daphne suffit ; sans
        # ceci, chaque requête produit une trace de pile complète en ERROR.
        "django.security.DisallowedHost": {"handlers": [], "level": "CRITICAL", "propagate": False},
        # Module IA : avertissement « tf.function retracing » attendu (un modèle
        # différent par zone), sans conséquence.
        "tensorflow": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        # « N of M channels over capacity » est journalisé en INFO à chaque envoi.
        "channels_redis": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
