from django.urls import path
from rest_framework.routers import SimpleRouter

from .alarm_admin_session_controller import AlarmAdminSessionController
from .alarm_rule_controller import AlarmRuleController
from .alert_controller import AlertController

session_urlpatterns = [
    path("alarm-admin/session/", AlarmAdminSessionController.as_view(), name="alarm-admin-session"),
]

router = SimpleRouter()
router.register("alarm-rules", AlarmRuleController, basename="alarm-rule")
router.register("alerts", AlertController, basename="alert")

urlpatterns = [*session_urlpatterns, *router.urls]
