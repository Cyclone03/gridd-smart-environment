from unittest.mock import patch

from django.test import SimpleTestCase

from modules.energy.core.domain.hvac_estimator import (
    HVACParameters,
    energy_kwh_from_power,
    estimate_hvac,
    watts_to_kw,
)
from modules.energy.core.domain.formula_units_unresolved import HVACFormulaUnitsUnresolved
from modules.energy.core.domain.temperature import (
    celsius_difference_to_fahrenheit,
    celsius_to_fahrenheit,
    wet_bulb_celsius,
)


class TemperatureConversionTests(SimpleTestCase):
    def test_celsius_to_fahrenheit_examples(self):
        self.assertEqual(celsius_to_fahrenheit(0), 32)
        self.assertEqual(celsius_to_fahrenheit(20), 68)
        self.assertEqual(celsius_to_fahrenheit(25), 77)

    def test_temperature_difference_does_not_add_offset(self):
        self.assertEqual(celsius_difference_to_fahrenheit(10), 18)

    def test_wet_bulb_uses_dry_bulb_and_humidity(self):
        self.assertAlmostEqual(wet_bulb_celsius(20, 50), 13.7, delta=0.2)

    def test_wet_bulb_rejects_out_of_range_inputs(self):
        with self.assertRaises(ValueError):
            wet_bulb_celsius(20, 100)
        with self.assertRaises(ValueError):
            wet_bulb_celsius(-25, 50)


class HVACEstimatorTests(SimpleTestCase):
    def setUp(self):
        self.inputs = {
            "indoor_dry_bulb_c": 20,
            "indoor_relative_humidity_percent": 50,
            "outdoor_dry_bulb_c": 5,
            "occupancy": 1,
            "duration_hours": 1,
            "parameters": HVACParameters(airflow_cfm=480, mode="heating"),
        }

    def test_occupied_estimate_is_blocked_by_unresolved_pdf_power_units(self):
        with self.assertRaisesRegex(HVACFormulaUnitsUnresolved, "0.281 W/cfm"):
            estimate_hvac(**self.inputs)

    def test_zero_occupancy_uses_the_pdf_hvac_cutoff(self):
        estimate = estimate_hvac(**{**self.inputs, "occupancy": 0})
        self.assertEqual(estimate.total_power_kw, 0)
        self.assertEqual(estimate.energy_kwh, 0)
        self.assertEqual(estimate.fan_power_kw, 0)

    def test_documented_fan_specific_power_converts_watts_to_kilowatts(self):
        power_w = 0.281 * 480
        power_kw = watts_to_kw(power_w)
        self.assertAlmostEqual(power_w, 134.88)
        self.assertAlmostEqual(power_kw, 0.13488)

    def test_energy_conversion_uses_kilowatts_times_hours(self):
        self.assertAlmostEqual(energy_kwh_from_power(2.4, 1.5), 3.6)

    @patch("modules.energy.core.domain.hvac_estimator._gross_cooling_power", return_value=1.0)
    @patch("modules.energy.core.domain.hvac_estimator._gross_heating_power", return_value=1.0)
    def test_capacity_correction_uses_airflow_ratios_not_motor_speed(
        self,
        heating_power,
        cooling_power,
    ):
        with self.assertRaises(HVACFormulaUnitsUnresolved):
            estimate_hvac(
                **{
                    **self.inputs,
                    "parameters": HVACParameters(airflow_cfm=480, mode="heating"),
                }
            )

        self.assertEqual(heating_power.call_args.args[2:], (6.0, 5.0))
        self.assertEqual(cooling_power.call_args.args[2:], (6.0, 5.0))

    def test_missing_or_invalid_equipment_parameters_fail_explicitly(self):
        with self.assertRaises(ValueError):
            estimate_hvac(**{**self.inputs, "parameters": HVACParameters(0, "heating")})

    def test_duration_must_be_positive(self):
        with self.assertRaises(ValueError):
            estimate_hvac(**{**self.inputs, "duration_hours": 0})
