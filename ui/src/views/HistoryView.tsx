import { CalendarDays, ChevronRight } from "lucide-react";
import { Zap } from "lucide-react";
import { useMemo, useState } from "react";
import { CorrelationPanel } from "../components/charts/correlation/CorrelationPanel";
import { ChartStatus } from "../components/charts/ChartStatus";
import { HistoryChart } from "../components/charts/HistoryChart";
import { HVACEnergyHistoryChart } from "../components/charts/HVACEnergyHistoryChart";
import { HistoryStats } from "../components/charts/HistoryStats";
import { Loading } from "../components/common/Feedback";
import { PageHeader } from "../components/common/PageHeader";
import { OutdoorWeather } from "../components/dashboard/OutdoorWeather";
import { PeriodSelector } from "../components/forms/PeriodSelector";
import { CORRELATION_METRICS, METRIC_UNITS, METRIC_VISUALS } from "../constants/metrics";
import { useHVACEnergyHistory } from "../composables/useHVACEnergyHistory";
import { useHistoryFilters } from "../composables/useHistoryFilters";
import { useLiveHistories } from "../composables/useLiveHistories";
import { useNow } from "../composables/useNow";
import { useObservationPeriod } from "../composables/useObservationPeriod";
import { isClimatePredictionZoneCode } from "../resources/climatePrediction";
import { useDashboard } from "../stores/dashboardStore";
import { MIN_POINTS, toSeries } from "../utils/correlation";
import { buildHVACEnergyChartPoints } from "../utils/hvacEnergyChart";
import {
  capitalize,
  formatBucket,
  formatReadingTime,
  formatSince,
  formatValue,
  formatZoneType,
  zoneDisplayName,
} from "../utils/format";
import { formatHVACEnergyWh, hvacEnergyWh } from "../utils/hvacEnergy";
import { isFresh, observationTime, readingKey } from "../utils/observations";

/**
 * Analyse historique : choix de l'espace, de la mesure et de la période
 * d'observation, courbe agrégée, statistiques et corrélations.
 *
 * L'historique est chargé une fois par sélection, puis complété en direct
 * par les mesures reçues sur le WebSocket (aucun rechargement périodique).
 */
