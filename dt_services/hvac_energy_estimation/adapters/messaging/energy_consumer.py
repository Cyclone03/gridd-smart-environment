import hashlib
import json
import logging
import math
from datetime import datetime, timedelta, timezone
from numbers import Real
from typing import Callable, Mapping
from uuid import NAMESPACE_URL, uuid5

from django.utils.dateparse import parse_datetime

from dt_services.hvac_energy_estimation.core.domain.formula_units_unresolved import HVACFormulaUnitsUnresolved
from dt_services.hvac_energy_estimation.core.domain.hvac_estimator import HVACParameters, estimate_hvac
from shared.kernel.events.event_types import EventTypes
from dt_data_distribution.messaging import EventHandler, MessageRejected

from .energy_estimate_producer import EnergyEstimateProducer

logger = logging.getLogger(__name__)

MAX_INPUT_AGE = timedelta(minutes=10)
MAX_INPUT_SKEW = timedelta(minutes=5)
# Open-Meteo current conditions use 15-minute model data; keep their original
# timestamp and accept the sample only within that validity window.
MAX_CURRENT_WEATHER_AGE = timedelta(minutes=15)
MAX_FUTURE_SKEW = timedelta(minutes=1)
MAX_FUTURE_HORIZON = timedelta(hours=2)
ESTIMATE_HOURS = 1.0
# Une estimation inchangée n'est republiée qu'à cet intervalle (signe de vie) :
# sans cela, chaque mesure (toutes les ~5 s par capteur) produisait une
# estimation, une ligne en base, deux messages Kafka et un avertissement.
REPUBLISH_UNCHANGED_AFTER = timedelta(minutes=5)
ALLOWED_UNITS = {
    "temperature": frozenset({"C", "°C"}),
    "humidity": frozenset({"%"}),
    "occupancy": frozenset({"count", "person", "persons", "people", "personnes"}),
}
VALIDATION_WARNINGS = [
    "hvac_estimate_is_a_hypothetical_scenario",
    "v_and_vdot_roles_are_interpreted_from_formula_dimensions",
    "hvac_additive_power_term_0.001_excluded",
    "estimate_is_experimental_and_not_a_metered_energy_reading",
]
SCENARIO_PARAMETERS = HVACParameters(
    airflow_cfm=480.0,
    mode="heating",
    reference_airflow_cfm=400.0,
)
SCENARIO_ASSUMPTIONS = [
    "Vdot=480 CFM: hypothétique, référence notebook fournie par Karina",
    "v=400 CFM: airflow de référence supposé pour la correction existante",
    "mode=heating: hypothèse de scénario, pas un état HVAC mesuré",
    "HVAC supposé en fonctionnement; aucune occupation supposée",
    "terme additif 0.001 exclu; sous-total non total",
]


