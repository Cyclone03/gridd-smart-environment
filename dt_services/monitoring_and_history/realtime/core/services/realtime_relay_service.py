import logging
import math
from datetime import timedelta
from numbers import Real
from uuid import UUID

from dt_services.monitoring_and_history.realtime.core.services.hvac_estimate_safety import suppress_legacy_unsafe_hvac_values
from shared.kernel.hvac_energy_units import normalize_hvac_estimate_units
from shared.kernel.events import MessageRejected
from shared.kernel.timestamps import is_aware, parse_datetime, utc_now

logger = logging.getLogger(__name__)

GRIDD_ZONE_CODES = frozenset(
    {
        "open-workspace",
        "server-equipment-room",
        "professors-office",
        "individual-work-cubicle-01",
        "meeting-room",
        "individual-work-cubicle-02",
    }
)


class RealtimeRelayService:
    """Relaie aux navigateurs les faits persistés par le module Database :
    les tableaux de bord ne reçoivent que des données réellement enregistrées.

    Pour ``alerts.changed`` et ``zones.changed``, la nouvelle liste est lue une
    seule fois ici puis diffusée à tous les navigateurs connectés (au lieu que
    chaque navigateur la redemande à l'API REST).

    Ports : ``Broadcaster`` (diffusion) et ``DashboardSnapshots`` (relecture
    des alertes et des zones).
    """

    # Au-delà, une mesure relayée est un rattrapage et n'est pas diffusée une à une.
    LIVE_WINDOW = timedelta(minutes=2)
    PREDICTION_MODES = frozenset({"experimental", "operational"})
    PREDICTION_FIELDS = frozenset(
        {
            "prediction_id",
            "prediction_event_id",
            "zone_code",
            "generated_at",
            "target_at",
            "predicted_temperature_c",
            "predicted_humidity_percent",
            "model_version",
            "prediction_mode",
        }
    )
    WEATHER_SNAPSHOT_FIELDS = frozenset(
        {
            "weather_snapshot_id",
            "weather_snapshot_event_id",
            "generated_at",
            "provider",
            "current_at",
            "current_temperature_c",
            "current_relative_humidity_percent",
            "forecast_h1_at",
            "forecast_h1_temperature_c",
            "forecast_h1_relative_humidity_percent",
        }
    )

    def __init__(self, broadcaster, snapshots):
        self._broadcaster = broadcaster
        self._snapshots = snapshots
        # Pendant un lot Kafka : une seule relecture/diffusion par type à la fin.
        self._batching = False
        self._pending = set()
        self._observations = []
        self._hvac_estimates = {}  # zone -> dernière estimation du lot

    def begin_batch(self):
        self._batching = True

    def end_batch(self):
        self._batching = False
        observations, self._observations = self._observations, []
        if observations:
            self._broadcaster.observations_created(self.coalesce(observations))
        estimates, self._hvac_estimates = self._hvac_estimates, {}
        for payload in estimates.values():
            self._broadcaster.hvac_energy_estimate_created(payload)
        pending, self._pending = self._pending, set()
        for kind in sorted(pending):
            self._broadcast(kind)

    def observation_persisted(self, payload):
        if self._batching:
            self._observations.append(payload)
        else:
            self._broadcaster.observation_created(payload)

    def climate_prediction_persisted(self, event):
        if event.source != "database":
            raise MessageRejected("Source invalide pour une prédiction persistée.")
        payload = self._validated_prediction(event.payload)
        self._broadcaster.climate_prediction_created(payload)

    def weather_snapshot_persisted(self, event):
        if event.source != "database":
            raise MessageRejected("Source invalide pour un instantané météo persisté.")
        payload = self._validated_weather_snapshot(event.payload)
        self._broadcaster.weather_snapshot_created(payload)

    def hvac_energy_estimate_persisted(self, event):
        if event.source != "database":
            raise MessageRejected("Source invalide pour une estimation HVAC persistée.")
        payload = suppress_legacy_unsafe_hvac_values(
            self._validated_hvac_energy_estimate(event.payload)
        )
        if not self._batching:
            self._broadcaster.hvac_energy_estimate_created(payload)
            return
        # Seule la plus récente par zone est utile à l'affichage : diffuser
        # chaque estimation d'un lot saturait Redis et les files des navigateurs,
        # et retardait les mesures (écran figé).
        zone = payload["zone_code"]
        known = self._hvac_estimates.get(zone)
        if known is None or payload["generated_at"] >= known["generated_at"]:
            self._hvac_estimates[zone] = payload

    @classmethod
    def _validated_hvac_energy_estimate(cls, payload):
        try:
            payload = normalize_hvac_estimate_units(payload)
        except (TypeError, ValueError) as exc:
            raise MessageRejected("Unités HVAC legacy invalides ou incohérentes.") from exc
        if not isinstance(payload, dict):
            raise MessageRejected("Le payload d'estimation HVAC doit être un objet.")
        required = {
            "hvac_energy_estimate_id",
            "hvac_energy_estimate_event_id",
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
        if not isinstance(payload, dict) or required.difference(payload):
            raise MessageRejected("Payload d'estimation HVAC persistant incomplet.")
        estimate_id = payload["hvac_energy_estimate_id"]
        if isinstance(estimate_id, bool) or not isinstance(estimate_id, int) or estimate_id <= 0:
            raise MessageRejected("hvac_energy_estimate_id doit être un entier positif.")
        try:
            event_id = str(UUID(payload["hvac_energy_estimate_event_id"]))
        except (AttributeError, TypeError, ValueError) as exc:
            raise MessageRejected("hvac_energy_estimate_event_id doit être un UUID valide.") from exc
        if not isinstance(payload["zone_code"], str) or not payload["zone_code"].strip():
            raise MessageRejected("zone_code doit être une chaîne non vide.")
        generated_at = cls._utc_datetime(payload["generated_at"], "generated_at")
        if payload["calculation_mode"] != "experimental":
            raise MessageRejected("Le mode d'estimation HVAC doit rester experimental.")
        for label in ("current", "future_h1"):
            status = payload[f"{label}_status"]
            missing = payload[f"{label}_missing_inputs"]
            result = payload[label]
            if not isinstance(status, str) or status not in {"estimated", "partial", "unavailable"}:
                raise MessageRejected(f"{label}_status invalide.")
            if not isinstance(missing, list) or not all(
                isinstance(item, str) and item for item in missing
            ):
                raise MessageRejected(f"{label}_missing_inputs invalide.")
            if status == "estimated" and (missing or not isinstance(result, dict)):
                raise MessageRejected(f"{label} ne respecte pas son statut.")
            if status == "estimated":
                cls._validated_hvac_values(result, label)
            if status == "partial":
                if not missing or not isinstance(result, dict):
                    raise MessageRejected(f"{label} partielle ne respecte pas son statut.")
                cls._validated_hvac_partial_values(result, label)
            if status == "unavailable" and (result is not None or not missing):
                raise MessageRejected(f"{label} ne respecte pas son statut.")
        warnings = payload["validation_warnings"]
        if not isinstance(warnings, list) or not all(isinstance(item, str) for item in warnings):
            raise MessageRejected("validation_warnings doit être une liste.")
        return {
            **payload,
            "hvac_energy_estimate_event_id": event_id,
            "generated_at": generated_at.isoformat(),
        }

    @classmethod
    def _validated_hvac_values(cls, values, label):
        required = {
            "estimated_power_w",
            "estimated_energy_wh",
            "duration_hours",
            "indoor_wet_bulb_temperature_c",
            "indoor_wet_bulb_temperature_f",
            "outdoor_dry_bulb_temperature_f",
            "occupancy",
            "weather_at",
        }
        if required.difference(values):
            raise MessageRejected(f"{label} ne respecte pas le contrat d'estimation HVAC.")
        numeric = {
            key: cls._finite_number(values[key], f"{label}.{key}")
            for key in required - {"weather_at"}
        }
        if numeric["duration_hours"] <= 0 or numeric["occupancy"] < 0:
            raise MessageRejected(f"{label} contient une durée ou une occupation invalide.")
        if not isinstance(values["weather_at"], str):
            raise MessageRejected(f"{label}.weather_at doit être une date ISO 8601.")
        cls._utc_datetime(values["weather_at"], f"{label}.weather_at")
        if not math.isclose(
            numeric["estimated_energy_wh"],
            numeric["estimated_power_w"] * numeric["duration_hours"],
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise MessageRejected(f"{label} ne respecte pas énergie = puissance × durée.")

    @classmethod
    def _validated_hvac_partial_values(cls, values, label):
        required = {
            "basis",
            "partial_subtotal_power_w",
            "partial_subtotal_energy_wh",
            "duration_hours",
            "components",
            "included_components",
            "component_unavailable",
            "assumptions",
            "indoor_temperature_source",
            "indoor_humidity_source",
            "outdoor_temperature_source",
            "occupancy",
            "weather_at",
            "target_at",
        }
        if required.difference(values) or {"estimated_power_w", "estimated_energy_wh"}.intersection(values):
            raise MessageRejected(f"{label} partielle ne respecte pas le contrat sans total HVAC.")
        if values["basis"] != "hypothetical_hvac_scenario":
            raise MessageRejected(f"{label} partielle doit identifier son scénario hypothétique.")
        numeric = {
            name: cls._finite_number(values[name], f"{label}.{name}")
            for name in (
                "partial_subtotal_power_w",
                "partial_subtotal_energy_wh",
                "duration_hours",
            )
        }
        if (
            numeric["partial_subtotal_power_w"] < 0
            or numeric["partial_subtotal_energy_wh"] < 0
            or numeric["duration_hours"] <= 0
        ):
            raise MessageRejected(f"{label} partielle contient une puissance ou durée invalide.")
        components = values["components"]
        component_names = {
            "fan_power_w",
            "compressor_power_w",
            "auxiliary_power_w",
            "condensate_pan_power_w",
        }
        if not isinstance(components, dict) or component_names.difference(components):
            raise MessageRejected(f"{label}.components est incomplet.")
        component_values = {}
        for name in component_names:
            value = components[name]
            component_values[name] = (
                None if value is None else cls._finite_number(value, f"{label}.components.{name}")
            )
            if component_values[name] is not None and component_values[name] < 0:
                raise MessageRejected(f"{label}.components.{name} ne peut pas être négatif.")
        included = values["included_components"]
        valid_included = component_names
        if (
            not isinstance(included, list)
            or not included
            or not all(isinstance(name, str) for name in included)
            or len(included) != len(set(included))
            or not set(included).issubset(valid_included)
            or any(component_values[name] is None for name in included)
        ):
            raise MessageRejected(f"{label}.included_components invalide.")
        expected_subtotal = sum(component_values[name] for name in included)
        if not math.isclose(
            numeric["partial_subtotal_power_w"],
            expected_subtotal,
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise MessageRejected(f"{label} ne respecte pas le sous-total de ses composantes.")
        if not math.isclose(
            numeric["partial_subtotal_energy_wh"],
            numeric["partial_subtotal_power_w"] * numeric["duration_hours"],
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise MessageRejected(f"{label} ne respecte pas énergie partielle = sous-total × durée.")
        unavailable = values["component_unavailable"]
        if not isinstance(unavailable, dict) or not all(
            isinstance(name, str)
            and name in component_names
            and isinstance(reason, str)
            and reason
            for name, reason in unavailable.items()
        ):
            raise MessageRejected(f"{label}.component_unavailable invalide.")
        assumptions = values["assumptions"]
        if not isinstance(assumptions, list) or not assumptions or not all(
            isinstance(item, str) and item for item in assumptions
        ):
            raise MessageRejected(f"{label}.assumptions doit décrire les hypothèses.")
        is_future = values["target_at"] is not None
        expected_indoor_source = "ai_prediction" if is_future else "gridd_observation"
        expected_weather_source = "open_meteo_h1_forecast" if is_future else "open_meteo_current"
        if (
            values["indoor_temperature_source"] != expected_indoor_source
            or values["indoor_humidity_source"] != expected_indoor_source
            or values["outdoor_temperature_source"] != expected_weather_source
        ):
            raise MessageRejected(f"{label} ne respecte pas la provenance des entrées HVAC.")
        occupancy = values["occupancy"]
        if occupancy is not None and cls._finite_number(occupancy, f"{label}.occupancy") < 0:
            raise MessageRejected(f"{label}.occupancy ne peut pas être négative.")
        if not isinstance(values["weather_at"], str):
            raise MessageRejected(f"{label}.weather_at doit être une date ISO 8601 UTC.")
        for field in ("weather_at", "target_at"):
            timestamp = values[field]
            if timestamp is not None:
                cls._utc_datetime(timestamp, f"{label}.{field}")

    @classmethod
    def _validated_weather_snapshot(cls, payload):
        if not isinstance(payload, dict):
            raise MessageRejected("Le payload météo doit être un objet.")
        missing = cls.WEATHER_SNAPSHOT_FIELDS.difference(payload)
        if missing:
            raise MessageRejected(
                f"Champs manquants dans l'instantané météo : {', '.join(sorted(missing))}."
            )

        snapshot_id = payload["weather_snapshot_id"]
        if isinstance(snapshot_id, bool) or not isinstance(snapshot_id, int) or snapshot_id <= 0:
            raise MessageRejected("weather_snapshot_id doit être un entier positif.")

        try:
            event_id = str(UUID(payload["weather_snapshot_event_id"]))
        except (AttributeError, TypeError, ValueError) as exc:
            raise MessageRejected("weather_snapshot_event_id doit être un UUID valide.") from exc

        if payload["provider"] != "open-meteo":
            raise MessageRejected("provider météo invalide.")
        generated_at = cls._utc_datetime(payload["generated_at"], "generated_at")
        current_at = cls._utc_datetime(payload["current_at"], "current_at")
        forecast_h1_at = cls._utc_datetime(payload["forecast_h1_at"], "forecast_h1_at")
        if forecast_h1_at <= current_at or forecast_h1_at <= generated_at:
            raise MessageRejected("forecast_h1_at doit être postérieur à current_at et generated_at.")

        current_humidity = cls._finite_number(
            payload["current_relative_humidity_percent"],
            "current_relative_humidity_percent",
        )
        forecast_humidity = cls._finite_number(
            payload["forecast_h1_relative_humidity_percent"],
            "forecast_h1_relative_humidity_percent",
        )
        if not 0 <= current_humidity <= 100 or not 0 <= forecast_humidity <= 100:
            raise MessageRejected("L'humidité météo doit être comprise entre 0 et 100.")

        return {
            "weather_snapshot_id": snapshot_id,
            "weather_snapshot_event_id": event_id,
            "generated_at": generated_at.isoformat(),
            "provider": "open-meteo",
            "current_at": current_at.isoformat(),
            "current_temperature_c": cls._finite_number(
                payload["current_temperature_c"],
                "current_temperature_c",
            ),
            "current_relative_humidity_percent": current_humidity,
            "forecast_h1_at": forecast_h1_at.isoformat(),
            "forecast_h1_temperature_c": cls._finite_number(
                payload["forecast_h1_temperature_c"],
                "forecast_h1_temperature_c",
            ),
            "forecast_h1_relative_humidity_percent": forecast_humidity,
        }

    @classmethod
    def _validated_prediction(cls, payload):
        if not isinstance(payload, dict):
            raise MessageRejected("Le payload de prédiction doit être un objet.")
        missing = cls.PREDICTION_FIELDS.difference(payload)
        if missing:
            raise MessageRejected(
                f"Champs manquants dans la prédiction persistée : {', '.join(sorted(missing))}."
            )

        prediction_id = payload["prediction_id"]
        if isinstance(prediction_id, bool) or not isinstance(prediction_id, int) or prediction_id <= 0:
            raise MessageRejected("prediction_id doit être un entier positif.")

        try:
            prediction_event_id = str(UUID(payload["prediction_event_id"]))
        except (AttributeError, TypeError, ValueError) as exc:
            raise MessageRejected("prediction_event_id doit être un UUID valide.") from exc

        zone_code = payload["zone_code"]
        if not isinstance(zone_code, str) or zone_code not in GRIDD_ZONE_CODES:
            raise MessageRejected("zone_code ne correspond pas à une zone GRIDD connue.")

        generated_at = cls._utc_datetime(payload["generated_at"], "generated_at")
        target_at = cls._utc_datetime(payload["target_at"], "target_at")
        if target_at <= generated_at:
            raise MessageRejected("target_at doit être postérieur à generated_at.")

        model_version = payload["model_version"]
        if (
            not isinstance(model_version, str)
            or not model_version.strip()
            or len(model_version.strip()) > 255
        ):
            raise MessageRejected("model_version doit contenir de 1 à 255 caractères.")

        prediction_mode = payload["prediction_mode"]
        if not isinstance(prediction_mode, str) or prediction_mode not in cls.PREDICTION_MODES:
            raise MessageRejected("prediction_mode doit être experimental ou operational.")

        return {
            "prediction_id": prediction_id,
            "prediction_event_id": prediction_event_id,
            "zone_code": zone_code,
            "generated_at": generated_at.isoformat(),
            "target_at": target_at.isoformat(),
            "predicted_temperature_c": cls._finite_number(
                payload["predicted_temperature_c"], "predicted_temperature_c"
            ),
            "predicted_humidity_percent": cls._finite_number(
                payload["predicted_humidity_percent"], "predicted_humidity_percent"
            ),
            "model_version": model_version.strip(),
            "prediction_mode": prediction_mode,
        }

    @staticmethod
    def _utc_datetime(value, label):
        if not isinstance(value, str):
            raise MessageRejected(f"{label} doit être une date ISO 8601 UTC.")
        parsed = parse_datetime(value)
        if (
            parsed is None
            or not is_aware(parsed)
            or parsed.utcoffset() != timedelta(0)
        ):
            raise MessageRejected(f"{label} doit être une date ISO 8601 UTC.")
        return parsed

    @staticmethod
    def _finite_number(value, label):
        if isinstance(value, bool) or not isinstance(value, Real):
            raise MessageRejected(f"{label} doit être une valeur numérique.")
        try:
            converted = float(value)
        except (OverflowError, ValueError) as exc:
            raise MessageRejected(f"{label} doit être une valeur finie.") from exc
        if not math.isfinite(converted):
            raise MessageRejected(f"{label} doit être une valeur finie.")
        return converted

    @classmethod
    def coalesce(cls, observations, now=None):
        """Mesures à diffuser pour un lot.

        Les mesures récentes sont toutes gardées (graphiques en direct). Les
        anciennes (rattrapage d'un arriéré) sont réduites à la plus récente
        par capteur et par mesure : diffuser des milliers de valeurs passées
        saturait les files des navigateurs (« channels over capacity ») sans
        rien apporter à l'affichage.
        """
        limit = (now or utc_now()) - cls.LIVE_WINDOW
        fresh, latest = [], {}
        for payload in observations:
            moment = parse_datetime(payload.get("observed_at") or payload.get("received_at") or "")
            if moment is not None and moment >= limit:
                fresh.append(payload)
                continue
            key = (payload.get("zone_code"), payload.get("sensor"), payload.get("type"))
            known = latest.get(key)
            if known is None or (payload.get("observed_at") or "") >= (known.get("observed_at") or ""):
                latest[key] = payload
        return [*latest.values(), *fresh]

    def alerts_changed(self):
        self._changed("alerts")

    def zones_changed(self):
        self._changed("zones")

    def _changed(self, kind):
        # Une rafale de changements (ex. 90 alerts.changed en 20 s) ne donne
        # qu'une lecture en base et une diffusion par lot.
        if self._batching:
            self._pending.add(kind)
        else:
            self._broadcast(kind)

    def _broadcast(self, kind):
        if kind == "alerts":
            self._relay(self._snapshots.alerts, self._broadcaster.alerts_changed)
        else:
            self._relay(self._snapshots.zones, self._broadcaster.zones_changed)

    @staticmethod
    def _relay(read, broadcast):
        try:
            payload = read()
        except Exception:
            # Base indisponible : les navigateurs se resynchroniseront à la
            # prochaine connexion (snapshot) ou au prochain changement.
            logger.exception("Lecture impossible pour la diffusion temps réel.")
            return
        broadcast(payload)
