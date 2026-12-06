import { GRIDD_CAPACITY } from "../constants/indicators";

const round1 = (value: number) => Math.round(value * 10) / 10;

/** Taux d'occupation (%) par rapport à la capacité de référence. */
export function occupancyRate(occupants: number, capacity = GRIDD_CAPACITY): number {
  return round1((occupants / capacity) * 100);
}
