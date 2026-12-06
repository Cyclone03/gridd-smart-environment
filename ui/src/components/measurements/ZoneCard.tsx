import { useNow } from "../../composables/useNow";
import { STALE_READING_MS } from "../../constants/app";
import { isDisplayMetricForZone } from "../../constants/metrics";
import { isClimatePredictionZoneCode } from "../../resources/climatePrediction";
import type { HVACEnergyEstimate } from "../../resources/hvacEnergyEstimate";
import type { Zone } from "../../resources/zone";
import { useDashboard } from "../../stores/dashboardStore";
import { formatDateTime, formatReadingTime, formatValue, formatZoneType, zoneDisplayName } from "../../utils/format";
import { formatHVACEnergyWh, hvacEnergyWh } from "../../utils/hvacEnergy";
import { observationTime, readingKey, type LatestReadings } from "../../utils/observations";
import { MetricTile } from "./MetricTile";

/** Carte d'un espace : dernières mesures des capteurs réellement installés. */
export function ZoneCard({
  zone,
  latest,
  hvacEstimate,
  alertCount,
  onHistory,
}: {
  zone: Zone;
  latest: LatestReadings;
  hvacEstimate?: HVACEnergyEstimate;
  alertCount: number;
  onHistory: () => void;
}) {
  const metrics = zone.metrics.filter((metric) => isDisplayMetricForZone(metric, zone.code));
  const newest = metrics
    .map((type) => latest.get(readingKey(zone.code, type)))
    .filter((item) => item != null)
    .map(observationTime)
    .sort()
    .at(-1);
  const now = useNow();
  // Plus aucune mesure récente dans cet espace : capteurs muets ou données
  // qui n'arrivent plus au serveur.
  const silent = newest != null && now - Date.parse(newest) > STALE_READING_MS;
  const { climatePredictions, climatePredictionsLoading } = useDashboard();
  // Prévision IA seulement pour les espaces qui ont un modèle (pas le
  // laboratoire entier, suivi pour son occupation).
  const hasPrediction = isClimatePredictionZoneCode(zone.code);
  const prediction = isClimatePredictionZoneCode(zone.code) ? climatePredictions.get(zone.code) : undefined;
  const upcomingPrediction = prediction && Date.parse(prediction.target_at) > now ? prediction : undefined;
  const currentEnergy = hvacEnergyWh(hvacEstimate, "current");
  const futureEnergy = hvacEnergyWh(hvacEstimate, "future_h1");

  return (
    <article className="zone-card">
      <div className="zone-card-head">
        <div>
          <span className="zone-type">{formatZoneType(zone.zone_type)}</span>
          <h3>{zoneDisplayName(zone)}</h3>
        </div>
        {(alertCount > 0 || silent) && (
          <div className="zone-card-badges">
            {silent && <span className="zone-stale-badge">Pas de données récentes</span>}
            {alertCount > 0 && (
              <span className="zone-alert-count">
                {alertCount} alerte{alertCount > 1 ? "s" : ""}
              </span>
            )}
          </div>
        )}
      </div>
      <div className="zone-metrics">
        {metrics.length ? (
          metrics.map((type) => (
            <MetricTile key={type} type={type} observation={latest.get(readingKey(zone.code, type))} now={now} />
          ))
        ) : (
          <p className="muted-note">Aucun capteur actif dans cet espace.</p>
        )}
      </div>
      {hasPrediction && (
        <section className="zone-climate">
          <div className="zone-prediction">
            <h4>Prévision intérieure</h4>
            <div className="zone-prediction-values">
              <p>
                <span>Température prévue</span>
                <strong>
                  {upcomingPrediction ? `${formatValue(upcomingPrediction.predicted_temperature_c, "temperature")} °C` : "—"}
                </strong>
              </p>
              <p>
                <span>Humidité prévue</span>
                <strong>
                  {upcomingPrediction ? `${formatValue(upcomingPrediction.predicted_humidity_percent, "humidity")} %` : "—"}
                </strong>
              </p>
            </div>
            {upcomingPrediction ? (
              <small>Pour le {formatDateTime(upcomingPrediction.target_at)}</small>
            ) : (
              <small>{climatePredictionsLoading ? "Chargement…" : "Indisponible"}</small>
            )}
          </div>
        </section>
      )}
      <section className="zone-energy" aria-label="Estimations énergétiques HVAC">
        <h4>Estimations énergétiques HVAC</h4>
        <div>
          <p>
            <span>Actuel</span>
            <strong>{currentEnergy == null ? "Indisponible" : `${formatHVACEnergyWh(currentEnergy)} Wh`}</strong>
          </p>
          <p>
            <span>H+1</span>
            <strong>{futureEnergy == null ? "Indisponible" : `${formatHVACEnergyWh(futureEnergy)} Wh`}</strong>
          </p>
        </div>
      </section>
      <div className="zone-card-foot">
        <span>Dernière mesure : {formatReadingTime(newest, new Date(now))}</span>
        <button type="button" onClick={onHistory}>
          Voir l’historique
        </button>
      </div>
    </article>
  );
}
