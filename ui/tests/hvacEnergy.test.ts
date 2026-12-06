import { describe, expect, it } from "vitest";
import type { HVACEnergyEstimate } from "../src/resources/hvacEnergyEstimate";
import { averageAvailableHVACEnergy, formatHVACEnergyWh } from "../src/utils/hvacEnergy";

function estimate(
  id: number,
  current: { status: "estimated" | "partial" | "unavailable"; energy: number },
  future: { status: "estimated" | "partial" | "unavailable"; energy: number },
): HVACEnergyEstimate {
  const values = (status: "estimated" | "partial" | "unavailable", energy: number) => {
    if (status === "unavailable") return null;
    if (status === "estimated") {
      return {
        estimated_power_w: energy,
        estimated_energy_wh: energy,
        duration_hours: 1,
        indoor_wet_bulb_temperature_c: 16,
        indoor_wet_bulb_temperature_f: 60.8,
        outdoor_dry_bulb_temperature_f: 50,
        occupancy: 0,
        weather_at: "2026-11-15T18:00:00+00:00",
      };
    }
    return {
      basis: "hypothetical_hvac_scenario" as const,
      partial_subtotal_power_w: energy,
      partial_subtotal_energy_wh: energy,
      duration_hours: 1,
      components: {
        fan_power_w: energy,
        compressor_power_w: null,
        auxiliary_power_w: null,
        condensate_pan_power_w: null,
      },
      included_components: ["fan_power_w"],
      component_unavailable: {},
      assumptions: ["scenario"],
      indoor_temperature_source: "gridd_observation" as const,
      indoor_humidity_source: "gridd_observation" as const,
      outdoor_temperature_source: "open_meteo_current" as const,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: null,
      weather_at: "2026-11-15T18:00:00+00:00",
      target_at: null,
    };
  };
  return {
    hvac_energy_estimate_id: id,
    hvac_energy_estimate_event_id: `9e94d913-9560-4b10-8f37-74675555bb0${id}`,
    zone_code: `zone-${id}`,
    generated_at: "2026-11-15T18:00:00+00:00",
    calculation_mode: "experimental",
    current_status: current.status,
    current_missing_inputs: current.status === "unavailable" ? ["missing"] : ["partial"],
    current: values(current.status, current.energy),
    future_h1_status: future.status,
    future_h1_missing_inputs: future.status === "unavailable" ? ["missing"] : ["partial"],
    future_h1: values(future.status, future.energy),
    validation_warnings: [],
  };
}

describe("estimations énergétiques HVAC affichées", () => {
  it("moyenne uniquement les estimations disponibles et compte les zones retenues", () => {
    const estimates = [
      estimate(1, { status: "partial", energy: 1000 }, { status: "unavailable", energy: 0 }),
      estimate(2, { status: "estimated", energy: 3000 }, { status: "partial", energy: 5000 }),
      estimate(3, { status: "unavailable", energy: 0 }, { status: "unavailable", energy: 0 }),
    ];

    expect(averageAvailableHVACEnergy(estimates, "current")).toEqual({ averageWh: 2000, count: 2 });
    expect(averageAvailableHVACEnergy(estimates, "future_h1")).toEqual({ averageWh: 5000, count: 1 });
    expect(averageAvailableHVACEnergy([], "current")).toEqual({ averageWh: null, count: 0 });
  });

  it("garde l'échelle d'affichage actuelle en milliers de Wh à deux décimales", () => {
    expect(formatHVACEnergyWh(521824.977)).toBe("521,82");
  });

});
