export type HVACEstimateValues = {
  estimated_power_kw: number;
  estimated_energy_kwh: number;
  duration_hours: number;
  indoor_wet_bulb_temperature_c: number;
  indoor_wet_bulb_temperature_f: number;
  outdoor_dry_bulb_temperature_f: number;
  occupancy: number;
  weather_at: string;
};

export interface HVACEnergyEstimate {
  hvac_energy_estimate_id: number;
  hvac_energy_estimate_event_id: string;
  zone_code: string;
  generated_at: string;
  calculation_mode: "experimental";
  current_status: "estimated" | "unavailable";
  current_missing_inputs: string[];
  current: HVACEstimateValues | null;
  future_h1_status: "estimated" | "unavailable";
  future_h1_missing_inputs: string[];
  future_h1: HVACEstimateValues | null;
  validation_warnings: string[];
}

const ISO_TIMESTAMP_WITH_OFFSET =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00))$/;
const UUID = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;
const VALUE_FIELDS = [
  "estimated_power_kw",
  "estimated_energy_kwh",
  "duration_hours",
  "indoor_wet_bulb_temperature_c",
  "indoor_wet_bulb_temperature_f",
  "outdoor_dry_bulb_temperature_f",
  "occupancy",
] as const;

export function parseHVACEnergyEstimateData(value: unknown): HVACEnergyEstimate | null {
  if (!isRecord(value)) return null;
  const {
    hvac_energy_estimate_id,
    hvac_energy_estimate_event_id,
    zone_code,
    generated_at,
    calculation_mode,
    current_status,
    current_missing_inputs,
    current,
    future_h1_status,
    future_h1_missing_inputs,
    future_h1,
    validation_warnings,
  } = value;
  const currentVariant = parseVariant(current_status, current_missing_inputs, current);
  const futureVariant = parseVariant(future_h1_status, future_h1_missing_inputs, future_h1);

  if (
    typeof hvac_energy_estimate_id !== "number" ||
    !Number.isSafeInteger(hvac_energy_estimate_id) ||
    hvac_energy_estimate_id <= 0 ||
    typeof hvac_energy_estimate_event_id !== "string" ||
    !UUID.test(hvac_energy_estimate_event_id) ||
    typeof zone_code !== "string" ||
    !zone_code.trim() ||
    !isTimestamp(generated_at) ||
    calculation_mode !== "experimental" ||
    currentVariant === null ||
    futureVariant === null ||
    !isStringArray(validation_warnings)
  ) {
    return null;
  }

  return {
    hvac_energy_estimate_id,
    hvac_energy_estimate_event_id,
    zone_code,
    generated_at,
    calculation_mode,
    current_status: currentVariant.status,
    current_missing_inputs: currentVariant.missing,
    current: currentVariant.values,
    future_h1_status: futureVariant.status,
    future_h1_missing_inputs: futureVariant.missing,
    future_h1: futureVariant.values,
    validation_warnings,
  };
}

export function mergeLatestHVACEnergyEstimate(
  current: ReadonlyMap<string, HVACEnergyEstimate>,
  candidate: HVACEnergyEstimate,
): ReadonlyMap<string, HVACEnergyEstimate> {
  const known = current.get(candidate.zone_code);
  if (
    known &&
    (known.hvac_energy_estimate_event_id === candidate.hvac_energy_estimate_event_id ||
      !isNewer(candidate, known))
  ) {
    return current;
  }
  return new Map(current).set(candidate.zone_code, candidate);
}

export function isHVACEnergyEstimateEvent(raw: string): boolean {
  try {
    const message: unknown = JSON.parse(raw);
    return isRecord(message) && message.event === "hvac_energy_estimate.created";
  } catch {
    return false;
  }
}

function parseVariant(
  status: unknown,
  missing: unknown,
  result: unknown,
): { status: "estimated" | "unavailable"; missing: string[]; values: HVACEstimateValues | null } | null {
  if (!isStringArray(missing)) return null;
  if (status === "unavailable" && result === null && missing.length > 0) {
    return { status, missing, values: null };
  }
  if (status !== "estimated" || missing.length > 0) return null;
  const values = parseValues(result);
  return values ? { status, missing, values } : null;
}

function parseValues(value: unknown): HVACEstimateValues | null {
  if (value === null) return null;
  if (!isRecord(value) || !isTimestamp(value.weather_at)) return null;
  if (
    VALUE_FIELDS.some(
      (field) => typeof value[field] !== "number" || !Number.isFinite(value[field]),
    ) ||
    (value.duration_hours as number) <= 0 ||
    (value.occupancy as number) < 0
  ) {
    return null;
  }
  return {
    estimated_power_kw: value.estimated_power_kw as number,
    estimated_energy_kwh: value.estimated_energy_kwh as number,
    duration_hours: value.duration_hours as number,
    indoor_wet_bulb_temperature_c: value.indoor_wet_bulb_temperature_c as number,
    indoor_wet_bulb_temperature_f: value.indoor_wet_bulb_temperature_f as number,
    outdoor_dry_bulb_temperature_f: value.outdoor_dry_bulb_temperature_f as number,
    occupancy: value.occupancy as number,
    weather_at: value.weather_at,
  };
}

function isTimestamp(value: unknown): value is string {
  return (
    typeof value === "string" &&
    ISO_TIMESTAMP_WITH_OFFSET.test(value) &&
    Number.isFinite(Date.parse(value))
  );
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string" && item.length > 0);
}

function isNewer(candidate: HVACEnergyEstimate, known: HVACEnergyEstimate): boolean {
  const generatedDifference = Date.parse(candidate.generated_at) - Date.parse(known.generated_at);
  return generatedDifference === 0
    ? candidate.hvac_energy_estimate_id > known.hvac_energy_estimate_id
    : generatedDifference > 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
