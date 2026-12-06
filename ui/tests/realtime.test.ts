import { describe, expect, it } from "vitest";
import {
  mergeLatestClimatePredictions,
  parseClimatePredictionData,
} from "../src/resources/climatePrediction";
import { parseRealtimeMessage } from "../src/resources/realtime";
import {
  mergeLatestHVACEnergyEstimate,
  parseHVACEnergyEstimateData,
} from "../src/resources/hvacEnergyEstimate";
import { climatePrediction } from "./helpers";

const parse = (message: unknown) => parseRealtimeMessage(JSON.stringify(message));

function hvacEstimate(overrides: Record<string, unknown> = {}) {
  return {
    hvac_energy_estimate_id: 25,
    hvac_energy_estimate_event_id: "9e94d913-9560-4b10-8f37-74675555bb00",
    zone_code: "open-workspace",
    generated_at: "2026-11-15T18:00:00+00:00",
    calculation_mode: "experimental",
    current_status: "unavailable",
    current_missing_inputs: ["hvac_parameters.airflow_cfm"],
    current: null,
    future_h1_status: "unavailable",
    future_h1_missing_inputs: ["indoor_h1_prediction"],
    future_h1: null,
    validation_warnings: ["estimate_is_experimental"],
    ...overrides,
  };
}

