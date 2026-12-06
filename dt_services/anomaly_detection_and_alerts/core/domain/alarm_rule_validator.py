from shared.kernel.metrics import MetricCatalog, Operator


class AlarmRuleValidator:
    """Règles de validité des alarmes configurables depuis l'administration."""

    MAX_DURATION_SECONDS = 86400
    THRESHOLD_RANGES = {
        "temperature": (15, 30),
        "humidity": (30, 60),
        "occupancy": (0, 46),
    }
    ALLOWED_OPERATORS = (Operator.OUTSIDE_RANGE,)
    MIN_RANGE_GAP = 1

    def name_error(self, name) -> str | None:
        return None if name.strip() else "Le nom est obligatoire."

    def metric_error(self, metric) -> str | None:
        if metric not in self.THRESHOLD_RANGES or MetricCatalog.get(metric) is None:
            return "Seules la température, l'humidité et l'occupation sont disponibles."
        return None

    def validate(self, attrs, current) -> tuple[dict, dict]:
        """Contrôle la règle résultante.

        ``attrs`` : champs fournis ; ``current`` : valeurs actuelles de la
        règle (vide à la création). Retourne ``(attrs normalisés, erreurs)``.
        """
        attrs = dict(attrs)

        def value(field, default=None):
            return attrs[field] if field in attrs else current.get(field, default)

        operator = value("operator")
        low = value("threshold")
        high = value("threshold_high")
        hysteresis = value("hysteresis", 0) or 0
        definition = MetricCatalog.get(value("metric"))
        errors = {}

        if value("zone") is None:
            errors["zone"] = "Choisissez un espace."

        if operator and operator not in self.ALLOWED_OPERATORS:
            errors["operator"] = "Choisissez une plage min–max."

        if operator in Operator.RANGE:
            if high is None:
                errors["threshold_high"] = "La borne haute est obligatoire pour un intervalle."
            elif low is not None and high < low + self.MIN_RANGE_GAP:
                errors["threshold_high"] = "La borne haute doit être supérieure d'au moins une unité à la borne basse."
        elif "threshold_high" in attrs and high is not None:
            errors["threshold_high"] = "Une plage min–max est obligatoire."

        if hysteresis != 0:
            errors["hysteresis"] = "Le retour à la normale se fait sans hystérésis."

        if definition:
            errors.update(self._bounds_errors(definition, low, high, hysteresis, errors))
        return attrs, errors

    @staticmethod
    def _bounds_errors(definition, low, high, hysteresis, existing):
        errors = {}
        bounds = AlarmRuleValidator.THRESHOLD_RANGES.get(definition.key)
        for field, value in (("threshold", low), ("threshold_high", high)):
            if value is None or field in existing:
                continue
            if bounds and not bounds[0] <= value <= bounds[1]:
                errors[field] = (
                    f"Seuil hors de la plage autorisée ({bounds[0]} à {bounds[1]} {definition.unit})."
                )
            elif definition.integer and float(value) != int(value):
                errors[field] = "Ce paramètre est un comptage : utilisez un nombre entier."
        if definition.integer and float(hysteresis) != int(hysteresis) and "hysteresis" not in existing:
            errors["hysteresis"] = "Ce paramètre est un comptage : utilisez un nombre entier."
        return errors