class EnergyConsumer(EventHandler):
    """Joins persisted GRIDD readings, Open-Meteo and configured HVAC data in memory.

    Une estimation n'est publiée que si elle change (statut, entrées
    manquantes, valeurs) ou toutes les ``REPUBLISH_UNCHANGED_AFTER`` ; les faits
    trop anciens (rattrapage d'un arriéré) mettent l'état à jour sans rien
    publier. L'avertissement sur les entrées manquantes n'est écrit que
    lorsqu'elles changent.
    """

    def __init__(
        self,
        *,
        producer: EnergyEstimateProducer,
        parameters_by_zone: Mapping[str, Mapping[str, object]],
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        state_loader: Callable[
            [],
            tuple[
                list[dict[str, object]],
                dict[str, object] | None,
                list[dict[str, object]],
            ],
        ]
        | None = None,
    ):
        self._producer = producer
        self._parameters_by_zone = parameters_by_zone
        self._now = now
        self._state_loader = state_loader
        self._observations = {}
        self._weather = None
        self._predictions = {}
        self._published = {}  # zone -> (signature, publié à)

    def on_start(self):
        if self._state_loader is not None:
            observations, weather, predictions = self._state_loader()
            self.restore_state(observations=observations, weather=weather, predictions=predictions)

    def restore_state(
        self,
        *,
        observations: list[dict[str, object]],
        weather: dict[str, object] | None,
        predictions: list[dict[str, object]],
    ):
        self._observations = {}
        self._weather = None
        self._predictions = {}
        self._published = {}
        for observation in observations:
            self._remember_observation(observation)
        if weather is not None:
            self._remember_weather(weather)
        for prediction in predictions:
            self._remember_prediction(prediction)

    def routes(self):
        return {
            EventTypes.OBSERVATION_PERSISTED: self._on_observation,
            EventTypes.WEATHER_SNAPSHOT_PERSISTED: self._on_weather_snapshot,
            EventTypes.CLIMATE_PREDICTION_PERSISTED: self._on_prediction,
        }

    def _on_observation(self, event):
        if event.source != "database":
            raise MessageRejected("Seules les observations persistées par Database sont acceptées.")
        zone_code = self._remember_observation(event.payload)
        if zone_code is not None:
            self._publish_estimate(zone_code, _timestamp_for_observation(event.payload))

    def _remember_observation(self, payload):
        zone_code = payload.get("zone_code")
        metric = payload.get("type")
        if not isinstance(zone_code, str) or not zone_code or metric not in ALLOWED_UNITS:
            return None
        observed_at = _parse_datetime(payload.get("observed_at"))
        if observed_at is None:
            self._observations.setdefault(zone_code, {})[metric] = payload
        else:
            previous = self._observations.setdefault(zone_code, {}).get(metric)
            previous_at = _parse_datetime(previous.get("observed_at")) if previous else None
            if previous_at is None or observed_at >= previous_at:
                self._observations[zone_code][metric] = payload
        return zone_code

    def _on_weather_snapshot(self, event):
        if event.source != "database":
            raise MessageRejected("Seuls les instantanés météo persistés par Database sont acceptés.")
        generated_at = self._remember_weather(event.payload)
        if generated_at is None:
            return
        for zone_code in sorted(self._observations):
            self._publish_estimate(zone_code, generated_at)

    def _remember_weather(self, payload):
        generated_at = _parse_datetime(payload.get("generated_at"))
        if generated_at is None:
            raise MessageRejected("generated_at invalide dans l'instantané météo persisté.")
        if self._weather is not None:
            known_at = _parse_datetime(self._weather.get("generated_at"))
            if known_at is not None and generated_at < known_at:
                return None
        self._weather = payload
        return generated_at

    def _on_prediction(self, event):
        if event.source != "database":
            raise MessageRejected("Seules les prédictions persistées par Database sont acceptées.")
        zone_code, _ = self._remember_prediction(event.payload)
        if zone_code in self._observations:
            self._publish_estimate(zone_code, _timestamp_for_prediction(event.payload))

    def _remember_prediction(self, payload):
        zone_code = payload.get("zone_code")
        target_at = _parse_datetime(payload.get("target_at"))
        if not isinstance(zone_code, str) or not zone_code or target_at is None:
            raise MessageRejected("Prédiction persistée incomplète pour l'estimation énergétique.")
        previous = self._predictions.get(zone_code)
        previous_target = _parse_datetime(previous.get("target_at")) if previous else None
        if previous_target is None or target_at >= previous_target:
            self._predictions[zone_code] = payload
        return zone_code, target_at

    def _publish_estimate(self, zone_code: str, generated_at: datetime):
        now = self._now()
        if now - generated_at > MAX_INPUT_AGE:
            # Fait ancien (arriéré) : l'estimation serait « indisponible » par
            # construction ; l'état en mémoire est tout de même à jour.
            return
        observed = self._observations.get(zone_code, {})
        current, current_missing = self._estimate_variant(
            zone_code,
            observed,
            self._weather,
            future=False,
        )
        future, future_missing = self._estimate_variant(
            zone_code,
            observed,
            self._weather,
            future=True,
        )
        all_missing = sorted(set(current_missing + future_missing))
        signature = json.dumps([current, current_missing, future, future_missing], sort_keys=True, default=str)
        previous = self._published.get(zone_code)
        if previous is not None and previous[0] == signature and now - previous[1] < REPUBLISH_UNCHANGED_AFTER:
            return
        missing_changed = previous is None or json.loads(previous[0])[1::2] != [current_missing, future_missing]
        payload = {
            "zone_code": zone_code,
            "generated_at": generated_at.astimezone(timezone.utc).isoformat(),
            "calculation_mode": "experimental",
            "current_status": _variant_status(current),
            "current_missing_inputs": current_missing,
            "current": current,
            "future_h1_status": _variant_status(future),
            "future_h1_missing_inputs": future_missing,
            "future_h1": future,
            "validation_warnings": VALIDATION_WARNINGS,
        }
        source_fingerprint = {
            "calculation_version": "karina-notebook-scenario-partial-3",
            "zone": zone_code,
            "observations": {
                metric: value.get("id")
                for metric, value in sorted(observed.items())
            },
            "weather_event_id": (self._weather or {}).get("weather_snapshot_event_id"),
            "prediction_event_id": (self._predictions.get(zone_code) or {}).get("prediction_event_id"),
            "hvac_parameters": self._parameters_by_zone.get(zone_code),
        }
        encoded_fingerprint = json.dumps(source_fingerprint, sort_keys=True, default=str)
        event_id = str(uuid5(NAMESPACE_URL, "gridd-hvac-estimate:" + hashlib.sha256(encoded_fingerprint.encode()).hexdigest()))
        self._producer.generated(
            payload=payload,
            event_id=event_id,
            occurred_at=payload["generated_at"],
        )
        self._published[zone_code] = (signature, now)
        if all_missing and missing_changed:
            logger.warning(
                "HVAC estimate unavailable or partial: zone=%s missing=%s",
                zone_code,
                ",".join(all_missing),
            )

    def _estimate_variant(self, zone_code, observations, weather, *, future):
        missing = []
        temperature = observations.get("temperature")
        humidity = observations.get("humidity")
        occupancy = observations.get("occupancy")
        configured_parameters = self._parameters_by_zone.get(zone_code)
        if configured_parameters is None:
            parameters = SCENARIO_PARAMETERS
            assumptions = SCENARIO_ASSUMPTIONS.copy()
        else:
            parameters, missing_parameters = _hvac_parameters(configured_parameters)
            missing.extend(missing_parameters)
            assumptions = [
                f"Vdot={parameters.airflow_cfm:g} CFM: paramètre configuré, non mesuré"
                if parameters
                else "airflow HVAC invalide ou absent",
                (
                    f"v={parameters.reference_airflow_cfm:g} CFM: référence configurée, non mesurée"
                    if parameters and parameters.reference_airflow_cfm is not None
                    else "v: airflow de référence absent; corrections compresseur/auxiliaire indisponibles"
                ),
                f"mode={parameters.mode}: hypothèse configurée, non mesurée"
                if parameters
                else "mode HVAC invalide ou absent",
                "HVAC supposé en fonctionnement; aucune occupation supposée",
                "terme additif 0.001 exclu; sous-total non total",
            ]
        if future:
            prediction = self._predictions.get(zone_code)
            if not _valid_prediction(prediction, self._now()):
                missing.append("indoor_h1_prediction")
            outdoor_field = "forecast_h1_temperature_c"
            outdoor_at_field = "forecast_h1_at"
            indoor_temp = prediction.get("predicted_temperature_c") if prediction else None
            indoor_humidity = prediction.get("predicted_humidity_percent") if prediction else None
            indoor_at = prediction.get("target_at") if prediction else None
        else:
            if not _valid_observation(temperature, "temperature", self._now()):
                missing.append("indoor_temperature")
            if not _valid_observation(humidity, "humidity", self._now()):
                missing.append("indoor_relative_humidity")
            if not _valid_weather(weather, self._now(), future=False):
                missing.append("outdoor_temperature")
            outdoor_field = "current_temperature_c"
            outdoor_at_field = "current_at"
            indoor_temp = temperature.get("value") if temperature else None
            indoor_humidity = humidity.get("value") if humidity else None
            indoor_at = temperature.get("observed_at") if temperature else None
        if not _valid_weather(weather, self._now(), future=future):
            missing.append("open_meteo_weather")

        if not missing:
            indoor_at_dt = _parse_datetime(indoor_at)
            humidity_at_dt = _parse_datetime(humidity.get("observed_at")) if not future else _parse_datetime(indoor_at)
            outdoor_at_dt = _parse_datetime(weather.get(outdoor_at_field))
            if future:
                timestamps_invalid = (
                    indoor_at_dt is None
                    or outdoor_at_dt is None
                    or abs(indoor_at_dt - outdoor_at_dt) > MAX_INPUT_SKEW
                )
            else:
                timestamps_invalid = (
                    indoor_at_dt is None
                    or humidity_at_dt is None
                    or abs(indoor_at_dt - humidity_at_dt) > MAX_INPUT_SKEW
                )
            if timestamps_invalid:
                missing.append(
                    "weather_prediction_timestamp_mismatch" if future else "input_timestamp_skew"
                )

        if missing:
            return None, sorted(set(missing))
        if parameters is None:
            return None, ["hvac_parameters.invalid"]

        try:
            estimate = estimate_hvac(
                indoor_dry_bulb_c=float(indoor_temp),
                indoor_relative_humidity_percent=float(indoor_humidity),
                outdoor_dry_bulb_c=float(weather[outdoor_field]),
                occupancy=(
                    float(occupancy["value"])
                    if _valid_observation(occupancy, "occupancy", self._now())
                    else None
                ),
                duration_hours=ESTIMATE_HOURS,
                parameters=parameters,
                allow_partial=True,
            )
        except HVACFormulaUnitsUnresolved as exc:
            logger.warning("HVAC estimate blocked: zone=%s reason=%s", zone_code, exc)
            return None, ["total_power_unresolved"]
        except ValueError as exc:
            logger.warning("HVAC estimate rejected: zone=%s reason=%s", zone_code, exc)
            return None, ["calculation_input_out_of_range_or_formula_singular"]

        components = {
            "fan_power_w": estimate.fan_power_w,
            "compressor_power_w": estimate.compressor_power_w,
            "auxiliary_power_w": estimate.auxiliary_power_w,
            "condensate_pan_power_w": estimate.condensate_pan_power_w,
        }
        included_components = [
            name for name, value in components.items()
            if value is not None
        ]
        missing_components = [
            f"component.{name}.{reason}"
            for name, reason in estimate.component_unavailable.items()
        ]
        missing_components.append("total_power_unresolved_0.001_excluded")
        result = {
            "basis": "hypothetical_hvac_scenario",
            "partial_subtotal_power_w": estimate.partial_power_w,
            "partial_subtotal_energy_wh": estimate.partial_energy_wh,
            "duration_hours": estimate.duration_hours,
            "components": components,
            "included_components": included_components,
            "component_unavailable": estimate.component_unavailable,
            "assumptions": assumptions,
            "indoor_temperature_source": "ai_prediction" if future else "gridd_observation",
            "indoor_humidity_source": "ai_prediction" if future else "gridd_observation",
            "outdoor_temperature_source": (
                "open_meteo_h1_forecast" if future else "open_meteo_current"
            ),
            "indoor_wet_bulb_temperature_c": estimate.wet_bulb_temperature_c,
            "indoor_wet_bulb_temperature_f": estimate.wet_bulb_temperature_f,
            "outdoor_dry_bulb_temperature_f": estimate.outdoor_temperature_f,
            "occupancy": (
                float(occupancy["value"])
                if not future and _valid_observation(occupancy, "occupancy", self._now())
                else None
            ),
            "weather_at": weather[outdoor_at_field],
            "target_at": indoor_at if future else None,
        }
        return result, sorted(missing_components)


