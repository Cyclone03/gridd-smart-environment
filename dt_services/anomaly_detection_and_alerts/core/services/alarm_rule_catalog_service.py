from dt_services.anomaly_detection_and_alerts.core.domain.alarm_rule_validator import AlarmRuleValidator
from shared.kernel.metrics import MetricCatalog, Operator
from shared.kernel.vocabulary import AlertSeverity


class AlarmRuleCatalogService:
    """Catalogue utilisé par le formulaire : mesures, opérateurs, gravités."""

    def describe(self) -> dict:
        metrics = []
        for definition in MetricCatalog.definitions():
            threshold_range = AlarmRuleValidator.THRESHOLD_RANGES.get(definition.key)
            if threshold_range is None:
                continue
            metrics.append(
                {
                    "key": definition.key,
                    "label": definition.label,
                    "unit": definition.unit,
                    "integer": definition.integer,
                    "min": threshold_range[0],
                    "max": threshold_range[1],
                    "operators": list(AlarmRuleValidator.ALLOWED_OPERATORS),
                }
            )
        return {
            "metrics": metrics,
            "operators": [
                {
                    "key": key,
                    "label": Operator.LABELS[key],
                    "symbol": Operator.SYMBOLS.get(key),
                    "range": Operator.is_range(key),
                }
                for key in AlarmRuleValidator.ALLOWED_OPERATORS
            ],
            "severities": [{"key": key, "label": label} for key, label in AlertSeverity.CHOICES],
            "max_duration_seconds": AlarmRuleValidator.MAX_DURATION_SECONDS,
        }
