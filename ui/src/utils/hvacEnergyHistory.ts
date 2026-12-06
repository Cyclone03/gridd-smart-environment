type NormalizationResult = { value: unknown; reason: string | null };

const LEGACY_UNIT_FIELDS = [
  ["estimated_power_kw", "estimated_power_w"],
  ["estimated_energy_kwh", "estimated_energy_wh"],
  ["partial_subtotal_power_kw", "partial_subtotal_power_w"],
  ["partial_subtotal_energy_kwh", "partial_subtotal_energy_wh"],
] as const;

const LEGACY_COMPONENT_FIELDS = {
  fan_power_kw: "fan_power_w",
  compressor_power_kw: "compressor_power_w",
  auxiliary_power_kw: "auxiliary_power_w",
  condensate_pan_power_kw: "condensate_pan_power_w",
} as const;

export function normalizeLegacyHVACEnergyEstimate(value: unknown): NormalizationResult {
  if (!isRecord(value)) return { value, reason: null };
  const normalized: Record<string, unknown> = { ...value };

  for (const variant of ["current", "future_h1"] as const) {
    if (!isRecord(normalized[variant])) continue;
    const result = normalizeLegacyVariant(normalized[variant]);
    if (result.reason) return { value, reason: `${variant}: ${result.reason}` };
    normalized[variant] = result.value;
  }

  return { value: normalized, reason: null };
}

function normalizeLegacyVariant(value: Record<string, unknown>): {
  value: Record<string, unknown>;
  reason: string | null;
} {
  const normalized = { ...value };
  for (const [legacyName, currentName] of LEGACY_UNIT_FIELDS) {
    if (!(legacyName in normalized)) continue;
    const legacyValue = finiteNumber(normalized[legacyName]);
    if (legacyValue === null) return { value, reason: `${legacyName} n’est pas un nombre fini.` };
    const converted = legacyValue * 1000;
    if (!Number.isFinite(converted)) return { value, reason: `${legacyName} dépasse la plage numérique.` };

    if (currentName in normalized) {
      const currentValue = finiteNumber(normalized[currentName]);
      if (currentValue === null || !nearlyEqual(currentValue, converted)) {
        return { value, reason: `${legacyName} contredit ${currentName}.` };
      }
    } else {
      normalized[currentName] = converted;
    }
    delete normalized[legacyName];
  }

  if (isRecord(normalized.components)) {
    const components: Record<string, unknown> = { ...normalized.components };
    for (const [legacyName, currentName] of Object.entries(LEGACY_COMPONENT_FIELDS)) {
      if (!(legacyName in components)) continue;
      const legacyValue = components[legacyName];
      let converted: number | null;
      if (legacyValue === null) {
        converted = null;
      } else {
        const numericValue = finiteNumber(legacyValue);
        if (numericValue === null) {
          return { value, reason: `components.${legacyName} n’est pas un nombre fini.` };
        }
        converted = numericValue * 1000;
        if (!Number.isFinite(converted)) {
          return { value, reason: `components.${legacyName} dépasse la plage numérique.` };
        }
      }
      if (currentName in components) {
        const currentValue = components[currentName];
        const numericCurrent = finiteNumber(currentValue);
        const matches = converted === null
          ? currentValue === null
          : numericCurrent !== null && nearlyEqual(numericCurrent, converted);
        if (!matches) return { value, reason: `components.${legacyName} contredit components.${currentName}.` };
      } else {
        components[currentName] = converted;
      }
      delete components[legacyName];
    }
    normalized.components = components;
  }

  if (Array.isArray(normalized.included_components)) {
    const renamed = normalized.included_components.map((name) =>
      typeof name === "string" ? LEGACY_COMPONENT_FIELDS[name as keyof typeof LEGACY_COMPONENT_FIELDS] ?? name : name,
    );
    if (new Set(renamed).size !== renamed.length) {
      return { value, reason: "included_components contient des noms d’unités en conflit." };
    }
    normalized.included_components = renamed;
  }

  if (isRecord(normalized.component_unavailable)) {
    const renamed: Record<string, unknown> = {};
    for (const [name, reason] of Object.entries(normalized.component_unavailable)) {
      const currentName = LEGACY_COMPONENT_FIELDS[name as keyof typeof LEGACY_COMPONENT_FIELDS] ?? name;
      if (currentName in renamed) {
        return { value, reason: "component_unavailable contient des noms d’unités en conflit." };
      }
      renamed[currentName] = reason;
    }
    normalized.component_unavailable = renamed;
  }

  return { value: normalized, reason: null };
}

function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function nearlyEqual(left: number, right: number): boolean {
  return Math.abs(left - right) <= Math.max(1e-9, 1e-9 * Math.max(Math.abs(left), Math.abs(right)));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
