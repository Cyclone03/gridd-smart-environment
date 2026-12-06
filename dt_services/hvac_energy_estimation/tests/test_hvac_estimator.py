from unittest.mock import patch

from django.test import SimpleTestCase

from dt_services.hvac_energy_estimation.core.domain.formula_units_unresolved import HVACFormulaUnitsUnresolved
from dt_services.hvac_energy_estimation.core.domain.hvac_estimator import (
    HVACParameters,
    _auxiliary_power_kw,
    _fan_power_w_from_airflow_cfm,
    _sum_power_kw,
    airflow_cfm_to_m3_s,
    energy_wh_from_power,
    estimate_hvac,
    kilowatts_to_watts,
    watts_to_kw,
)
from dt_services.hvac_energy_estimation.core.domain.temperature import (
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
            "parameters": HVACParameters(
                airflow_cfm=480,
                mode="heating",
                reference_airflow_cfm=400,
            ),
        }

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=1.0)
    def test_occupied_estimate_is_blocked_by_unresolved_pdf_power_units(
        self,
        _heating_power,
    ):
        with self.assertRaisesRegex(HVACFormulaUnitsUnresolved, "0.001 term"):
            estimate_hvac(**self.inputs)

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=1.0)
    def test_unknown_occupancy_does_not_disable_partial_components(self, _heating_power):
        estimate = estimate_hvac(
            **{**self.inputs, "occupancy": None},
            allow_partial=True,
        )
        self.assertIsNotNone(estimate.fan_power_w)
        self.assertIsNotNone(estimate.compressor_power_w)
        self.assertEqual(estimate.status, "partial")
        self.assertFalse(hasattr(estimate, "total_power_kw"))
        self.assertFalse(hasattr(estimate, "energy_kwh"))
        self.assertGreater(estimate.partial_energy_wh, 0)

    def test_documented_fan_specific_power_converts_watts_to_kilowatts(self):
        power_w = 0.281 * 480
        power_kw = watts_to_kw(power_w)
        self.assertAlmostEqual(power_w, 134.88)
        self.assertAlmostEqual(power_kw, 0.13488)

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=1.0)
    def test_calculated_component_outputs_are_normalized_to_watts(self, _heating_power):
        estimate = estimate_hvac(**self.inputs, allow_partial=True)
        self.assertAlmostEqual(estimate.compressor_power_w, 996.7)
        self.assertEqual(estimate.condensate_pan_power_w, 0.0)
        self.assertAlmostEqual(
            estimate.partial_power_w,
            sum(
                component
                for component in (
                    estimate.fan_power_w,
                    estimate.compressor_power_w,
                    estimate.auxiliary_power_w,
                    estimate.condensate_pan_power_w,
                )
                if component is not None
            ),
        )
        self.assertAlmostEqual(
            estimate.partial_energy_wh,
            estimate.partial_power_w * estimate.duration_hours,
        )

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=1.0)
    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._auxiliary_power_kw", return_value=0.3)
    def test_condensate_pan_kilowatts_are_normalized_to_150_watts(
        self,
        _auxiliary_power,
        _heating_power,
    ):
        estimate = estimate_hvac(
            **{**self.inputs, "outdoor_dry_bulb_c": -1},
            allow_partial=True,
        )
        self.assertEqual(estimate.condensate_pan_power_w, 150.0)

    def test_kilowatts_are_converted_to_watts_and_energy_to_watt_hours(self):
        self.assertEqual(kilowatts_to_watts(2.4), 2400.0)
        self.assertEqual(energy_wh_from_power(2400.0, 1.5), 3600.0)

    def test_airflow_cfm_converts_to_cubic_metres_per_second(self):
        self.assertAlmostEqual(airflow_cfm_to_m3_s(480), 480 * 0.00047194745)

    def test_fan_formula_uses_converted_airflow_and_returns_watts(self):
        airflow_m3_s = 480 * 0.00047194745
        expected_power_w = 22.48 * (airflow_m3_s / 0.3) ** 2.75
        fan_power_w = _fan_power_w_from_airflow_cfm(480)
        self.assertAlmostEqual(fan_power_w, expected_power_w)
        self.assertAlmostEqual(watts_to_kw(fan_power_w), expected_power_w / 1000)

    def test_auxiliary_power_uses_fan_power_in_kw_for_both_modes(self):
        shared = {
            "indoor_wet_bulb_f": 60.0,
            "outdoor_dry_bulb_f": 40.0,
            "gross_compressor_power_kw": 1.0,
            "fan_power_kw": 0.02,
        }
        self.assertAlmostEqual(
            _auxiliary_power_kw(mode="heating", **shared),
            0.08 * 20 - 1.0 - 0.02,
        )
        self.assertAlmostEqual(
            _auxiliary_power_kw(mode="cooling", **shared),
            0.08 * 20 - 1.0 + 0.02,
        )

    def test_known_power_components_are_added_without_unknown_001_term(self):
        self.assertAlmostEqual(_sum_power_kw(1.0, 0.02, 0.3, 0.15), 1.47)

    def test_negative_calculated_power_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "non-negative"):
            _sum_power_kw(1.0, -0.02)

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=-1.0)
    def test_negative_compressor_power_is_unavailable_not_clamped(self, _heating_power):
        estimate = estimate_hvac(**self.inputs, allow_partial=True)
        self.assertIsNone(estimate.compressor_power_w)
        self.assertIsNone(estimate.auxiliary_power_w)
        self.assertEqual(
            estimate.component_unavailable["compressor_power_w"],
            "negative_or_non_finite_result",
        )

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=0.0)
    def test_negative_auxiliary_power_is_unavailable_not_clamped(self, _heating_power):
        estimate = estimate_hvac(
            **{
                **self.inputs,
                "indoor_dry_bulb_c": 10.0,
                "outdoor_dry_bulb_c": 20.0,
            },
            allow_partial=True,
        )
        self.assertEqual(estimate.compressor_power_w, 0.0)
        self.assertIsNone(estimate.auxiliary_power_w)
        self.assertEqual(
            estimate.component_unavailable["auxiliary_power_w"],
            "negative_or_non_finite_result",
        )

    @patch("dt_services.hvac_energy_estimation.core.domain.hvac_estimator._gross_heating_power", return_value=1.0)
    def test_capacity_correction_uses_airflow_ratios_not_motor_speed(
        self,
        heating_power,
    ):
        with self.assertRaises(HVACFormulaUnitsUnresolved):
            estimate_hvac(
                **{
                    **self.inputs,
                    "parameters": HVACParameters(
                        airflow_cfm=480,
                        mode="heating",
                        reference_airflow_cfm=400,
                    ),
                }
            )

        self.assertEqual(heating_power.call_args.args[2:], (6.0, 5.0))

    def test_missing_or_invalid_equipment_parameters_fail_explicitly(self):
        with self.assertRaises(ValueError):
            estimate_hvac(**{**self.inputs, "parameters": HVACParameters(0, "heating")})

    def test_duration_must_be_positive(self):
        with self.assertRaises(ValueError):
            estimate_hvac(**{**self.inputs, "duration_hours": 0})