def _variant_status(value):
    if value is None:
        return "unavailable"
    return "partial" if value.get("basis") == "hypothetical_hvac_scenario" else "estimated"


def _hvac_parameters(value):
    if not isinstance(value, Mapping):
        return None, [
            "hvac_parameters.airflow_cfm",
            "hvac_parameters.mode",
        ]
    required = ("airflow_cfm", "mode")
    missing = [f"hvac_parameters.{field}" for field in required if field not in value]
    if missing:
        return None, missing
    try:
        parameters = HVACParameters(
            airflow_cfm=value["airflow_cfm"],
            mode=value["mode"],
            reference_airflow_cfm=value.get("reference_airflow_cfm"),
        )
    except (TypeError, ValueError):
        return None, ["hvac_parameters.invalid"]
    if (
        isinstance(parameters.airflow_cfm, bool)
        or not isinstance(parameters.airflow_cfm, Real)
        or not math.isfinite(parameters.airflow_cfm)
        or (
            parameters.reference_airflow_cfm is not None
            and (
                isinstance(parameters.reference_airflow_cfm, bool)
                or not isinstance(parameters.reference_airflow_cfm, Real)
                or not math.isfinite(parameters.reference_airflow_cfm)
            )
        )
        or parameters.mode not in ("heating", "cooling")
    ):
        return None, ["hvac_parameters.invalid"]
    return parameters, []


