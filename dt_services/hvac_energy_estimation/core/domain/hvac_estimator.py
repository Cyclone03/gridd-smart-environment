import math

from .formula_units_unresolved import HVACFormulaUnitsUnresolved
from .hvac_estimate import HVACEstimate
from .hvac_parameters import HVACParameters
from .temperature import celsius_to_fahrenheit, wet_bulb_celsius

CFM_TO_M3_S = 0.00047194745


def estimate_hvac(
    *,
    indoor_dry_bulb_c: float,
    indoor_relative_humidity_percent: float,
    outdoor_dry_bulb_c: float,
    occupancy: float | None = None,
    duration_hours: float,
    parameters: HVACParameters,
    allow_partial: bool = False,
) -> HVACEstimate:
    """Estimate only non-negative, computable components, never an unresolved total.

    ``airflow_cfm`` is Vdot for the fan equation. ``reference_airflow_cfm`` is
    the separate v reference used by the capacity correction. The notebook's
    v=400 interpretation is a scenario assumption; the source notebook is not
    available here to verify that mapping. ``occupancy`` is validated when
    supplied but never gates HVAC operation.
    """
    _finite(indoor_dry_bulb_c, "indoor_dry_bulb_c")
    _finite(outdoor_dry_bulb_c, "outdoor_dry_bulb_c")
    if occupancy is not None:
        _finite(occupancy, "occupancy")
        if occupancy < 0:
            raise ValueError("occupancy must not be negative.")
    _finite(duration_hours, "duration_hours")
    _finite(parameters.airflow_cfm, "airflow_cfm")
    if duration_hours <= 0:
        raise ValueError("duration_hours must be greater than zero.")
    if parameters.airflow_cfm <= 0:
        raise ValueError("HVAC airflow must be greater than zero.")
    if parameters.mode not in ("heating", "cooling"):
        raise ValueError("mode must be heating or cooling.")
    if parameters.reference_airflow_cfm is not None:
        _finite(parameters.reference_airflow_cfm, "reference_airflow_cfm")
        if parameters.reference_airflow_cfm <= 0:
            raise ValueError("reference_airflow_cfm must be greater than zero.")

    indoor_wet_bulb_c = wet_bulb_celsius(indoor_dry_bulb_c, indoor_relative_humidity_percent)
    indoor_wet_bulb_f = celsius_to_fahrenheit(indoor_wet_bulb_c)
    outdoor_dry_bulb_f = celsius_to_fahrenheit(outdoor_dry_bulb_c)
    component_unavailable = {}
    fan_power_w = None
    fan_power_kw = None
    try:
        fan_power_w = _fan_power_w_from_airflow_cfm(parameters.airflow_cfm)
        if math.isfinite(fan_power_w) and fan_power_w >= 0:
            fan_power_kw = watts_to_kw(fan_power_w)
        else:
            fan_power_w = None
            component_unavailable["fan_power_w"] = "negative_or_non_finite_result"
    except (OverflowError, ValueError):
        component_unavailable["fan_power_w"] = "formula_out_of_range"

    compressor_power_kw = None
    auxiliary_power_kw = None
    if parameters.reference_airflow_cfm is None:
        component_unavailable["compressor_power_w"] = "reference_v_airflow_unresolved"
        component_unavailable["auxiliary_power_w"] = "compressor_power_unavailable"
    else:
        rated_airflow_cfm = 80.0 * parameters.airflow_cfm / 480.0
        if rated_airflow_cfm <= 0:
            component_unavailable["compressor_power_w"] = "rated_airflow_invalid"
        else:
            airflow_ratio = parameters.airflow_cfm / rated_airflow_cfm
            reference_airflow_ratio = parameters.reference_airflow_cfm / rated_airflow_cfm
            try:
                gross_power = (
                    _gross_heating_power(
                        indoor_wet_bulb_f,
                        outdoor_dry_bulb_f,
                        airflow_ratio,
                        reference_airflow_ratio,
                    )
                    if parameters.mode == "heating"
                    else _gross_cooling_power(
                        indoor_wet_bulb_f,
                        outdoor_dry_bulb_f,
                        airflow_ratio,
                        reference_airflow_ratio,
                    )
                )
                defrost_factor = min(max(0.134 - 0.003 * outdoor_dry_bulb_f, 0.0), 0.08)
                if parameters.mode == "heating":
                    gross_power *= 1.0 - 0.3 * defrost_factor
                if math.isfinite(gross_power) and gross_power >= 0:
                    compressor_power_kw = gross_power
                else:
                    component_unavailable["compressor_power_w"] = "negative_or_non_finite_result"
            except (OverflowError, ValueError, ZeroDivisionError):
                component_unavailable["compressor_power_w"] = "formula_singular_or_out_of_range"

            if compressor_power_kw is None or fan_power_kw is None:
                component_unavailable["auxiliary_power_w"] = "required_component_unavailable"
            else:
                required_auxiliary = _auxiliary_power_kw(
                    mode=parameters.mode,
                    indoor_wet_bulb_f=indoor_wet_bulb_f,
                    outdoor_dry_bulb_f=outdoor_dry_bulb_f,
                    gross_compressor_power_kw=compressor_power_kw,
                    fan_power_kw=fan_power_kw,
                )
                if math.isfinite(required_auxiliary) and required_auxiliary >= 0:
                    auxiliary_power_kw = required_auxiliary
                else:
                    component_unavailable["auxiliary_power_w"] = "negative_or_non_finite_result"

    condensate_pan_power_kw = 0.150 if outdoor_dry_bulb_c < 0 else 0.0
    included_powers = [
        power
        for power in (
            fan_power_kw,
            compressor_power_kw,
            auxiliary_power_kw,
            condensate_pan_power_kw,
        )
        if power is not None
    ]
    partial_power_kw = _sum_power_kw(*included_powers)
    partial_power_w = kilowatts_to_watts(partial_power_kw)
    estimate = HVACEstimate(
        wet_bulb_temperature_c=indoor_wet_bulb_c,
        wet_bulb_temperature_f=indoor_wet_bulb_f,
        outdoor_temperature_f=outdoor_dry_bulb_f,
        fan_power_w=fan_power_w,
        compressor_power_w=(
            kilowatts_to_watts(compressor_power_kw)
            if compressor_power_kw is not None
            else None
        ),
        auxiliary_power_w=(
            kilowatts_to_watts(auxiliary_power_kw)
            if auxiliary_power_kw is not None
            else None
        ),
        condensate_pan_power_w=kilowatts_to_watts(condensate_pan_power_kw),
        partial_power_w=partial_power_w,
        partial_energy_wh=energy_wh_from_power(partial_power_w, duration_hours),
        duration_hours=duration_hours,
        component_unavailable=component_unavailable,
    )
    if not allow_partial:
        raise HVACFormulaUnitsUnresolved(
            "A partial component subtotal was calculated, but a validated total "
            "cannot be published: the additive 0.001 term has no confirmed "
            "meaning or unit. v=400 CFM reference and Vdot=480 CFM are used "
            "only as explicit scenario assumptions."
        )
    return estimate


