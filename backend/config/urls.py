"""Routage HTTP : point d'entrée unique qui assemble les routes des services.

Chaque application expose ses propres routes ; aucune route métier n'est
définie ici. L'interface distincte est dans ``ui``.
"""

from django.contrib import admin
from django.urls import include, path
from .views import csrf_token

urlpatterns = [
    # Même vue sous /api/ : relayée par le proxy Vite et les reverse proxys qui ne transmettent que /api.
    path("api/csrf/", csrf_token, name="api-csrf-token"),
    path("admin/", admin.site.urls),
    path("api/", include("support.health.adapters.http.urls")),
    path("api/", include("dt_services.monitoring_and_history.history.adapters.http.urls")),
    path("api/", include("dt_services.monitoring_and_history.observations.adapters.http.urls")),
    path("api/", include("dt_services.anomaly_detection_and_alerts.adapters.http.urls")),
]
