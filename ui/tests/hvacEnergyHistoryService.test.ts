import { describe, expect, it, vi } from "vitest";
import { fetchHVACEnergyHistory } from "../src/services/hvacEnergyHistoryService";
import { buildHVACEnergyChartPoints } from "../src/utils/hvacEnergyChart";
import { mockApi } from "./helpers";

const zoneCode = "individual-work-cubicle-02";

function partialValues(generatedAt: string, targetAt: string | null, energyWh: number) {
  const future = targetAt !== null;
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
    component_unavailable: {
      compressor_power_w: "unavailable",
      auxiliary_power_w: "unavailable",
      condensate_pan_power_w: "unavailable",
    },
    assumptions: ["historical scenario"],
    indoor_temperature_source: future ? "ai_prediction" : "gridd_observation",
    indoor_humidity_source: future ? "ai_prediction" : "gridd_observation",
    outdoor_temperature_source: future ? "open_meteo_h1_forecast" : "open_meteo_current",
    indoor_wet_bulb_temperature_c: 16,
    indoor_wet_bulb_temperature_f: 60.8,
    outdoor_dry_bulb_temperature_f: 50,
    occupancy: null,
    weather_at: generatedAt,
    target_at: targetAt,
  };
}

function estimate(
  id: number,
  generatedAt: string,
  currentStatus: string,
  currentMissing: string[],
  current: unknown,
  futureStatus: string,
  futureMissing: string[],
  future: unknown,
) {
  return {
    hvac_energy_estimate_id: id,
    hvac_energy_estimate_event_id: `00000000-0000-4000-8000-${id.toString().padStart(12, "0")}`,
    zone_code: zoneCode,
    generated_at: generatedAt,
    calculation_mode: "experimental",
    current_status: currentStatus,
    current_missing_inputs: currentMissing,
    current,
    future_h1_status: futureStatus,
    future_h1_missing_inputs: futureMissing,
    future_h1: future,
    validation_warnings: [],
  };
}

