from rest_framework import serializers

from dt_services.anomaly_detection_and_alerts.core.domain.alarm_rule_validator import AlarmRuleValidator
from dt_data_management.data_storage.models import AlarmRule, Zone


class AlarmRuleWriteSerializer(serializers.ModelSerializer):
    """Lecture et validation des données d'une règle envoyées par le frontend.

    Ne sauvegarde jamais : les données validées sont transmises au service
    sous forme de commande (``command_fields``). Les règles métier sont
    portées par ``AlarmRuleValidator``. ``zone`` s'échange par code et est
    obligatoire pour les nouvelles règles.
    """

    validator = AlarmRuleValidator()

    zone = serializers.SlugRelatedField(
        slug_field="code",
        queryset=Zone.objects.filter(active=True),
        allow_null=False,
        required=True,
    )

    class Meta:
        model = AlarmRule
        fields = [
            "name",
            "description",
            "zone",
            "metric",
            "operator",
            "threshold",
            "threshold_high",
            "enabled",
            "severity",
            "min_duration_seconds",
            "hysteresis",
        ]
        extra_kwargs = {
            "name": {"error_messages": {"blank": "Le nom est obligatoire."}},
            "min_duration_seconds": {"max_value": AlarmRuleValidator.MAX_DURATION_SECONDS},
        }
        # Contraintes de base vérifiées par le validateur, avec des messages explicites.
        validators = []

    def validate_name(self, value):
        value = value.strip()
        error = self.validator.name_error(value)
        if error:
            raise serializers.ValidationError(error)
        return value

    def validate_metric(self, value):
        error = self.validator.metric_error(value)
        if error:
            raise serializers.ValidationError(error)
        return value

    def validate(self, attrs):
        current = {field: getattr(self.instance, field) for field in self.Meta.fields} if self.instance else {}
        attrs, errors = self.validator.validate(attrs, current)
        if errors:
            raise serializers.ValidationError(errors)
        zone = attrs.get("zone", current.get("zone"))
        metric = attrs.get("metric", current.get("metric"))
        if zone is not None and metric:
            rules = AlarmRule.objects.filter(zone=zone, metric=metric)
            if self.instance:
                rules = rules.exclude(pk=self.instance.pk)
            if rules.exists():
                raise serializers.ValidationError(
                    {"metric": "Une seule plage est autorisée par paramètre et par espace."}
                )
        return attrs

    def command_fields(self) -> dict:
        """Données validées, prêtes à être publiées (zone désignée par son code)."""
        fields = dict(self.validated_data)
        if "zone" in fields:
            fields["zone"] = fields["zone"].code if fields["zone"] else None
        return fields
