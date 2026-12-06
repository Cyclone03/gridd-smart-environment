export type HVACTotalEstimateValues = {
  estimated_power_w: number;
  estimated_energy_wh: number;
  duration_hours: number;
  indoor_wet_bulb_temperature_c: number;
  indoor_wet_bulb_temperature_f: number;
  outdoor_dry_bulb_temperature_f: number;
  occupancy: number;
  weather_at: string;
};

export type HVACPartialEstimateValues = {
  basis: "hypothetical_hvac_scenario";
  partial_subtotal_power_w: number;
  partial_subtotal_energy_wh: number;
  duration_hours: number;
  components: {
    fan_power_w: number | null;
    compressor_power_w: number | null;
    auxiliary_power_w: number | null;
    condensate_pan_power_w: number | null;
  };
  included_components: string[];
  component_unavailable: Record<string, string>;
  assumptions: string[];
  indoor_temperature_source: "gridd_observation" | "ai_prediction";
  indoor_humidity_source: "gridd_observation" | "ai_prediction";
  outdoor_temperature_source: "open_meteo_current" | "open_meteo_h1_forecast";
  indoor_wet_bulb_temperature_c: number;
  indoor_wet_bulb_temperature_f: number;
  outdoor_dry_bulb_temperature_f: number;
  occupancy: number | null;
  weather_at: string;
  target_at: string | null;
};

export type HVACEstimateValues = HVACTotalEstimateValues | HVACPartialEstimateValues;
export type HVACEstimateStatus = "estimated" | "partial" | "unavailable";

export interface HVACEnergyEstimate {
  hvac_energy_estimate_id: number;
  hvac_energy_estimate_event_id: string;
  zone_code: string;
  generated_at: string;
  calculation_mode: "experimental";
  current_status: HVACEstimateStatus;
  current_missing_inputs: string[];
  current: HVACEstimateValues | null;
  future_h1_status: HVACEstimateStatus;
  future_h1_missing_inputs: string[];
  future_h1: HVACEstimateValues | null;
  validation_warnings: string[];
}

const ISO_TIMESTAMP_WITH_OFFSET =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00))$/;
const UUID = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;
const TOTAL_VALUE_FIELDS = [
  "estimated_power_w",
  "estimated_energy_wh",
  "duration_hours",
  "indoor_wet_bulb_temperature_c",
  "indoor_wet_bulb_temperature_f",
  "outdoor_dry_bulb_temperature_f",
  "occupancy",
] as const;
const LEGACY_UNIT_FIELDS = [
  "estimated_power_kw",
  "estimated_energy_kwh",
  "partial_subtotal_power_kw",
  "partial_subtotal_energy_kwh",
] as const;
const LEGACY_COMPONENT_FIELDS = [
  "fan_power_kw",
  "compressor_power_kw",
  "auxiliary_power_kw",
  "condensate_pan_power_kw",
] as const;
const COMPONENT_FIELDS = [
  "fan_power_w",
  "compressor_power_w",
  "auxiliary_power_w",
  "condensate_pan_power_w",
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
): { status: HVACEstimateStatus; missing: string[]; values: HVACEstimateValues | null } | null {
  if (!isStringArray(missing)) return null;
  if (status === "unavailable" && result === null && missing.length > 0) {
    return { status, missing, values: null };
  }
  if (status === "partial" && missing.length > 0) {
    const values = parsePartialValues(result);
    return values ? { status, missing, values } : null;
  }
  if (status !== "estimated" || missing.length > 0) return null;
  const values = parseTotalValues(result);
  return values ? { status, missing, values } : null;
}

function parseTotalValues(value: unknown): HVACTotalEstimateValues | null {
  if (value === null) return null;
  if (!isRecord(value) || !isTimestamp(value.weather_at)) return null;
  if (
    LEGACY_UNIT_FIELDS.some((field) => field in value) ||
    TOTAL_VALUE_FIELDS.some(
      (field) => typeof value[field] !== "number" || !Number.isFinite(value[field]),
    ) ||
    (value.duration_hours as number) <= 0 ||
    (value.occupancy as number) < 0
  ) {
    return null;
  }
  return {
    estimated_power_w: value.estimated_power_w as number,
    estimated_energy_wh: value.estimated_energy_wh as number,
    duration_hours: value.duration_hours as number,
    indoor_wet_bulb_temperature_c: value.indoor_wet_bulb_temperature_c as number,
    indoor_wet_bulb_temperature_f: value.indoor_wet_bulb_temperature_f as number,
    outdoor_dry_bulb_temperature_f: value.outdoor_dry_bulb_temperature_f as number,
    occupancy: value.occupancy as number,
    weather_at: value.weather_at,
  };
}