export function HistoryView() {
  const [energySelected, setEnergySelected] = useState(false);
  const {
    zones,
    latest,
    climatePredictions,
    weatherSnapshot,
    hvacEnergyEstimates,
    loading: dashboardLoading,
  } = useDashboard();
  const { zone, metric, availableMetrics, selectZone, selectMetric } = useHistoryFilters(zones);
  const { period, resolved, window: shown, apply, refresh } = useObservationPeriod();
  const hvacHistory = useHVACEnergyHistory(zone?.code ?? null, resolved);

  const correlationMetrics = CORRELATION_METRICS.filter((item) => zone?.metrics.includes(item));
  const correlationSupported = !energySelected && correlationMetrics.length >= 2;
  // Deux chargements indépendants : les mesures de corrélation (partagées
  // avec le graphique) et, si besoin, la mesure affichée hors corrélation.
  // Passer d'un onglet à une mesure déjà chargée ne relance aucune requête.
  const inCorrelation = correlationSupported && correlationMetrics.includes(metric as never);
  const correlationLive = useLiveHistories(
    zone?.code ?? null,
    correlationSupported ? correlationMetrics : [],
    resolved,
    shown,
  );
  const metricLive = useLiveHistories(
    zone?.code ?? null,
    energySelected || inCorrelation ? [] : [metric],
    resolved,
    shown,
  );
  const live = inCorrelation ? correlationLive : metricLive;
  const historyData = live.histories[metric] ?? null;
  const historyError = live.error ?? live.errors[metric] ?? null;

  // Tableau de taille fixe (une entrée par mesure de corrélation) : la
  // mémorisation ne dépend que des historiques réellement modifiés.
  const correlationHistories = CORRELATION_METRICS.map((item) =>
    correlationMetrics.includes(item) ? correlationLive.histories[item] : undefined,
  );
  const series = useMemo(() => {
    if (!correlationSupported) return null;
    const loaded = CORRELATION_METRICS.flatMap((item, index) => {
      const history = correlationHistories[index];
      return history ? [toSeries(history, item)] : [];
    });
    if (loaded.length < correlationMetrics.length) return null;
    return loaded.filter((item) => item.values.size >= MIN_POINTS);
  }, [correlationSupported, correlationMetrics.length, ...correlationHistories]);
  const hvacPoints = useMemo(
    () => buildHVACEnergyChartPoints(hvacHistory.estimates, shown.start.getTime(), shown.end.getTime()),
    [hvacHistory.estimates, shown.start, shown.end],
  );
  const now = useNow();
  const correlationError =
    correlationLive.error ?? correlationMetrics.map((item) => correlationLive.errors[item]).find(Boolean) ?? null;

  if (dashboardLoading && !zones.length)
    return (
      <main className="dashboard page-view">
        <Loading label="Chargement des espaces…" />
      </main>
    );

  const current = zone ? latest.get(readingKey(zone.code, metric)) : undefined;
  const currentEstimate = zone ? hvacEnergyEstimates.get(zone.code) : undefined;
  const currentEnergy = hvacEnergyWh(currentEstimate, "current");
  const futureEnergy = hvacEnergyWh(currentEstimate, "future_h1");
  const prediction =
    zone && isClimatePredictionZoneCode(zone.code) ? climatePredictions.get(zone.code) : undefined;
  const upcomingPrediction = prediction && Date.parse(prediction.target_at) > now ? prediction : undefined;
  const zoneObservations = zone
    ? zone.metrics.map((type) => ({ type, observation: latest.get(readingKey(zone.code, type)) }))
    : [];
  const currentStale = current != null && !isFresh(current, now);
  const currentTime = current ? formatReadingTime(observationTime(current), new Date(now)) : "";
  const currentSince = current ? formatSince(observationTime(current), new Date(now)) : "";
  // Période vide alors que le capteur a déjà mesuré : le dire, plutôt qu'un
  // graphique vide qui semble « ne pas charger ».
  const emptyLabel =
    current && Date.parse(observationTime(current)) < shown.start.getTime()
      ? `Aucune mesure sur cette période. Dernière mesure reçue ${currentSince} — ce capteur n’envoie plus de données (ou elles n’arrivent plus au serveur).`
      : undefined;
  const points = historyData?.points ?? [];
  const spanMs = shown.end.getTime() - shown.start.getTime();

  return (
    <main className="dashboard page-view">
      <PageHeader
        icon={CalendarDays}
        overline="Analyse historique"
        title="Historique par espace"
        description="Choisissez un espace, une mesure et une période d’observation."
      />
      <section className="history-workspace">
        <aside className="space-selector" aria-label="Sélectionner un espace">
          <span className="section-kicker">Espaces suivis</span>
          {zones.map((item) => {
            const metrics = item.metrics;
            const readings = metrics.map((type) => latest.get(readingKey(item.code, type)));
            const fresh = readings.filter((reading) => isFresh(reading, now)).length;
            const newest = readings
              .filter((reading) => reading != null)
              .map(observationTime)
              .sort()
              .at(-1);
            return (
              <button
                key={item.code}
                type="button"
                className={zone?.code === item.code ? "active" : ""}
                aria-pressed={zone?.code === item.code}
                onClick={() => selectZone(item.code)}
              >
                <span>{zoneDisplayName(item)}</span>
                {fresh === 0 && newest ? (
                  <small className="stale">
                    {formatZoneType(item.zone_type)} · aucune donnée depuis {formatSince(newest, new Date(now))}
                  </small>
                ) : (
                  <small>
                    {formatZoneType(item.zone_type)} · {fresh}/{metrics.length} mesures à jour
                  </small>
                )}
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            );
          })}
        </aside>
        <div className="history-main">
          {!zone ? (
            <p className="muted-note">Aucun espace disponible.</p>
          ) : (
            <>
              <div className="history-title">
                <div>
                  <span>{formatZoneType(zone.zone_type)}</span>
                  <h2>{zoneDisplayName(zone)}</h2>
                </div>
                <div className="current-reading">
                  <span>Dernière mesure reçue</span>
                  <strong>{current ? `${formatValue(current.value, metric)} ${METRIC_UNITS[metric]}` : "—"}</strong>
                  <small className={currentStale ? "stale" : undefined}>
                    {current ? (currentStale ? `Aucune mesure depuis ${currentSince}` : currentTime) : "Aucune mesure"}
                  </small>
                </div>
              </div>
              <section className="history-context" aria-label="Dernières données de l’espace">
                <div className="history-context-heading">
                  <div>
                    <span className="section-kicker">Données disponibles</span>
                    <h3>Dernières mesures de l’espace</h3>
                  </div>
                </div>
                <div className="history-context-grid">
                  {zoneObservations.map(({ type, observation }) => (
                    <article key={type}>
                      <span>{METRIC_VISUALS[type].label}</span>
                      <strong>
                        {observation
                          ? `${formatValue(observation.value, type)} ${METRIC_UNITS[type]}`
                          : "Indisponible"}
                      </strong>
                      <small>
                        {observation
                          ? `${observation.quality_status === "normal" ? "Mesure réelle" : `Qualité ${observation.quality_status}`} · ${formatReadingTime(observationTime(observation), new Date(now))}`
                          : "Aucune observation disponible"}
                      </small>
                    </article>
                  ))}
                </div>
                <div className="history-context-grid">
                  <article>
                    <span>Prévision IA intérieure H+1</span>
                    <strong>
                      {upcomingPrediction
                        ? `${formatValue(upcomingPrediction.predicted_temperature_c, "temperature")} °C · ${formatValue(upcomingPrediction.predicted_humidity_percent, "humidity")} %`
                        : "Indisponible"}
                    </strong>
                    <small>
                      {upcomingPrediction
                        ? `Prévision pour ${formatReadingTime(upcomingPrediction.target_at, new Date(now))}`
                        : "Aucune prévision future disponible"}
                    </small>
                  </article>
                  <article className="history-hvac-current">
                    <span>Estimation HVAC actuelle</span>
                    <strong>{currentEnergy == null ? "Indisponible" : `${formatHVACEnergyWh(currentEnergy)} Wh`}</strong>
                  </article>
                  <article className="history-hvac-current">
                    <span>Estimation HVAC H+1</span>
                    <strong>{futureEnergy == null ? "Indisponible" : `${formatHVACEnergyWh(futureEnergy)} Wh`}</strong>
                  </article>
                </div>
              </section>
              <section className="history-context" aria-label="Conditions extérieures communes">
                <div className="history-context-heading">
                  <div>
                    <span className="section-kicker">Conditions extérieures</span>
                    <h3>Météo Open-Meteo commune</h3>
                  </div>
                  <small>Source externe partagée, non spécifique à cet espace.</small>
                </div>
                {weatherSnapshot ? (
                  <OutdoorWeather compact />
                ) : (
                  <p className="muted-note">Météo extérieure indisponible.</p>
                )}
              </section>
              <div className="metric-tabs" role="tablist" aria-label="Mesure">
                {availableMetrics.map((type) => {
                  const Icon = METRIC_VISUALS[type].icon;
                  return (
                    <button
                      type="button"
                      role="tab"
                      aria-selected={metric === type}
                      key={type}
                      className={metric === type ? "active" : ""}
                      onClick={() => {
                        setEnergySelected(false);
                        selectMetric(type);
                      }}
                    >
                      <Icon size={16} aria-hidden="true" />
                      {METRIC_VISUALS[type].label}
                      <i className={latest.has(readingKey(zone.code, type)) ? "available" : "missing"} />
                    </button>
                  );
                })}
                <button
                  type="button"
                  role="tab"
                  aria-selected={energySelected}
                  className={energySelected ? "active" : ""}
                  onClick={() => setEnergySelected(true)}
                >
                  <Zap size={16} aria-hidden="true" />
                  Énergie HVAC
                </button>
              </div>
              <PeriodSelector
                period={period}
                resolved={shown}
                onApply={apply}
                onRefresh={() => {
                  // Une période glissante est recalculée (nouvelles bornes) ;
                  // une période fixe est simplement rechargée.
                  if (resolved.live) refresh();
                  else {
                    correlationLive.reload();
                    metricLive.reload();
                    hvacHistory.reload();
                  }
                }}
                busy={energySelected ? hvacHistory.loading : live.loading}
              />
              <section
                className="history-chart-card"
                aria-busy={energySelected ? hvacHistory.loading : live.loading}
                aria-label={energySelected ? "Graphique historique énergétique HVAC" : "Graphique historique des mesures"}
              >
                <div className="chart-heading">
                  <div>
                    <span>{energySelected ? "Estimations énergétiques HVAC expérimentales" : METRIC_VISUALS[metric].label}</span>
                    <strong>{capitalize(shown.label)}</strong>
                  </div>
                  {!energySelected && (
                    <small>
                      {historyData
                        ? `Moyennes par créneau de ${formatBucket(historyData.bucket_minutes)}`
                        : " "}
                      {live.loading && historyData ? " · actualisation…" : ""}
                    </small>
                  )}
                </div>
                <div className="chart-wrap">
                  {energySelected ? (
                    <>
                      <ChartStatus
                        loading={hvacHistory.loading}
                        error={hvacHistory.error}
                        empty={!hvacPoints.length}
                        onRetry={hvacHistory.reload}
                        emptyLabel="Aucune estimation HVAC persistée pour cette période."
                      />
                      {!hvacHistory.error && hvacPoints.length > 0 && <HVACEnergyHistoryChart points={hvacPoints} />}
                    </>
                  ) : (
                    <>
                      <ChartStatus
                        loading={live.loading}
                        error={historyError}
                        empty={!points.length}
                        onRetry={live.reload}
                        emptyLabel={emptyLabel}
                      />
                      {!historyError && points.length > 0 && (
                        <HistoryChart points={points} metric={metric} unit={historyData?.unit ?? ""} spanMs={spanMs} />
                      )}
                    </>
                  )}
                </div>
                {!energySelected && <HistoryStats history={historyData} metric={metric} />}
              </section>
              {!energySelected && (
                <CorrelationPanel
                  supported={correlationSupported}
                  period={shown}
                  series={series}
                  loading={correlationLive.loading}
                  error={correlationError}
                  onRetry={correlationLive.reload}
                />
              )}
            </>
          )}
        </div>
      </section>
    </main>
  );
}
