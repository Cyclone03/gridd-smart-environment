import type { HVACEstimateStatus, HVACEnergyEstimate } from "../resources/hvacEnergyEstimate";
import { hvacEnergyWh } from "./hvacEnergy";

export interface HVACEnergyChartPoint {
  timestamp: number;
  currentWh: number | null;
  futureH1Wh: number | null;
  currentGeneratedAt?: string;
  currentStatus?: HVACEstimateStatus;
  futureGeneratedAt?: string;
  futureTargetAt?: string;
  futureStatus?: HVACEstimateStatus;
}

interface IndexedPoint extends HVACEnergyChartPoint {
  currentEstimateId?: number;
  futureEstimateId?: number;
}

export function buildHVACEnergyChartPoints(
  estimates: readonly HVACEnergyEstimate[],
  start: number,
  end: number,
): HVACEnergyChartPoint[] {
  const uniqueEvents = new Set<string>();
  const points = new Map<number, IndexedPoint>();

  for (const estimate of estimates) {
    if (uniqueEvents.has(estimate.hvac_energy_estimate_event_id)) continue;
    uniqueEvents.add(estimate.hvac_energy_estimate_event_id);
    const generatedAt = Date.parse(estimate.generated_at);
    if (!Number.isFinite(generatedAt)) continue;

    const currentWh = hvacEnergyWh(estimate, "current");
    if (currentWh !== null && generatedAt >= start && generatedAt <= end) {
      const point = getPoint(points, generatedAt);
      if (isNewerEstimate(generatedAt, estimate.hvac_energy_estimate_id, point.currentGeneratedAt, point.currentEstimateId)) {
        point.currentWh = currentWh;
        point.currentGeneratedAt = estimate.generated_at;
        point.currentStatus = estimate.current_status;
        point.currentEstimateId = estimate.hvac_energy_estimate_id;
      }
    }

    const futureWh = hvacEnergyWh(estimate, "future_h1");
    const futureValues = estimate.future_h1;
    if (futureWh === null || !futureValues || !("target_at" in futureValues) || !futureValues.target_at) continue;
    const targetAt = Date.parse(futureValues.target_at);
    if (!Number.isFinite(targetAt) || targetAt < start || generatedAt > end) continue;
    const point = getPoint(points, targetAt);
    if (isNewerEstimate(generatedAt, estimate.hvac_energy_estimate_id, point.futureGeneratedAt, point.futureEstimateId)) {
      point.futureH1Wh = futureWh;
      point.futureGeneratedAt = estimate.generated_at;
      point.futureTargetAt = futureValues.target_at;
      point.futureStatus = estimate.future_h1_status;
      point.futureEstimateId = estimate.hvac_energy_estimate_id;
    }
  }

  return [...points.values()]
    .sort((left, right) => left.timestamp - right.timestamp)
    .map(({ currentEstimateId: _currentId, futureEstimateId: _futureId, ...point }) => point);
}

function getPoint(points: Map<number, IndexedPoint>, timestamp: number): IndexedPoint {
  let point = points.get(timestamp);
  if (!point) {
    point = { timestamp, currentWh: null, futureH1Wh: null };
    points.set(timestamp, point);
  }
  return point;
}

function isNewerEstimate(
  generatedAt: number,
  id: number,
  knownGeneratedAt?: string,
  knownId?: number,
): boolean {
  if (knownGeneratedAt === undefined || knownId === undefined) return true;
  const difference = generatedAt - Date.parse(knownGeneratedAt);
  return difference > 0 || (difference === 0 && id > knownId);
}