describe("messages temps réel", () => {
  it("décode l'instantané et les changements avec leurs données", () => {
    const alerts = { active: [{ id: 1 }], history: [], history_days: 7 };
    expect(parse({ event: "dashboard.snapshot", data: { zones: [], latest: [], alerts } })).toEqual({
      event: "dashboard.snapshot",
      data: { zones: [], latest: [], alerts, hvac_energy_estimates: [] },
    });
    expect(parse({ event: "alerts.changed", data: alerts })).toEqual({ event: "alerts.changed", data: alerts });
    expect(parse({ event: "zones.changed", data: [{ code: "salle" }] })).toEqual({
      event: "zones.changed",
      data: [{ code: "salle" }],
    });
    expect(parse({ event: "observation.created", data: { id: 1 } })).toEqual({
      event: "observation.created",
      data: { id: 1 },
    });
    expect(parse({ event: "observations.created", data: [{ id: 1 }, { id: 2 }] })).toEqual({
      event: "observations.created",
      data: [{ id: 1 }, { id: 2 }],
    });
    expect(parse({ event: "observations.created", data: { id: 1 } })).toBeNull();
    expect(parse({ event: "dashboard.error", detail: "Base indisponible" })).toEqual({
      event: "dashboard.error",
      detail: "Base indisponible",
    });
    expect(parse({ event: "pong" })).toEqual({ event: "pong" });
  });

  it("ignore les messages incomplets, invalides ou retirés", () => {
    // Ancien format sans données : le client ne refait plus de requête HTTP.
    expect(parse({ event: "alerts.changed" })).toBeNull();
    expect(parse({ event: "dashboard.snapshot", data: { zones: [] } })).toBeNull();
    expect(parse({ event: "zones.changed", data: {} })).toBeNull();
    expect(parse({ event: "comfort.updated", data: {} })).toBeNull();
    expect(parse({ event: "energy.updated", data: {} })).toBeNull();
    expect(parseRealtimeMessage("pas du JSON")).toBeNull();
    expect(parse(null)).toBeNull();
  });

  it("valide le contrat de prédiction WebSocket et conserve ses champs", () => {
    const prediction = climatePrediction();
    expect(parse({ event: "climate_prediction.created", data: prediction })).toEqual({
      event: "climate_prediction.created",
      data: prediction,
    });
    expect(parseClimatePredictionData({ ...prediction, zone_code: "unknown-zone" })).toBeNull();
    expect(parseClimatePredictionData({ ...prediction, target_at: prediction.generated_at })).toBeNull();
    expect(parseClimatePredictionData({ ...prediction, predicted_temperature_c: Number.NaN })).toBeNull();
    expect(parseClimatePredictionData({ ...prediction, predicted_humidity_percent: "48" })).toBeNull();
    expect(
      parseClimatePredictionData({
        ...prediction,
        generated_at: "2026-11-15T18:00:00-05:00",
        target_at: "2026-11-15T19:00:00-05:00",
      }),
    ).toEqual({
      ...prediction,
      generated_at: "2026-11-15T18:00:00-05:00",
      target_at: "2026-11-15T19:00:00-05:00",
    });
    expect(parseClimatePredictionData({ ...prediction, generated_at: "2026-11-15T18:00:00" })).toBeNull();
    expect(parseClimatePredictionData({ ...prediction, prediction_mode: "test" })).toBeNull();
    expect(parse({ event: "climate_prediction.created", data: { ...prediction, model_version: "" } })).toBeNull();
  });

  it("valide les estimations HVAC et conserve l'état expérimental et les données manquantes", () => {
    const estimate = hvacEstimate();
    expect(parse({ event: "hvac_energy_estimate.created", data: estimate })).toEqual({
      event: "hvac_energy_estimate.created",
      data: estimate,
    });
    expect(parseHVACEnergyEstimateData({ ...estimate, calculation_mode: "operational" })).toBeNull();
    expect(parseHVACEnergyEstimateData({ ...estimate, zone_code: "" })).toBeNull();
    expect(parseHVACEnergyEstimateData({ ...estimate, zone_code: "salle-cours" })?.zone_code).toBe("salle-cours");
    expect(parseHVACEnergyEstimateData({ ...estimate, current_missing_inputs: [] })).toBeNull();

    const current = {
      estimated_power_w: 2000,
      estimated_energy_wh: 2000,
      duration_hours: 1,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: 2,
      weather_at: "2026-11-15T18:00:00+00:00",
    };
    expect(parseHVACEnergyEstimateData({
      ...estimate,
      current_status: "estimated",
      current_missing_inputs: [],
      current,
    })?.current).toEqual(current);
    expect(
      parseHVACEnergyEstimateData({
        ...estimate,
        current_status: "estimated",
        current_missing_inputs: [],
        current: {
            estimated_power_kw: 2,
            estimated_energy_kwh: 2,
            duration_hours: 1,
            indoor_wet_bulb_temperature_c: 16,
            indoor_wet_bulb_temperature_f: 60.8,
            outdoor_dry_bulb_temperature_f: 50,
            occupancy: 2,
            weather_at: "2026-11-15T18:00:00+00:00",
        },
      }),
    ).toBeNull();
  });

  it("valide les sous-totaux partiels, leurs unités et leurs hypothèses sans total", () => {
    const partial = {
      basis: "hypothetical_hvac_scenario",
      partial_subtotal_power_w: 20,
      partial_subtotal_energy_wh: 20,
      duration_hours: 1,
      components: {
        fan_power_w: 20,
        compressor_power_w: null,
        auxiliary_power_w: null,
        condensate_pan_power_w: 0,
      },
      included_components: ["fan_power_w", "condensate_pan_power_w"],
      component_unavailable: {
        compressor_power_w: "negative_or_non_finite_result",
        auxiliary_power_w: "required_component_unavailable",
      },
      assumptions: ["Vdot=480 CFM; scénario seulement"],
      indoor_temperature_source: "gridd_observation",
      indoor_humidity_source: "gridd_observation",
      outdoor_temperature_source: "open_meteo_current",
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: null,
      weather_at: "2026-11-15T18:00:00+00:00",
      target_at: null,
    };
    const estimate = parseHVACEnergyEstimateData({
      ...hvacEstimate(),
      current_status: "partial",
      current_missing_inputs: ["total_power_kw_unresolved"],
      current: partial,
    });
    expect(estimate?.current_status).toBe("partial");
    expect(estimate?.current).toEqual(partial);
    expect(
      parseHVACEnergyEstimateData({
        ...hvacEstimate(),
        current_status: "partial",
        current_missing_inputs: ["total_power_kw_unresolved"],
        current: {
          ...partial,
          estimated_power_w: partial.partial_subtotal_power_w,
        },
      }),
    ).toBeNull();
    expect(
      parseHVACEnergyEstimateData({
        ...hvacEstimate(),
        current_status: "partial",
        current_missing_inputs: ["total_power_kw_unresolved"],
        current: {
          ...partial,
          components: { ...partial.components, fan_power_w: -0.02 },
        },
      }),
    ).toBeNull();
    expect(
      parseHVACEnergyEstimateData({
        ...hvacEstimate(),
        current_status: "partial",
        current_missing_inputs: ["total_power_kw_unresolved"],
        current: {
          ...partial,
          target_at: "2026-11-15T19:00:00+00:00",
        },
      }),
    ).toBeNull();
  });

  it("keeps the newest HVAC estimate per zone", () => {
    const current = parseHVACEnergyEstimateData(hvacEstimate());
    const newer = parseHVACEnergyEstimateData(
      hvacEstimate({
        hvac_energy_estimate_id: 26,
        hvac_energy_estimate_event_id: "664c8b13-c0f1-4ca0-9e83-0b427d4e5cf7",
        generated_at: "2026-11-15T18:01:00+00:00",
      }),
    );
    expect(current).not.toBeNull();
    expect(newer).not.toBeNull();
    if (!current || !newer) return;
    const initial = new Map([[current.zone_code, current]]);
    expect(mergeLatestHVACEnergyEstimate(initial, current)).toBe(initial);
    expect(mergeLatestHVACEnergyEstimate(initial, newer).get(current.zone_code)).toEqual(newer);
  });

  it("déduplique par zone et ne remplace jamais une prédiction plus récente", () => {
    const known = climatePrediction();
    const index = new Map([[known.zone_code, known]]);
    const older = climatePrediction({
      prediction_id: 16,
      prediction_event_id: "8bf9c65f-11f0-40b5-aa63-471d4c262113",
      generated_at: new Date(Date.parse(known.generated_at) - 60_000).toISOString(),
    });
    const newer = climatePrediction({
      prediction_id: 18,
      prediction_event_id: "664c8b13-c0f1-4ca0-9e83-0b427d4e5cf7",
      generated_at: new Date(Date.parse(known.generated_at) + 60_000).toISOString(),
    });

    expect(mergeLatestClimatePredictions(index, [known, older])).toBe(index);
    const merged = mergeLatestClimatePredictions(index, [newer]);
    expect(merged.get(known.zone_code)).toEqual(newer);
    expect(index.get(known.zone_code)).toEqual(known);
  });
});