def _valid_observation(payload, metric, now):
    if not isinstance(payload, dict) or payload.get("quality_status") != "normal":
        return False
    if payload.get("unit") not in ALLOWED_UNITS[metric]:
        return False
    value = payload.get("value")
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        return False
    if metric == "humidity" and not 0 <= value <= 100:
        return False
    if metric == "occupancy" and value < 0:
        return False
    return _fresh_timestamp(payload.get("observed_at"), now) and _fresh_timestamp(payload.get("received_at"), now)


def _valid_weather(payload, now, *, future):
    if not isinstance(payload, dict) or payload.get("provider") != "open-meteo":
        return False
    if not _fresh_timestamp(payload.get("generated_at"), now):
        return False
    temperature_field = "forecast_h1_temperature_c" if future else "current_temperature_c"
    timestamp_field = "forecast_h1_at" if future else "current_at"
    temperature = payload.get(temperature_field)
    if isinstance(temperature, bool) or not isinstance(temperature, Real) or not math.isfinite(temperature):
        return False
    if future:
        return _fresh_timestamp(payload.get(timestamp_field), now, future=True)
    return _fresh_timestamp(
        payload.get(timestamp_field),
        now,
        max_age=MAX_CURRENT_WEATHER_AGE,
    )


def _valid_prediction(payload, now):
    if not isinstance(payload, dict):
        return False
    for field in ("predicted_temperature_c", "predicted_humidity_percent"):
        value = payload.get(field)
        if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
            return False
    return (
        0 <= payload["predicted_humidity_percent"] <= 100
        and _fresh_timestamp(payload.get("target_at"), now, future=True)
    )


def _fresh_timestamp(value, now, *, future=False, max_age=MAX_INPUT_AGE):
    parsed = _parse_datetime(value)
    if parsed is None:
        return False
    age = now.astimezone(timezone.utc) - parsed
    if age > max_age:
        return False
    if future:
        return timedelta(0) <= -age <= MAX_FUTURE_HORIZON
    return age >= -MAX_FUTURE_SKEW


def _timestamp_for_observation(payload):
    return _parse_datetime(payload.get("received_at")) or _parse_datetime(payload.get("observed_at")) or datetime.now(timezone.utc)


def _timestamp_for_prediction(payload):
    return _parse_datetime(payload.get("generated_at")) or _parse_datetime(payload.get("target_at")) or datetime.now(timezone.utc)


def _parse_datetime(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = parse_datetime(value)
    except ValueError:
        return None
    if parsed is None or parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)