describe("historique énergétique HVAC", () => {
  it("normalise les unités historiques, conserve les indisponibles et ignore seulement les enregistrements incohérents", async () => {
    const generatedAt = "2026-12-03T09:00:00Z";
    const targetAt = "2026-12-03T10:00:00Z";
    const legacyAt = "2026-12-03T11:00:00Z";
    const legacyTargetAt = "2026-12-03T12:00:00Z";
    const totalAt = "2026-12-03T13:00:00Z";
    const records = [
      estimate(
        1,
        generatedAt,
        "partial",
        ["compressor_power_w"],
        partialValues(generatedAt, null, 3000),
        "partial",
        ["compressor_power_w"],
        partialValues(generatedAt, targetAt, 3500),
      ),
      estimate(
        2,
        legacyAt,
        "partial",
        ["compressor_power_kw"],
        {
          ...partialValues(legacyAt, null, 20),
          partial_subtotal_power_kw: 0.02,
          partial_subtotal_energy_kwh: 0.02,
          components: {
            fan_power_w: 20,
            fan_power_kw: 0.02,
            compressor_power_kw: null,
            auxiliary_power_kw: null,
            condensate_pan_power_kw: 0,
          },
          included_components: ["fan_power_kw", "condensate_pan_power_kw"],
          component_unavailable: {
            compressor_power_kw: "unavailable",
            auxiliary_power_kw: "unavailable",
          },
        },
        "partial",
        ["compressor_power_kw"],
        {
          ...partialValues(legacyAt, legacyTargetAt, 30),
          partial_subtotal_power_kw: 0.03,
          partial_subtotal_energy_kwh: 0.03,
          components: {
            fan_power_kw: 0.03,
            compressor_power_kw: null,
            auxiliary_power_kw: null,
            condensate_pan_power_kw: null,
          },
          included_components: ["fan_power_kw"],
          component_unavailable: {
            compressor_power_kw: "unavailable",
            auxiliary_power_kw: "unavailable",
            condensate_pan_power_kw: "unavailable",
          },
        },
      ),
      estimate(
        3,
        totalAt,
        "estimated",
        [],
        {
          estimated_power_kw: 0.04,
          estimated_energy_kwh: 0.04,
          duration_hours: 1,
          indoor_wet_bulb_temperature_c: 16,
          indoor_wet_bulb_temperature_f: 60.8,
          outdoor_dry_bulb_temperature_f: 50,
          occupancy: 2,
          weather_at: totalAt,
        },
        "unavailable",
        ["no_h1_prediction"],
        null,
      ),
      estimate(4, "2026-12-03T14:00:00Z", "unavailable", ["weather"], null, "unavailable", ["prediction"], null),
      estimate(
        5,
        "2026-12-03T15:00:00Z",
        "partial",
        ["compressor_power_kw"],
        {
          ...partialValues("2026-12-03T15:00:00Z", null, 20),
          partial_subtotal_power_kw: 0.02,
          partial_subtotal_energy_kwh: 0.02,
          components: {
            fan_power_w: 21,
            fan_power_kw: 0.02,
            compressor_power_kw: null,
            auxiliary_power_kw: null,
            condensate_pan_power_kw: null,
          },
          included_components: ["fan_power_kw"],
          component_unavailable: {
            compressor_power_kw: "unavailable",
            auxiliary_power_kw: "unavailable",
            condensate_pan_power_kw: "unavailable",
          },
        },
        "unavailable",
        ["prediction"],
        null,
      ),
    ];
    const warning = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    mockApi((request) =>
      request.path === `/api/zones/${zoneCode}/hvac-energy-history/`
        ? { body: { zone_code: zoneCode, estimates: records } }
        : undefined,
    );

    try {
      const estimates = await fetchHVACEnergyHistory(
        zoneCode,
        new Date("2026-12-03T00:00:00Z"),
        new Date("2026-12-04T00:00:00Z"),
      );

      expect(estimates.map((item) => item.hvac_energy_estimate_id)).toEqual([1, 2, 3, 4]);
      expect(estimates[1].current).toMatchObject({
        partial_subtotal_power_w: 20,
        partial_subtotal_energy_wh: 20,
        components: { fan_power_w: 20, condensate_pan_power_w: 0 },
        included_components: ["fan_power_w", "condensate_pan_power_w"],
      });
      expect(estimates[1].future_h1).toMatchObject({
        partial_subtotal_energy_wh: 30,
        target_at: legacyTargetAt,
      });
      expect(estimates[2].current).toMatchObject({
        estimated_power_w: 40,
        estimated_energy_wh: 40,
      });
      expect(estimates[3]).toMatchObject({
        current_status: "unavailable",
        current: null,
        future_h1_status: "unavailable",
        future_h1: null,
      });

      const points = buildHVACEnergyChartPoints(
        estimates,
        Date.parse("2026-12-03T00:00:00Z"),
        Date.parse("2026-12-04T00:00:00Z"),
      );
      expect(points.find((point) => point.timestamp === Date.parse(generatedAt))?.currentWh).toBe(3000);
      expect(points.find((point) => point.timestamp === Date.parse(targetAt))?.futureH1Wh).toBe(3500);
      expect(points.find((point) => point.timestamp === Date.parse(legacyAt))?.currentWh).toBe(20);
      expect(points.find((point) => point.timestamp === Date.parse(legacyTargetAt))).toMatchObject({
        futureH1Wh: 30,
        futureGeneratedAt: legacyAt,
        futureTargetAt: legacyTargetAt,
      });
      expect(points.find((point) => point.timestamp === Date.parse(totalAt))?.currentWh).toBe(40);
      expect(points.some((point) => point.timestamp === Date.parse("2026-12-03T14:00:00Z"))).toBe(false);
      expect(warning).toHaveBeenCalledWith(
        "Des enregistrements de l’historique HVAC ont été ignorés.",
        expect.objectContaining({
          zoneCode,
          rejected: [
            expect.objectContaining({
              id: 5,
              generated_at: "2026-12-03T15:00:00Z",
              reason: "current: components.fan_power_kw contredit components.fan_power_w.",
            }),
          ],
        }),
      );
    } finally {
      warning.mockRestore();
      vi.unstubAllGlobals();
    }
  });
});
