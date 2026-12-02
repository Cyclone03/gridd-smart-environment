LEGACY_UNSAFE_WARNINGS = (
    "fan_power_formula_conflicts_with_the_documented_specific_power",
    "hvac_power_units_require_equipment_owner_confirmation",
)


def suppress_legacy_unsafe_hvac_values(payload):
    warnings = payload.get("validation_warnings", [])
    if not any(
        warning.startswith(LEGACY_UNSAFE_WARNINGS)
        for warning in warnings
        if isinstance(warning, str)
    ):
        return payload

    safe_payload = dict(payload)
    safe_payload["validation_warnings"] = list(
        dict.fromkeys([*warnings, "official_pdf_power_units_unresolved"])
    )
    for variant in ("current", "future_h1"):
        if safe_payload[f"{variant}_status"] != "estimated":
            continue
        safe_payload[f"{variant}_status"] = "unavailable"
        safe_payload[f"{variant}_missing_inputs"] = list(
            dict.fromkeys(
                [
                    *safe_payload[f"{variant}_missing_inputs"],
                    "official_pdf_power_units_unresolved",
                ]
            )
        )
        safe_payload[variant] = None
    return safe_payload
