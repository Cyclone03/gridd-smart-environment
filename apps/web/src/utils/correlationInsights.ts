/**
 * Interprétation en français des corrélations calculées par ./correlation.ts.
 * Les explications physiques sont des pistes de lecture, pas des diagnostics.
 */
import { METRIC_VISUALS, type CorrelationMetric } from "../constants/metrics";
import type { PairResult } from "./correlation";
import { formatNumber } from "./format";

/** Formes grammaticales utilisées dans les phrases générées. */
const GRAMMAR: Record<CorrelationMetric, { the: string; of: string; to: string }> = {
  temperature: { the: "la température", of: "de la température", to: "à la température" },
  humidity: { the: "l’humidité", of: "de l’humidité", to: "à l’humidité" },
  sound_level: { the: "le niveau sonore", of: "du niveau sonore", to: "au niveau sonore" },
};

const label = (metric: CorrelationMetric) => METRIC_VISUALS[metric].label;

export function signed(value: number, digits = 2) {
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${formatNumber(Math.abs(value), digits)}`;
}

export function formatP(p: number | null) {
  if (p == null) return "—";
  if (p < 0.001) return "< 0,001";
  return formatNumber(p, 3);
}

export function pairLabel(pair: PairResult) {
  return `${label(pair.a)} ↔ ${label(pair.b)}`;
}

export function controlPhrase(metric: CorrelationMetric) {
  return GRAMMAR[metric].the;
}
