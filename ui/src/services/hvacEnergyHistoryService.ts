import { request } from "../requests/httpClient";
import {
  parseHVACEnergyEstimateData,
  type HVACEnergyEstimate,
} from "../resources/hvacEnergyEstimate";
import { normalizeLegacyHVACEnergyEstimate } from "../utils/hvacEnergyHistory";

export async function fetchHVACEnergyHistory(
  zoneCode: string,
  start: Date,
  end: Date,
  signal?: AbortSignal,
): Promise<HVACEnergyEstimate[]> {
  const response = await request<unknown>(`/api/zones/${encodeURIComponent(zoneCode)}/hvac-energy-history/`, {
    query: { start, end },
    signal,
  });
  if (!isRecord(response) || response.zone_code !== zoneCode || !Array.isArray(response.estimates)) {
    throw new Error("La réponse de l’historique énergétique est invalide.");
  }

  const estimates: HVACEnergyEstimate[] = [];
  const rejected: Array<{ id: unknown; generated_at: unknown; reason: string }> = [];
  for (const rawEstimate of response.estimates) {
    const normalized = normalizeLegacyHVACEnergyEstimate(rawEstimate);
    const estimate = normalized.reason
      ? null
      : parseHVACEnergyEstimateData(normalized.value);
    const reason =
      normalized.reason ??
      (estimate === null
        ? "Enregistrement incompatible avec le contrat d’historique HVAC."
        : estimate.zone_code !== zoneCode
          ? "Le code de zone de l’enregistrement ne correspond pas à la requête."
          : null);

    if (reason) {
      rejected.push({
        id: isRecord(rawEstimate) ? rawEstimate.hvac_energy_estimate_id : null,
        generated_at: isRecord(rawEstimate) ? rawEstimate.generated_at : null,
        reason,
      });
    } else if (estimate) {
      estimates.push(estimate);
    }
  }

  if (rejected.length) {
    console.warn("Des enregistrements de l’historique HVAC ont été ignorés.", {
      zoneCode,
      rejected,
    });
  }
  return estimates;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