function parsePartialValues(value: unknown): HVACPartialEstimateValues | null {
  if (
    !isRecord(value) ||
    value.basis !== "hypothetical_hvac_scenario" ||
    !isTimestamp(value.weather_at) ||
    (value.target_at !== null && !isTimestamp(value.target_at)) ||
    !isStringArray(value.included_components) ||
    !isStringArray(value.assumptions) ||
    !isRecord(value.component_unavailable) ||
    !["gridd_observation", "ai_prediction"].includes(value.indoor_temperature_source as string) ||
    !["gridd_observation", "ai_prediction"].includes(value.indoor_humidity_source as string) ||
    !["open_meteo_current", "open_meteo_h1_forecast"].includes(
      value.outdoor_temperature_source as string,
    )
  ) {
    return null;
  }
  if ("estimated_power_w" in value || "estimated_energy_wh" in value || !isRecord(value.components)) {
    return null;
  }
  const rawComponents = value.components;
  if (
    LEGACY_UNIT_FIELDS.some((field) => field in value) ||
    LEGACY_COMPONENT_FIELDS.some((field) => field in rawComponents)
  ) {
    return null;
  }
  const isFuture = value.target_at !== null;
  const expectedIndoorSource = isFuture ? "ai_prediction" : "gridd_observation";
  const expectedOutdoorSource = isFuture ? "open_meteo_h1_forecast" : "open_meteo_current";
  if (
    value.indoor_temperature_source !== expectedIndoorSource ||
    value.indoor_humidity_source !== expectedIndoorSource ||
    value.outdoor_temperature_source !== expectedOutdoorSource
  ) {
    return null;
  }
  const numericFields = [
    "partial_subtotal_power_w",
    "partial_subtotal_energy_wh",
    "duration_hours",
    "indoor_wet_bulb_temperature_c",
    "indoor_wet_bulb_temperature_f",
    "outdoor_dry_bulb_temperature_f",
  ] as const;
  if (
    numericFields.some(
      (field) => typeof value[field] !== "number" || !Number.isFinite(value[field]),
    ) ||
    (value.partial_subtotal_power_w as number) < 0 ||
    (value.partial_subtotal_energy_wh as number) < 0 ||
    (value.duration_hours as number) <= 0 ||
    (value.occupancy !== null &&
      (typeof value.occupancy !== "number" ||
        !Number.isFinite(value.occupancy) ||
        value.occupancy < 0)) ||
    COMPONENT_FIELDS.some(
      (field) =>
        !(field in rawComponents) ||
        (rawComponents[field] !== null &&
          (typeof rawComponents[field] !== "number" ||
            !Number.isFinite(rawComponents[field]) ||
            rawComponents[field] < 0)),
    ) ||
    !Object.values(value.component_unavailable).every(
      (reason) => typeof reason === "string" && reason.length > 0,
    )
  ) {
    return null;
  }
  const components = Object.fromEntries(
    COMPONENT_FIELDS.map((field) => [field, rawComponents[field]]),
  ) as HVACPartialEstimateValues["components"];
  const validIncluded = COMPONENT_FIELDS;
  if (
    value.included_components.some(
      (field) => !validIncluded.includes(field as (typeof validIncluded)[number]),
    ) ||
    new Set(value.included_components).size !== value.included_components.length ||
    value.included_components.some(
      (field) => components[field as keyof typeof components] === null,
    )
  ) {
    return null;
  }
  const subtotal = value.included_components.reduce(
    (sum, field) => sum + (components[field as keyof typeof components] as number),
    0,
  );
  if (
    Math.abs(subtotal - (value.partial_subtotal_power_w as number)) > 1e-9 ||
    Math.abs(
      (value.partial_subtotal_energy_wh as number) -
        (value.partial_subtotal_power_w as number) * (value.duration_hours as number),
    ) > 1e-9
  ) {
    return null;
  }
  return {
    basis: "hypothetical_hvac_scenario",
    partial_subtotal_power_w: value.partial_subtotal_power_w as number,
    partial_subtotal_energy_wh: value.partial_subtotal_energy_wh as number,
    duration_hours: value.duration_hours as number,
    components,
    included_components: value.included_components,
    component_unavailable: value.component_unavailable as Record<string, string>,
    assumptions: value.assumptions,
    indoor_temperature_source: value.indoor_temperature_source as HVACPartialEstimateValues["indoor_temperature_source"],
    indoor_humidity_source: value.indoor_humidity_source as HVACPartialEstimateValues["indoor_humidity_source"],
    outdoor_temperature_source: value.outdoor_temperature_source as HVACPartialEstimateValues["outdoor_temperature_source"],
    indoor_wet_bulb_temperature_c: value.indoor_wet_bulb_temperature_c as number,
    indoor_wet_bulb_temperature_f: value.indoor_wet_bulb_temperature_f as number,
    outdoor_dry_bulb_temperature_f: value.outdoor_dry_bulb_temperature_f as number,
    occupancy: value.occupancy as number | null,
    weather_at: value.weather_at,
    target_at: value.target_at as string | null,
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
