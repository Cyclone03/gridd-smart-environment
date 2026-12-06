import { describe, expect, it } from "vitest";
import {
  draftFromRule,
  emptyAlarmRuleDraft,
  parseDecimal,
  validateAlarmRuleDraft,
  type AlarmRuleDraft,
} from "../src/resources/alarmRule";
import { metadata, rule } from "./helpers";

const draft = (overrides: Partial<AlarmRuleDraft>): AlarmRuleDraft => ({
  ...emptyAlarmRuleDraft(),
  name: "Chaleur",
  metric: "temperature",
  zone: "meeting-room",
  operator: "outside_range",
  threshold: "18",
  threshold_high: "28",
  ...overrides,
});

describe("validateAlarmRuleDraft", () => {
  it("produit la charge utile attendue par l'API", () => {
    const { payload, errors } = validateAlarmRuleDraft(
      draft({
        threshold: "27,5",
        threshold_high: "28,5",
        min_duration: "5",
        min_duration_unit: "min",
        zone: "meeting-room",
      }),
      metadata,
    );
    expect(errors).toEqual({});
    expect(payload).toEqual({
      name: "Chaleur",
      description: "",
      zone: "meeting-room",
      metric: "temperature",
      operator: "outside_range",
      threshold: 27.5,
      threshold_high: 28.5,
      enabled: true,
      severity: "warning",
      min_duration_seconds: 300,
      hysteresis: 0,
    });
  });

  it("exige les champs obligatoires", () => {
    const { payload, errors } = validateAlarmRuleDraft(emptyAlarmRuleDraft(), metadata);
    expect(payload).toBeNull();
    expect(Object.keys(errors).sort()).toEqual(["metric", "name", "threshold", "threshold_high", "zone"]);
  });

  it("exige une plage min–max et un espace spécifique", () => {
    for (const operator of ["gt", "lt", "inside_range"] as const) {
      expect(validateAlarmRuleDraft(draft({ operator }), metadata).errors.operator).toBeDefined();
    }
    expect(validateAlarmRuleDraft(draft({ zone: "" }), metadata).errors.zone).toBeDefined();

    for (const [metric, lowMin, lowMax, highMin, highMax] of [
      ["temperature", 15, 29, 16, 30],
      ["humidity", 30, 59, 31, 60],
      ["occupancy", 0, 45, 1, 46],
    ] as const) {
      expect(
        validateAlarmRuleDraft(draft({ metric, threshold: String(lowMin), threshold_high: String(highMin) }), metadata)
          .payload?.threshold,
      ).toBe(lowMin);
      expect(
        validateAlarmRuleDraft(draft({ metric, threshold: String(lowMax), threshold_high: String(highMax) }), metadata)
          .payload?.threshold_high,
      ).toBe(highMax);
      expect(
        validateAlarmRuleDraft(draft({ metric, threshold: String(lowMin - 0.1) }), metadata).errors.threshold,
      ).toBeDefined();
      expect(
        validateAlarmRuleDraft(draft({ metric, threshold_high: String(highMax + 0.1) }), metadata).errors.threshold_high,
      ).toBeDefined();
    }

    expect(validateAlarmRuleDraft(draft({ metric: "occupancy", threshold: "12,5" }), metadata).errors.threshold).toMatch(
      /entier/,
    );
    expect(
      validateAlarmRuleDraft(draft({ metric: "occupancy", threshold_high: "28,5" }), metadata).errors.threshold_high,
    ).toMatch(/entier/);
    expect(
      validateAlarmRuleDraft(draft({ threshold: "28", threshold_high: "28,9" }), metadata).errors.threshold_high,
    ).toMatch(/au moins une unité/);
    expect(validateAlarmRuleDraft(draft({ hysteresis: "0,1" }), metadata).errors.hysteresis).toBeDefined();
  });

  it("adapte la validation au type de mesure", () => {
    expect(validateAlarmRuleDraft(draft({ threshold: "500" }), metadata).errors.threshold).toMatch(/plage/);
    expect(
      validateAlarmRuleDraft(draft({ metric: "occupancy", threshold: "12,5" }), metadata).errors.threshold,
    ).toMatch(/entier/);
    expect(
      validateAlarmRuleDraft(draft({ metric: "occupancy", threshold: "30", threshold_high: "31" }), metadata).payload
        ?.threshold,
    ).toBe(30);
    expect(validateAlarmRuleDraft(draft({ min_duration: "48", min_duration_unit: "min" }), metadata).errors).toEqual(
      {},
    );
    expect(
      validateAlarmRuleDraft(draft({ min_duration: "2000", min_duration_unit: "min" }), metadata).errors.min_duration,
    ).toBeDefined();
  });
});

describe("conversions", () => {
  it("lit les nombres au format français", () => {
    expect(parseDecimal("21,5")).toBe(21.5);
    expect(parseDecimal(" -3 ")).toBe(-3);
    expect(parseDecimal("abc")).toBeNull();
    expect(parseDecimal("")).toBeNull();
  });

  it("préremplit le formulaire depuis une règle", () => {
    expect(draftFromRule(rule({ min_duration_seconds: 300 }))).toMatchObject({
      min_duration: "5",
      min_duration_unit: "min",
      threshold: "28",
      zone: "meeting-room",
    });
    expect(draftFromRule(rule({ min_duration_seconds: 45, zone: null }))).toMatchObject({
      min_duration: "45",
      min_duration_unit: "s",
      zone: "",
    });
  });
});
