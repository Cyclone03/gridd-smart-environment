from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from dt_data_management.data_storage.models import AlarmRule, Alert, Zone
from dt_data_distribution.messaging import CommandTimeout
from dt_data_distribution.messaging.command_gateway import CommandGateway


class AlarmRulesApiTests(TestCase):
    url = "/api/alarm-rules/"

    def setUp(self):
        self.zone = Zone.objects.create(name="Salle de réunion", code="meeting-room")
        self.anonymous = APIClient()
        self.admin = get_user_model().objects.create_user(
            username="admin", password="safe-test-password", is_staff=True
        )
        self.client_manager = APIClient()
        self.client_manager.force_authenticate(user=self.admin)

    def payload(self, **overrides):
        data = {
            "name": "Température élevée",
            "description": "Climatisation à vérifier",
            "zone": "meeting-room",
            "metric": "temperature",
            "operator": "outside_range",
            "threshold": 18,
            "threshold_high": 28,
            "severity": "warning",
            "enabled": True,
            "min_duration_seconds": 300,
            "hysteresis": 0,
        }
        data.update(overrides)
        return data

    def test_read_is_public(self):
        AlarmRule.objects.create(name="R", metric="humidity", operator="lt", threshold=40)
        response = self.anonymous.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["unit"], "%")
        self.assertEqual(response.json()[0]["condition_label"], "< 40 %")
        self.assertEqual(self.anonymous.get(self.url + "metadata/").status_code, 200)

    def test_metadata_exposes_only_configured_metrics_operators_and_thresholds(self):
        response = self.anonymous.get(self.url + "metadata/")
        self.assertEqual(response.status_code, 200)
        metadata = response.json()
        self.assertEqual(
            [(item["key"], item["min"], item["max"], item["operators"]) for item in metadata["metrics"]],
            [
                ("temperature", 15, 30, ["outside_range"]),
                ("humidity", 30, 60, ["outside_range"]),
                ("occupancy", 0, 46, ["outside_range"]),
            ],
        )
        self.assertEqual([item["key"] for item in metadata["operators"]], ["outside_range"])

    def test_range_endpoints_are_inclusive_with_at_least_one_unit_between(self):
        cases = [
            ("temperature", 15, 16),
            ("temperature", 29, 30),
            ("humidity", 30, 31),
            ("humidity", 59, 60),
            ("occupancy", 0, 1),
            ("occupancy", 45, 46),
        ]
        for index, (metric, threshold, threshold_high) in enumerate(cases):
            with self.subTest(metric=metric, threshold=threshold, threshold_high=threshold_high):
                zone_code = f"range-zone-{index}"
                Zone.objects.create(name=zone_code, code=zone_code)
                response = self.client_manager.post(
                    self.url,
                    self.payload(
                        name=f"{metric}-{threshold}-{threshold_high}",
                        zone=zone_code,
                        metric=metric,
                        threshold=threshold,
                        threshold_high=threshold_high,
                    ),
                    format="json",
                )
                self.assertEqual(response.status_code, 201, response.content)

    def test_writes_reject_anonymous_and_non_admin_users(self):
        response = self.anonymous.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 403)

        regular_user = get_user_model().objects.create_user(username="viewer", password="safe-test-password")
        self.anonymous.force_authenticate(user=regular_user)
        response = self.anonymous.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 403)
        rule = AlarmRule.objects.create(name="Existante", metric="temperature", operator="gt", threshold=25)
        self.assertEqual(
            self.anonymous.patch(f"{self.url}{rule.pk}/", {"threshold": 26}, format="json").status_code,
            403,
        )
        self.assertEqual(self.anonymous.delete(f"{self.url}{rule.pk}/").status_code, 403)

    def test_session_writes_require_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)
        denied = client.post(self.url, self.payload(), format="json")
        self.assertEqual(denied.status_code, 403)

        client.get("/api/alarm-admin/session/")
        csrf_token = client.cookies["csrftoken"].value
        allowed = client.post(
            self.url,
            self.payload(),
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(allowed.status_code, 201, allowed.content)

    def test_admin_session_login_and_logout(self):
        client = APIClient(enforce_csrf_checks=True)
        status = client.get("/api/alarm-admin/session/")
        self.assertEqual(status.status_code, 200)
        self.assertFalse(status.json()["is_admin"])
        csrf_token = client.cookies["csrftoken"].value

        rejected = client.post(
            "/api/alarm-admin/session/",
            {"username": "viewer", "password": "safe-test-password"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(rejected.status_code, 403)

        accepted = client.post(
            "/api/alarm-admin/session/",
            {"username": "admin", "password": "safe-test-password"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(accepted.status_code, 200, accepted.content)
        self.assertTrue(accepted.json()["is_admin"])
        self.assertEqual(client.get("/api/alarm-admin/session/").json()["username"], "admin")
        csrf_token = client.cookies["csrftoken"].value
        self.assertEqual(client.delete("/api/alarm-admin/session/", HTTP_X_CSRFTOKEN=csrf_token).status_code, 204)

    @override_settings(ALLOWED_HOSTS=["api.example.org"], CSRF_TRUSTED_ORIGINS=["https://gridd.example.org"])
    def test_admin_login_from_frontend_on_another_subdomain_uses_token_from_body(self):
        # Le frontend (gridd.example.org) ne peut pas lire le cookie csrftoken de
        # l'API (api.example.org) : il utilise le jeton renvoyé dans le corps.
        client = APIClient(enforce_csrf_checks=True, HTTP_HOST="api.example.org")
        headers = {"HTTP_ORIGIN": "https://gridd.example.org", "secure": True}
        token = client.get("/api/csrf/", secure=True).json()["csrf_token"]
        self.assertTrue(client.get("/api/alarm-admin/session/", secure=True).json()["csrf_token"])

        accepted = client.post(
            "/api/alarm-admin/session/",
            {"username": "admin", "password": "safe-test-password"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
            HTTP_REFERER="https://gridd.example.org/alarms/rules",
            **headers,
        )
        self.assertEqual(accepted.status_code, 200, accepted.content)
        rotated = accepted.json()["csrf_token"]  # login() renouvelle le jeton

        created = client.post(
            self.url, self.payload(), format="json", HTTP_X_CSRFTOKEN=rotated,
            HTTP_REFERER="https://gridd.example.org/alarms/rules/new", **headers,
        )
        self.assertEqual(created.status_code, 201, created.content)

    @override_settings(CSRF_TRUSTED_ORIGINS=[])
    def test_csrf_refusal_is_explicit_json(self):
        client = APIClient(enforce_csrf_checks=True)
        token = client.get("/api/csrf/").json()["csrf_token"]
        refused = client.post(
            "/api/alarm-admin/session/",
            {"username": "admin", "password": "safe-test-password"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
            HTTP_ORIGIN="https://inconnu.example.org",
        )
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(refused.json()["code"], "csrf_failed")
        self.assertIn("Origin checking failed", refused.json()["detail"])

    def test_manager_full_lifecycle(self):
        response = self.client_manager.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.content)
        rule = response.json()
        self.assertEqual(rule["zone"], "meeting-room")
        self.assertEqual(rule["zone_name"], "Salle de réunion")
        self.assertEqual(rule["unit"], "°C")
        self.assertEqual(rule["threshold"], 18)
        self.assertEqual(rule["threshold_high"], 28)
        self.assertEqual(rule["operator"], "outside_range")
        self.assertEqual(rule["hysteresis"], 0)

        detail = f"{self.url}{rule['id']}/"
        self.assertEqual(self.anonymous.get(detail).json()["name"], "Température élevée")

        patched = self.client_manager.patch(detail, {"threshold": 20, "threshold_high": 22}, format="json")
        self.assertEqual(patched.status_code, 200, patched.content)
        self.assertEqual(patched.json()["condition_label"], "hors de [20 ; 22] °C")

        disabled = self.client_manager.patch(detail, {"enabled": False}, format="json")
        self.assertFalse(disabled.json()["enabled"])

        self.assertEqual(self.client_manager.delete(detail).status_code, 204)
        self.assertFalse(AlarmRule.objects.exists())

    def test_zone_is_required_and_only_one_range_per_metric_and_zone(self):
        missing_zone = self.client_manager.post(self.url, self.payload(zone=None), format="json")
        self.assertEqual(missing_zone.status_code, 400)
        self.assertIn("zone", missing_zone.json()["errors"])

        first = self.client_manager.post(self.url, self.payload(), format="json")
        self.assertEqual(first.status_code, 201, first.content)
        duplicate = self.client_manager.post(self.url, self.payload(name="Doublon"), format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("metric", duplicate.json()["errors"])

        other_zone = Zone.objects.create(name="Laboratoire GRIDD", code="gridd")
        other_space = self.client_manager.post(
            self.url,
            self.payload(name="Autre espace", zone=other_zone.code),
            format="json",
        )
        self.assertEqual(other_space.status_code, 201, other_space.content)

        names = lambda query: sorted(item["name"] for item in self.anonymous.get(self.url + query).json())  # noqa: E731
        self.assertEqual(names("?zone=all"), [])
        self.assertEqual(names("?metric=temperature"), ["Autre espace", "Température élevée"])
        self.assertEqual(names("?zone=meeting-room"), ["Température élevée"])

    def test_validation(self):
        cases = [
            (self.payload(name="  "), "name"),
            (self.payload(metric="pression"), "metric"),
            (self.payload(metric="co2"), "metric"),
            (self.payload(metric="sound_level"), "metric"),
            (self.payload(operator="eq"), "operator"),
            (self.payload(operator="gte"), "operator"),
            (self.payload(operator="lte"), "operator"),
            (self.payload(operator="gt"), "operator"),
            (self.payload(threshold_high=None), "threshold_high"),
            (self.payload(threshold=28, threshold_high=28.9), "threshold_high"),
            (self.payload(threshold=500), "threshold"),
            (self.payload(threshold=14.9), "threshold"),
            (self.payload(threshold=30.1), "threshold"),
            (self.payload(metric="humidity", threshold=29.9), "threshold"),
            (self.payload(metric="humidity", threshold=60.1), "threshold"),
            (self.payload(metric="occupancy", threshold=-1), "threshold"),
            (self.payload(metric="occupancy", threshold=47), "threshold"),
            (self.payload(hysteresis=0.1), "hysteresis"),
            (self.payload(metric="occupancy", threshold=12.5), "threshold"),
            (self.payload(metric="occupancy", threshold=12, threshold_high=12.5), "threshold_high"),
            (self.payload(min_duration_seconds=-5), "min_duration_seconds"),
            (self.payload(zone="inconnue"), "zone"),
            (self.payload(severity="urgent"), "severity"),
        ]
        for data, field in cases:
            with self.subTest(field=field, data=data):
                response = self.client_manager.post(self.url, data, format="json")
                self.assertEqual(response.status_code, 400)
                body = response.json()
                self.assertEqual(body["detail"], "Certaines données sont invalides.")
                self.assertIn(field, body["errors"])
        self.assertFalse(AlarmRule.objects.exists())

    def test_disabling_and_deleting_close_active_alerts(self):
        rule = AlarmRule.objects.create(
            name="R",
            zone=self.zone,
            metric="temperature",
            operator="outside_range",
            threshold=20,
            threshold_high=25,
        )
        alert = Alert.objects.create(zone=self.zone, rule=rule, code=rule.alert_code, message="m", severity="warning")
        listing = self.anonymous.get(self.url).json()
        self.assertEqual(listing[0]["active_alerts"], 1)

        response = self.client_manager.patch(f"{self.url}{rule.id}/", {"enabled": False}, format="json")
        self.assertEqual(response.json()["active_alerts"], 0)
        alert.refresh_from_db()
        self.assertEqual((alert.active, alert.resolution), (False, Alert.Resolution.RULE_DISABLED))

        other = Alert.objects.create(zone=self.zone, rule=rule, code=rule.alert_code, message="m", severity="warning")
        self.client_manager.delete(f"{self.url}{rule.id}/")
        other.refresh_from_db()
        self.assertEqual((other.active, other.resolution, other.rule), (False, Alert.Resolution.RULE_DELETED, None))

    def test_put_is_not_exposed(self):
        rule = AlarmRule.objects.create(name="R", metric="temperature", operator="gt", threshold=25)
        response = self.client_manager.put(f"{self.url}{rule.id}/", self.payload(), format="json")
        self.assertEqual(response.status_code, 405)

    def test_unknown_rule_is_404(self):
        self.assertEqual(self.anonymous.get(f"{self.url}999/").status_code, 404)
        self.assertEqual(self.client_manager.patch(f"{self.url}999/", {"enabled": False}, format="json").status_code, 404)

    def test_persistence_unavailable_returns_503(self):
        with (
            patch.object(CommandGateway, "send", side_effect=CommandTimeout("pas de réponse")),
            self.assertLogs("shared.http.api_exception_handler", level="WARNING") as logs,
        ):
            response = self.client_manager.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("detail", response.json())
        # La cause réelle n'est pas renvoyée au client mais doit figurer dans les journaux.
        self.assertIn("CommandTimeout : pas de réponse", logs.output[0])
