import math
from datetime import timedelta
from numbers import Real
from uuid import UUID

from shared.kernel.events import Event, EventTypes, MessageRejected
from shared.kernel.timestamps import is_utc, parse_datetime


class HVACEnergyEstimatePersistenceService:
    SOURCE = "energy_estimation_service"
    REQUIRED_FIELDS = {
        "zone_code",
        "generated_at",
        "calculation_mode",
        "current_status",
        "current_missing_inputs",
        "current",
        "future_h1_status",
        "future_h1_missing_inputs",
        "future_h1",
        "validation_warnings",
    }

    def __init__(self, *, unit_of_work, zone_writer, writer, producer):
        self._unit_of_work = unit_of_work
        self._zone_writer = zone_writer
        self._writer = writer
        self._producer = producer

    def persist(self, event: Event):
        values = self._validated_values(event)
        with self._unit_of_work.atomic():
            zone = self._zone_writer.find_active(values.pop("zone_code"))
            if zone is None:
                raise MessageRejected("Zone d'estimation HVAC inconnue ou inactive.")
            estimate, created = self._writer.create(
                event_id=values.pop("event_id"),
                zone=zone,
                values=values,
            )
            if not created and not self._matches(estimate, zone, values):
                raise MessageRejected("Un event_id HVAC déjà persisté a reçu un contenu différent.")
        if created:
            self._producer.hvac_energy_estimate_persisted(self._event_payload(estimate))
        return estimate

    def _validated_values(self, event):
        if event.type != EventTypes.HVAC_ENERGY_ESTIMATE_GENERATED or event.source != self.SOURCE:
            raise MessageRejected("Type ou source d'événement d'estimation HVAC invalide.")
        try:
            event_id = UUID(event.event_id)
        except (AttributeError, TypeError, ValueError) as exc:
            raise MessageRejected("event_id HVAC doit être un UUID valide.") from exc
        payload = event.payload
        missing = self.REQUIRED_FIELDS.difference(payload)
        if missing:
            raise MessageRejected(f"Champs manquants dans l'estimation HVAC : {', '.join(sorted(missing))}.")
        if payload["calculation_mode"] != "experimental":
            raise MessageRejected("Les estimations HVAC restent expérimentales.")
        zone_code = payload["zone_code"]
        if not isinstance(zone_code, str) or not zone_code.strip():
            raise MessageRejected("zone_code doit être une chaîne non vide.")
        generated_at = self._utc_datetime(payload["generated_at"], "generated_at")
        occurred_at = self._utc_datetime(event.occurred_at, "occurred_at")
        if occurred_at != generated_at:
            raise MessageRejected("occurred_at doit correspondre à generated_at.")
        current_status, current, current_missing = self._estimate_fields(
            payload["current_status"],
            payload["current"],
            payload["current_missing_inputs"],
            "current",
        )
        future_status, future, future_missing = self._estimate_fields(
            payload["future_h1_status"],
            payload["future_h1"],
            payload["future_h1_missing_inputs"],
            "future_h1",
        )
        warnings = payload["validation_warnings"]
        if not isinstance(warnings, list) or not all(isinstance(item, str) and item for item in warnings):
            raise MessageRejected("validation_warnings doit être une liste de chaînes non vides.")
        return {
            "event_id": event_id,
            "zone_code": zone_code.strip(),
            "generated_at": generated_at,
            "calculation_mode": "experimental",
            "current_status": current_status,
            "current_missing_inputs": current_missing,
            "current": current,
            "future_h1_status": future_status,
            "future_h1_missing_inputs": future_missing,
            "future_h1": future,
            "validation_warnings": warnings,
        }

    def _estimate_fields(self, status, value, missing, label):
        if status not in {"estimated", "unavailable"}:
            raise MessageRejected(f"{label}_status invalide.")
        if not isinstance(missing, list) or not all(isinstance(item, str) and item for item in missing):
            raise MessageRejected(f"{label}_missing_inputs doit être une liste de chaînes non vides.")
        if status == "unavailable":
            if value is not None or not missing:
                raise MessageRejected(f"{label} indisponible doit documenter les entrées manquantes.")
            return status, None, missing
        if missing or not isinstance(value, dict):
            raise MessageRejected(f"{label} estimée doit contenir ses valeurs et aucune entrée manquante.")
        required = {
            "estimated_power_kw",
            "estimated_energy_kwh",
            "duration_hours",
            "indoor_wet_bulb_temperature_c",
            "indoor_wet_bulb_temperature_f",
            "outdoor_dry_bulb_temperature_f",
            "occupancy",
            "weather_at",
        }
        if required.difference(value):
            raise MessageRejected(f"{label} ne respecte pas le contrat d'estimation HVAC.")
        numeric = {key: self._finite_number(value[key], f"{label}.{key}") for key in required - {"weather_at"}}
        if numeric["duration_hours"] <= 0 or numeric["occupancy"] < 0:
            raise MessageRejected(f"{label} contient une durée ou une occupation invalide.")
        if not isinstance(value["weather_at"], str):
            raise MessageRejected(f"{label}.weather_at doit être une date ISO 8601.")
        expected_energy = numeric["estimated_power_kw"] * numeric["duration_hours"]
        if not math.isclose(numeric["estimated_energy_kwh"], expected_energy, rel_tol=1e-9, abs_tol=1e-9):
            raise MessageRejected(f"{label} ne respecte pas énergie = puissance × durée.")
        return status, value, missing

    @staticmethod
    def _finite_number(value, label):
        if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
            raise MessageRejected(f"{label} doit être une valeur numérique finie.")
        return float(value)

    @staticmethod
    def _utc_datetime(value, label):
        if not isinstance(value, str):
            raise MessageRejected(f"{label} doit être une date ISO 8601 UTC.")
        try:
            parsed = parse_datetime(value)
        except ValueError as exc:
            raise MessageRejected(f"{label} invalide.") from exc
        if parsed is None or not is_utc(parsed):
            raise MessageRejected(f"{label} doit être une date ISO 8601 UTC.")
        return parsed

    @staticmethod
    def _matches(estimate, zone, values):
        return estimate.zone_id == zone.pk and all(
            getattr(estimate, field) == value
            for field, value in values.items()
            if field not in {"event_id", "zone_code"}
        )

    @staticmethod
    def _event_payload(estimate):
        return {
            "hvac_energy_estimate_id": estimate.pk,
            "hvac_energy_estimate_event_id": str(estimate.event_id),
            "zone_code": estimate.zone.code,
            "generated_at": estimate.generated_at.isoformat(),
            "calculation_mode": estimate.calculation_mode,
            "current_status": estimate.current_status,
            "current_missing_inputs": estimate.current_missing_inputs,
            "current": estimate.current,
            "future_h1_status": estimate.future_h1_status,
            "future_h1_missing_inputs": estimate.future_h1_missing_inputs,
            "future_h1": estimate.future_h1,
            "validation_warnings": estimate.validation_warnings,
        }
