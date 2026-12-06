from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from dt_services.anomaly_detection_and_alerts.adapters.persistence.alarm_rule_repository import AlarmRuleRepository
from dt_services.anomaly_detection_and_alerts.adapters.persistence.rule_state_repository import RuleStateRepository
from dt_services.anomaly_detection_and_alerts.adapters.persistence.rule_state_store import RuleStateStore
from dt_services.anomaly_detection_and_alerts.core.domain.alarm_state_machine import AlarmStateMachine
from dt_services.anomaly_detection_and_alerts.core.domain.alert_message_builder import AlertMessageBuilder
from dt_services.anomaly_detection_and_alerts.core.domain.condition_evaluator import ConditionEvaluator
from dt_services.anomaly_detection_and_alerts.core.services.rule_evaluation_service import RuleEvaluationService
from dt_data_management.data_storage.models import AlarmRule, Zone
from shared.caching.local_cache import LocalCache


class RecordingProducer:
    """Producteur factice : rien n'est persisté, comme si le module Database
    n'avait pas encore traité les événements publiés."""

    def __init__(self):
        self.raised, self.resolved, self.states = [], [], []

    def alert_raised(self, **event):
        self.raised.append(event)

    def alert_resolved(self, **event):
        self.resolved.append(event)

    def state_saved(self, **event):
        self.states.append(event)


class RuleEvaluationWithKafkaCacheTests(TestCase):
    """Avec Kafka, la base est mise à jour après coup : le moteur doit
    s'appuyer sur sa propre vue des états pour ne pas déclencher deux fois."""

    def setUp(self):
        self.zone = Zone.objects.create(name="Salle", code="salle")
        self.rule = AlarmRule.objects.create(name="Bruit", metric="sound_level", operator="gt", threshold=70)
        self.producer = RecordingProducer()
        self.t0 = timezone.now()

    def service(self, cache_enabled):
        return RuleEvaluationService(
            rules=AlarmRuleRepository(),
            states=RuleStateStore(RuleStateRepository(), LocalCache(enabled=cache_enabled)),
            producer=self.producer,
            evaluator=ConditionEvaluator(),
            machine=AlarmStateMachine(),
            messages=AlertMessageBuilder(),
        )

    def observation(self, value, minutes, identifier):
        return {
            "id": identifier,
            "zone_code": "salle",
            "zone_name": "Salle",
            "type": "sound_level",
            "value": value,
            "observed_at": (self.t0 + timedelta(minutes=minutes)).isoformat(),
            "received_at": self.t0.isoformat(),
            "quality_status": "normal",
        }

    def test_ongoing_alarm_is_not_triggered_twice(self):
        service = self.service(cache_enabled=True)
        events = service.evaluate(self.observation(80, 1, 1)) + service.evaluate(self.observation(85, 2, 2))
        self.assertEqual(events, [("triggered", self.rule.pk)])
        self.assertEqual(self.producer.raised[1]["refresh_fields"], ("observation",))

        service.evaluate(self.observation(60, 3, 3))
        self.assertEqual(len(self.producer.resolved), 1)
        self.assertEqual([state["state"].status for state in self.producer.states], ["active", "active", "normal"])


class AlarmPublicationThrottleTests(RuleEvaluationWithKafkaCacheTests):
    """Règle toujours déclenchée, une mesure toutes les 5 s (cas réel :
    « température > 10 °C ») : l'alerte et l'état ne sont republiés qu'une
    fois par minute, les changements restent immédiats."""

    def every_five_seconds(self, service, values):
        for index, value in enumerate(values):
            observation = self.observation(value, 0, index + 1)
            observation["observed_at"] = (self.t0 + timedelta(seconds=5 * index)).isoformat()
            service.evaluate(observation)

    def test_steady_alarm_is_republished_once_a_minute(self):
        service = self.service(cache_enabled=True)
        self.every_five_seconds(service, [80] * 25)  # 2 minutes en alarme
        # Déclenchement + rafraîchissements à 60 s et 120 s (au lieu de 25 publications).
        self.assertEqual(len(self.producer.raised), 3)
        self.assertEqual(len(self.producer.states), 3)

    def test_changes_are_published_immediately(self):
        service = self.service(cache_enabled=True)
        self.every_five_seconds(service, [80, 80, 80, 60, 80])
        self.assertEqual(len(self.producer.resolved), 1)
        self.assertEqual(
            [state["state"].status for state in self.producer.states], ["active", "normal", "active"]
        )
        self.assertEqual(len(self.producer.raised), 2)  # deux déclenchements, aucun rafraîchissement

    def test_memory_bus_publishes_everything(self):
        service = self.service(cache_enabled=False)
        self.every_five_seconds(service, [80] * 5)
        self.assertEqual(len(self.producer.states), 5)
