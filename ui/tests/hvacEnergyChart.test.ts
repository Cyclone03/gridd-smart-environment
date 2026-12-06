import { describe, expect, it } from "vitest";
import type { HVACEstimateStatus, HVACEnergyEstimate, HVACPartialEstimateValues } from "../src/resources/hvacEnergyEstimate";
import { buildHVACEnergyChartPoints } from "../src/utils/hvacEnergyChart";

function estimate(
  id: number,
  generatedAt: string,
  currentWh: number | null,
  futureWh: number | null,
  targetAt: string | null,
): HVACEnergyEstimate {
  const values = (
    energyWh: number | null,
    variant: "current" | "future_h1",
    target: string | null,
  ): HVACPartialEstimateValues | null => {
    if (energyWh === null) return null;
    return {
      basis: "hypothetical_hvac_scenario",
      partial_subtotal_power_w: energyWh,
      partial_subtotal_energy_wh: energyWh,
      duration_hours: 1,
      components: {
        fan_power_w: energyWh,
        compressor_power_w: null,
        auxiliary_power_w: null,
        condensate_pan_power_w: null,
      },
      included_components: ["fan_power_w"],
      component_unavailable: { compressor_power_w: "not_available" },
      assumptions: ["hypothetical scenario"],
      indoor_temperature_source: variant === "current" ? "gridd_observation" : "ai_prediction",
      indoor_humidity_source: variant === "current" ? "gridd_observation" : "ai_prediction",
      outdoor_temperature_source: variant === "current" ? "open_meteo_current" : "open_meteo_h1_forecast",
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: null,
      weather_at: generatedAt,
      target_at: target,
    };
  };
  const currentStatus: HVACEstimateStatus = currentWh === null ? "unavailable" : "partial";
  const futureStatus: HVACEstimateStatus = futureWh === null ? "unavailable" : "partial";
  return {
    hvac_energy_estimate_id: id,
    hvac_energy_estimate_event_id: `9e94d913-9560-4b10-8f37-${id.toString().padStart(12, "0")}`,
    zone_code: "meeting-room",
    generated_at: generatedAt,
    calculation_mode: "experimental",
    current_status: currentStatus,
    current_missing_inputs: currentWh === null ? ["weather"] : ["compressor_power_w"],
    current: values(currentWh, "current", null),
    future_h1_status: futureStatus,
    future_h1_missing_inputs: futureWh === null ? ["weather"] : ["compressor_power_w"],
    future_h1: values(futureWh, "future_h1", targetAt),
    validation_warnings: [],
  };
}

describe("points du graphique historique HVAC", () => {
  it("dédoublonne les événements et les horodatages par série sans convertir les indisponibles en zéro", () => {
    const start = Date.parse("2026-12-03T09:00:00Z");
    const end = Date.parse("2026-12-03T10:00:00Z");
    const first = estimate(
      1,
      "2026-12-03T09:30:00Z",
      1000,
      2000,
      "2026-12-03T10:30:00Z",
    );
    const laterAtSameTime = estimate(
      2,
      "2026-12-03T09:30:00Z",
      1500,
      2500,
      "2026-12-03T10:31:00Z",
    );
    const previousForecast = estimate(
      3,
      "2026-12-03T08:30:00Z",
      5000,
      500,
      "2026-12-03T09:30:00Z",
    );
    const unavailable = estimate(4, "2026-12-03T09:45:00Z", null, null, null);

    const points = buildHVACEnergyChartPoints(
      [first, { ...first }, laterAtSameTime, previousForecast, unavailable],
      start,
      end,
    );

    expect(points).toHaveLength(3);
    expect(points[0]).toMatchObject({
      timestamp: Date.parse("2026-12-03T09:30:00Z"),
      currentWh: 1500,
      futureH1Wh: 500,
      futureGeneratedAt: "2026-12-03T08:30:00Z",
      futureTargetAt: "2026-12-03T09:30:00Z",
    });
    expect(points[1]).toMatchObject({
      timestamp: Date.parse("2026-12-03T10:30:00Z"),
      currentWh: null,
      futureH1Wh: 2000,
      futureGeneratedAt: "2026-12-03T09:30:00Z",
    });
    expect(points[2]).toMatchObject({
      timestamp: Date.parse("2026-12-03T10:31:00Z"),
      futureH1Wh: 2500,
      futureTargetAt: "2026-12-03T10:31:00Z",
    });
    expect(points.some((point) => point.currentWh === 0 || point.futureH1Wh === 0)).toBe(false);
  });
});
