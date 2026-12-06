import type { HVACEstimateValues, HVACEnergyEstimate } from "../resources/hvacEnergyEstimate";

export type HVACEstimateVariant = "current" | "future_h1";

export function hvacEnergyWh(
  estimate: HVACEnergyEstimate | undefined,
  variant: HVACEstimateVariant,
): number | null {
  if (!estimate) return null;
  const status = variant === "current" ? estimate.current_status : estimate.future_h1_status;
  const values = variant === "current" ? estimate.current : estimate.future_h1;
  if (status === "unavailable" || !values) return null;
  return "basis" in values ? values.partial_subtotal_energy_wh : values.estimated_energy_wh;
}

export function averageAvailableHVACEnergy(
  estimates: Iterable<HVACEnergyEstimate>,
  variant: HVACEstimateVariant,
): { averageWh: number | null; count: number } {
  let totalWh = 0;
  let count = 0;
  for (const estimate of estimates) {
    const energyWh = hvacEnergyWh(estimate, variant);
    if (energyWh === null) continue;
    totalWh += energyWh;
    count += 1;
  }
  return { averageWh: count ? totalWh / count : null, count };
}

export function formatHVACEnergyWh(value: number): string {
  return (value / 1000).toLocaleString("fr-CA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function hvacEstimateValues(
  estimate: HVACEnergyEstimate | undefined,
  variant: HVACEstimateVariant,
): HVACEstimateValues | null {
  if (!estimate) return null;
  const status = variant === "current" ? estimate.current_status : estimate.future_h1_status;
  const values = variant === "current" ? estimate.current : estimate.future_h1;
  return status === "unavailable" ? null : values;
}