def airflow_cfm_to_m3_s(airflow_cfm: float) -> float:
    _finite(airflow_cfm, "airflow_cfm")
    if airflow_cfm < 0:
        raise ValueError("airflow_cfm must not be negative.")
    return airflow_cfm * CFM_TO_M3_S


def _fan_power_w_from_airflow_cfm(airflow_cfm: float) -> float:
    volume_flow_m3_s = airflow_cfm_to_m3_s(airflow_cfm)
    return 22.48 * (volume_flow_m3_s / 0.3) ** 2.75


def _auxiliary_power_kw(
    *,
    mode: str,
    indoor_wet_bulb_f: float,
    outdoor_dry_bulb_f: float,
    gross_compressor_power_kw: float,
    fan_power_kw: float,
) -> float:
    required_auxiliary_kw = 0.08 * (indoor_wet_bulb_f - outdoor_dry_bulb_f)
    if mode == "heating":
        required_auxiliary_kw -= gross_compressor_power_kw + fan_power_kw
    else:
        required_auxiliary_kw -= gross_compressor_power_kw
        required_auxiliary_kw += fan_power_kw
    return required_auxiliary_kw


def _sum_power_kw(*powers_kw: float) -> float:
    if not all(math.isfinite(power) and power >= 0 for power in powers_kw):
        raise ValueError("HVAC powers must be finite and non-negative.")
    return sum(powers_kw)


