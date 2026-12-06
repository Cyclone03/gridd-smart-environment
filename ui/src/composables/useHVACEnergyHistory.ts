import { useCallback, useEffect, useState } from "react";
import { errorMessage, isAbortError } from "../requests/httpClient";
import type { HVACEnergyEstimate } from "../resources/hvacEnergyEstimate";
import type { ResolvedPeriod } from "../resources/period";
import { fetchHVACEnergyHistory } from "../services/hvacEnergyHistoryService";

export function useHVACEnergyHistory(zoneCode: string | null, period: ResolvedPeriod) {
  const [estimates, setEstimates] = useState<HVACEnergyEstimate[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadId, setReloadId] = useState(0);

  const reload = useCallback(() => setReloadId((current) => current + 1), []);
  const start = period.start.getTime();
  const end = period.end.getTime();

  useEffect(() => {
    if (!zoneCode) {
      setEstimates([]);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void fetchHVACEnergyHistory(zoneCode, new Date(start), new Date(end), controller.signal)
      .then(setEstimates)
      .catch((cause: unknown) => {
        if (!isAbortError(cause)) setError(errorMessage(cause, "Impossible de charger l’historique énergétique."));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [zoneCode, start, end, reloadId]);

  return { estimates, loading, error, reload };
}
