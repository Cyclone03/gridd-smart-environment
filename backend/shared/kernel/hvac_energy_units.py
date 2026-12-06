import math
from numbers import Real


_COMPONENT_FIELDS = {
    "fan_power_kw": "fan_power_w",
    "compressor_power_kw": "compressor_power_w",
    "auxiliary_power_kw": "auxiliary_power_w",
    "condensate_pan_power_kw": "condensate_pan_power_w",
}


def normalize_hvac_estimate_units(payload):
    """Convert persisted legacy kW/kWh estimate values to the W/Wh contract."""
    if not isinstance(payload, dict):
        return payload

    normalized = dict(payload)
    for variant in ("current", "future_h1"):
        values = normalized.get(variant)
        if isinstance(values, dict):
            normalized[variant] = _normalize_variant(values)
    return normalized


def _normalize_variant(values):
    normalized = dict(values)
    _convert_field(normalized, "estimated_power_kw", "estimated_power_w")
    _convert_field(normalized, "estimated_energy_kwh", "estimated_energy_wh")
    _convert_field(normalized, "partial_subtotal_power_kw", "partial_subtotal_power_w")
    _convert_field(normalized, "partial_subtotal_energy_kwh", "partial_subtotal_energy_wh")

    components = normalized.get("components")
    if isinstance(components, dict):
        components = dict(components)
        for legacy_name, watts_name in _COMPONENT_FIELDS.items():
            if legacy_name not in components:
                continue
            legacy_value = components[legacy_name]
            watts = (
                None
                if legacy_value is None
                else _finite_number(
                    _finite_number(legacy_value, f"components.{legacy_name}") * 1000,
                    f"components.{watts_name}",
                )
            )
            if watts_name in components:
                current_value = components[watts_name]
                if current_value is None and watts is None:
                    matches = True
                elif current_value is None or watts is None:
                    matches = False
                else:
                    existing = _finite_number(current_value, f"components.{watts_name}")
                    matches = math.isclose(existing, watts, rel_tol=1e-9, abs_tol=1e-9)
                if not matches:
                    raise ValueError(f"Conflicting legacy and current values for {watts_name}.")
            else:
                components[watts_name] = watts
            del components[legacy_name]
        normalized["components"] = components

    if "included_components" in normalized:
        normalized["included_components"] = _rename_list(
            normalized["included_components"],
            _COMPONENT_FIELDS,
        )
    if "component_unavailable" in normalized:
        normalized["component_unavailable"] = _rename_mapping(
            normalized["component_unavailable"],
            _COMPONENT_FIELDS,
        )
    return normalized


def _convert_field(values, legacy_name, current_name):
    if legacy_name not in values:
        return
    converted = _finite_number(
        _finite_number(values[legacy_name], legacy_name) * 1000,
        current_name,
    )
    if current_name in values:
        existing = _finite_number(values[current_name], current_name)
        if not math.isclose(existing, converted, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"Conflicting legacy and current values for {current_name}.")
    else:
        values[current_name] = converted
    del values[legacy_name]


def _rename_list(value, field_names):
    if not isinstance(value, list):
        return value
    renamed = [field_names.get(item, item) for item in value]
    if len(renamed) != len(set(renamed)):
        raise ValueError("Legacy component names conflict with current component names.")
    return renamed


def _rename_mapping(value, field_names):
    if not isinstance(value, dict):
        return value
    renamed = {}
    for name, reason in value.items():
        current_name = field_names.get(name, name)
        if current_name in renamed:
            raise ValueError("Legacy component names conflict with current component names.")
        renamed[current_name] = reason
    return renamed


def _finite_number(value, name):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")
    return float(value)