def _gross_cooling_power(temperature_f: float, outdoor_f: float, x: float, x400: float) -> float:
    a = -3.4 + 0.1 * temperature_f - 0.001 * temperature_f**2 - 0.008 * outdoor_f + 0.0002 * outdoor_f**2 - 0.0001 * temperature_f * outdoor_f
    b = 1.1 - 0.1 * x - 0.004 * x**2
    c = -1.0 - 0.018 * outdoor_f + 0.0002 * outdoor_f**2
    d = 1.1 - 0.1 * x400 - 0.004 * x400**2
    e = 3.7 - 0.1 * temperature_f - 0.0009 * temperature_f**2 + 0.006 * outdoor_f - 0.00001 * outdoor_f**2 - 0.0001 * temperature_f * outdoor_f
    f = 0.7 + 0.4 * x - 0.2 * x**2
    g = -7.2 - 0.00001 * outdoor_f**2 - 0.003 * outdoor_f
    h = 0.7 + 0.4 * x400 - 0.1 * x400**2
    return 1.43 * _ratio_product(a, b, c, d, e, f, g, h)


def _gross_heating_power(temperature_f: float, outdoor_f: float, x: float, x400: float) -> float:
    a = 0.7 + 0.004 * temperature_f + 0.0001 * temperature_f**2 - 0.006 * outdoor_f + 0.0001 * outdoor_f**2 - 0.0002 * temperature_f * outdoor_f
    b = 2.2 - 1.9 * x + 0.8 * x**2
    c = 1.7 - 0.03 * outdoor_f + 0.0001 * outdoor_f**2
    d = 2.2 - 1.9 * x400 + 0.8 * x400**2
    e = 0.6 - 0.0007 * temperature_f - 0.00001 * temperature_f**2 + 0.009 * outdoor_f + 0.00005 * outdoor_f**2 - 0.000006 * temperature_f * outdoor_f
    f = 0.7 + 0.5 * x - 0.2 * x**2
    g = -0.5 + 0.009 * outdoor_f + 0.00005 * outdoor_f**2
    h = 0.7 + 0.5 * x400 - 0.2 * x400**2
    return 2.67 * _ratio_product(a, b, c, d, e, f, g, h)


def _ratio_product(a, b, c, d, e, f, g, h) -> float:
    if c == 0 or d == 0 or g == 0 or h == 0:
        raise ValueError("A gross-power correction denominator is zero.")
    return ((a * b) / (c * d)) * ((e * f) / (g * h))


def _finite(value: float, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")


def watts_to_kw(power_w: float) -> float:
    _finite(power_w, "power_w")
    return power_w / 1000.0


def kilowatts_to_watts(power_kw: float) -> float:
    _finite(power_kw, "power_kw")
    return power_kw * 1000.0


def energy_wh_from_power(power_w: float, duration_hours: float) -> float:
    _finite(power_w, "power_w")
    _finite(duration_hours, "duration_hours")
    if power_w < 0 or duration_hours <= 0:
        raise ValueError("Power must not be negative and duration must be positive.")
    return power_w * duration_hours
