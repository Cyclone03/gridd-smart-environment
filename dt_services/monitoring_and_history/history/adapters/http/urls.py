from django.urls import path

from .hvac_energy_history_controller import HVACEnergyHistoryController
from .zone_history_controller import ZoneHistoryController

urlpatterns = [
    path("zones/<slug:zone_code>/history/", ZoneHistoryController.as_view(), name="zone-history"),
    path(
        "zones/<slug:zone_code>/hvac-energy-history/",
        HVACEnergyHistoryController.as_view(),
        name="zone-hvac-energy-history",
    ),
]
