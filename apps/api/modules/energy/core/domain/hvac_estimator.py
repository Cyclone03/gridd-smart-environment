import math

from .formula_units_unresolved import HVACFormulaUnitsUnresolved
from .hvac_estimate import HVACEstimate
from .hvac_parameters import HVACParameters
from .temperature import celsius_to_fahrenheit, wet_bulb_celsius


def estimate_hvac(
    *,
    indoor_dry_bulb_c: float,
    indoor_relative_humidity_percent: float,
    outdoor_dry_bulb_c: float,
    occupancy: float,
    duration_hours: float,
    parameters: HVACParameters,
) -> HVACEstimate:
    """Apply the HVAC equations transcribed from ConsoEnergyFiche.pdf.

    Occupied-zone results are blocked until the PDF's fan-power equations and
    power units are reconciled with its stated specific power.
    """
    _finite(indoor_dry_bulb_c, "indoor_dry_bulb_c")
    _finite(outdoor_dry_bulb_c, "outdoor_dry_bulb_c")
    _finite(occupancy, "occupancy")
    _finite(duration_hours, "duration_hours")
    _finite(parameters.airflow_cfm, "airflow_cfm")
    if occupancy < 0:
        raise ValueError("occupancy must not be negative.")
    if duration_hours <= 0:
        raise ValueError("duration_hours must be greater than zero.")
    if parameters.airflow_cfm <= 0:
        raise ValueError("HVAC airflow must be greater than zero.")
    if parameters.mode not in ("heating", "cooling"):
        raise ValueError("mode must be heating or cooling.")

    indoor_wet_bulb_c = wet_bulb_celsius(indoor_dry_bulb_c, indoor_relative_humidity_percent)
    indoor_wet_bulb_f = celsius_to_fahrenheit(indoor_wet_bulb_c)
    outdoor_dry_bulb_f = celsius_to_fahrenheit(outdoor_dry_bulb_c)
    if occupancy < 1:
        return HVACEstimate(
            wet_bulb_temperature_c=indoor_wet_bulb_c,
            wet_bulb_temperature_f=indoor_wet_bulb_f,
            outdoor_temperature_f=outdoor_dry_bulb_f,
            fan_power_kw=0.0,
            compressor_power_kw=0.0,
            auxiliary_power_kw=0.0,
            condensate_pan_power_kw=0.0,
            total_power_kw=0.0,
            energy_kwh=energy_kwh_from_power(0.0, duration_hours),
            duration_hours=duration_hours,
        )

    rated_airflow_cfm = 80.0 * parameters.airflow_cfm / 480.0
    if rated_airflow_cfm == 0:
        raise ValueError("The PDF fan equation has a zero rated-airflow denominator.")

    airflow_ratio = parameters.airflow_cfm / rated_airflow_cfm
    reference_airflow_ratio = 400.0 / rated_airflow_cfm
    fan_power = 22.48 * rated_airflow_cfm**2.75

    gross_cooling = _gross_cooling_power(
        indoor_wet_bulb_f,
        outdoor_dry_bulb_f,
        airflow_ratio,
        reference_airflow_ratio,
    )
    gross_heating = _gross_heating_power(
        indoor_wet_bulb_f,
        outdoor_dry_bulb_f,
        airflow_ratio,
        reference_airflow_ratio,
    )

    defrost_factor = min(max(0.134 - 0.003 * outdoor_dry_bulb_f, 0.0), 0.08)
    gross_internal_heating = gross_heating * (1.0 - 0.3 * defrost_factor)
    compressor_power = gross_internal_heating if parameters.mode == "heating" else gross_cooling

    condensate_pan_power = 0.150 if outdoor_dry_bulb_c < 0 else 0.0
    if parameters.mode == "heating":
        required_auxiliary = (
            0.08 * (indoor_wet_bulb_f - outdoor_dry_bulb_f)
            - gross_internal_heating
            - fan_power
        )
    else:
        required_auxiliary = (
            0.08 * (indoor_wet_bulb_f - outdoor_dry_bulb_f)
            - gross_cooling
            + fan_power
        )
    auxiliary_power = max(0.0, required_auxiliary)
    total_power = (
        compressor_power + fan_power + auxiliary_power + condensate_pan_power + 0.001
        if occupancy >= 1
        else 0.0
    )
    values = (fan_power, compressor_power, auxiliary_power, condensate_pan_power, total_power)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("The HVAC equations produced a non-finite power.")

    raise HVACFormulaUnitsUnresolved(
        "ConsoEnergyFiche.pdf does not reconcile P_fan=22.48*(80*Vdot_actual/480)^2.75 "
        f"with its stated specific power of 0.281 W/cfm "
        f"({watts_to_kw(0.281 * parameters.airflow_cfm)} kW at "
        f"{parameters.airflow_cfm} cfm), and does not specify the "
        "power units for the fan, compressor, or auxiliary equations. The PDF "
        "uses airflow Vdot; motor_speed is not part of this equation."
    )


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


def energy_kwh_from_power(power_kw: float, duration_hours: float) -> float:
    _finite(power_kw, "power_kw")
    _finite(duration_hours, "duration_hours")
    if power_kw < 0 or duration_hours <= 0:
        raise ValueError("Power must not be negative and duration must be positive.")
    return power_kw * duration_hours
