# Images GRIDD construites depuis le dépôt :
#   --target api : Django + Channels + Daphne + Kafka (image légère, par défaut)
#   --target climate-prediction : même code + TensorFlow / scikit-learn
ARG PYTHON_VERSION=3.12

# ---------- Dépendances de l'API ----------
FROM python:${PYTHON_VERSION}-slim AS deps

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt


# ---------- Dépendances de Climate Prediction ----------
FROM deps AS deps-climate-prediction

COPY backend/requirements-climate-prediction.txt ./requirements-climate-prediction.txt

RUN /opt/venv/bin/pip install -r requirements-climate-prediction.txt


# ---------- Base d'exécution commune ----------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings

RUN groupadd --system --gid 10001 gridd \
    && useradd --system --uid 10001 --gid gridd \
       --home-dir /app --shell /usr/sbin/nologin gridd

WORKDIR /app


# ---------- Image Climate Prediction ----------
FROM runtime AS climate-prediction

COPY --from=deps-climate-prediction /opt/venv /opt/venv

COPY --chown=gridd:gridd backend/ ./backend/
COPY --chown=gridd:gridd dt_services/ ./dt_services/
COPY --chown=gridd:gridd dt_data_management/ ./dt_data_management/
COPY --chown=gridd:gridd dt_data_distribution/ ./dt_data_distribution/

WORKDIR /app/backend
ENV PYTHONPATH=/app

# État persistant (registre des publications, battement de cœur) : volume.
# Pas de GPU : évite la recherche des pilotes CUDA et les messages
# d'initialisation de TensorFlow à chaque cycle (les erreurs restent affichées).
ENV CUDA_VISIBLE_DEVICES=-1 \
    TF_CPP_MIN_LOG_LEVEL=2

ENV AI_STATE_DIR=/var/lib/ai-predictions \
    AI_PREDICTION_LEDGER_PATH=/var/lib/ai-predictions/predictions.sqlite3 \
    AI_PREDICTION_HEARTBEAT_PATH=/var/lib/ai-predictions/heartbeat \
    AI_ARTIFACT_MANIFEST_PATH=/app/dt_services/climate_prediction/artifacts/manifest.json \
    AI_ISOLATED_ENVIRONMENT=true

RUN mkdir -p /var/lib/ai-predictions \
    && chown -R gridd:gridd /var/lib/ai-predictions

USER gridd

VOLUME ["/var/lib/ai-predictions"]

HEALTHCHECK --interval=60s \
    --timeout=20s \
    --start-period=300s \
    --retries=3 \
    CMD ["python", "manage.py", "ai_prediction_healthcheck"]

ENTRYPOINT ["/app/backend/docker/entrypoint.sh"]

CMD ["python", "manage.py", "run_ai_predictions"]


# ---------- Image API (cible par défaut : dernière étape) ----------
FROM runtime AS api

COPY --from=deps /opt/venv /opt/venv

COPY --chown=gridd:gridd backend/ ./backend/
COPY --chown=gridd:gridd dt_services/ ./dt_services/
COPY --chown=gridd:gridd dt_data_management/ ./dt_data_management/
COPY --chown=gridd:gridd dt_data_distribution/ ./dt_data_distribution/

WORKDIR /app/backend
ENV PYTHONPATH=/app

# Collecte des fichiers statiques
RUN DJANGO_SECRET_KEY=collectstatic-only \
    DEBUG=false \
    python manage.py collectstatic --noinput \
    && mkdir -p /app/backend/staticfiles \
    && chown -R gridd:gridd /app/backend/staticfiles

USER gridd

EXPOSE 8000

HEALTHCHECK --interval=30s \
    --timeout=5s \
    --start-period=40s \
    --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health/', timeout=3).status == 200 else 1)"

ENTRYPOINT ["/app/backend/docker/entrypoint.sh"]

CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "--proxy-headers", "config.asgi:application"]
