import { Activity, Building2, Clock3, Droplets, Thermometer, Users, Volume2, Zap } from "lucide-react";
import type { ReactNode } from "react";
import { SummaryCard } from "../components/common/SummaryCard";
import { ClimatePredictions } from "../components/dashboard/ClimatePredictions";
import { useNow } from "../composables/useNow";
import { SITE_LABEL } from "../constants/app";
import { DISPLAY_METRICS, isDisplayMetricForZone, METRIC_VISUALS } from "../constants/metrics";
import { GRIDD_LAB_ZONE_CODE } from "../constants/zones";
import type { HVACEnergyEstimate } from "../resources/hvacEnergyEstimate";
import { useDashboard } from "../stores/dashboardStore";
import { formatLongDate, formatReadingTime, formatValue } from "../utils/format";
import { averageAvailableHVACEnergy, formatHVACEnergyWh } from "../utils/hvacEnergy";
import { occupancyRate } from "../utils/indicators";
import { averageLatest, isFresh, readingKey, totalLatest } from "../utils/observations";

type HVACVariantName = "current" | "future_h1";

function HVACVariantDetails({
  estimate,
  variant,
}: {
  estimate: HVACEnergyEstimate | undefined;
  variant: HVACVariantName;
}): ReactNode {
  if (!estimate) return <p className="hvac-unavailable">Indisponible</p>;
  const status = variant === "current" ? estimate.current_status : estimate.future_h1_status;
  const values = variant === "current" ? estimate.current : estimate.future_h1;
  if (status === "unavailable" || !values) {
    return <p className="hvac-unavailable">Indisponible</p>;
  }
  const energyWh = "basis" in values ? values.partial_subtotal_energy_wh : values.estimated_energy_wh;
  return (
    <div className="hvac-estimate-value">
      <strong>{formatHVACEnergyWh(energyWh)} Wh</strong>
    </div>
  );
}

/** Vue d'ensemble : synthèse des dernières mesures de tous les espaces. */
export function OverviewView() {
  const {
    zones,
    latest,
    lastUpdate,
    hvacEnergyEstimates,
  } = useDashboard();
  const now = useNow();
  const visibleZones = zones.filter((zone) =>
    zone.metrics.some((metric) => isDisplayMetricForZone(metric, zone.code)),
  );
  // Seules les mesures à jour entrent dans les moyennes.
  const temperature = averageLatest(visibleZones, latest, "temperature", now);
  const humidity = averageLatest(visibleZones, latest, "humidity", now);
  const sound = averageLatest(visibleZones, latest, "sound_level", now);
  // Personnes présentes : somme des comptages à jour (caméra du laboratoire).
  const occupancy = totalLatest(
    visibleZones.filter((zone) => zone.code === GRIDD_LAB_ZONE_CODE),
    latest,
    "occupancy",
    now,
  );
  const coverage = (stat: { count: number; expected: number }) => `${stat.count}/${stat.expected} espaces à jour`;
  const estimates = zones.flatMap((zone) => {
    const estimate = hvacEnergyEstimates.get(zone.code);
    return estimate ? [estimate] : [];
  });
  const currentHVAC = averageAvailableHVACEnergy(estimates, "current");
  const futureHVAC = averageAvailableHVACEnergy(estimates, "future_h1");
  const hvacValue = (averageWh: number | null) =>
    averageWh == null ? "—" : `${formatHVACEnergyWh(averageWh)} Wh`;
  const hvacCount = (count: number) =>
    `${count} zone${count === 1 ? "" : "s"} prise${count === 1 ? "" : "s"} en compte`;

  return (
    <main className="dashboard">
      <header className="overview-head">
        <div>
          <span className="overline">
            <Activity size={15} aria-hidden="true" /> Vue d’ensemble
          </span>
          <h1>État environnemental du laboratoire</h1>
          <p>Synthèse des dernières mesures reçues.</p>
        </div>
        <div className="overview-context">
          <span>{SITE_LABEL}</span>
          <strong>{formatLongDate(new Date())}</strong>
          <small>Dernière mesure : {formatReadingTime(lastUpdate, new Date(now))}</small>
        </div>
      </header>
      <section className="summary-grid three-columns" aria-label="Indicateurs">
        <SummaryCard
          label="Espaces suivis"
          value={String(visibleZones.length)}
          detail="zones actives"
          icon={Building2}
          tone="green"
        />
        <SummaryCard
          label="Température moyenne"
          value={temperature.value == null ? "—" : `${formatValue(temperature.value, "temperature")} °C`}
          detail={coverage(temperature)}
          icon={Thermometer}
          tone="amber"
        />
        <SummaryCard
          label="Humidité moyenne"
          value={humidity.value == null ? "—" : `${formatValue(humidity.value, "humidity")} %`}
          detail={coverage(humidity)}
          icon={Droplets}
          tone="blue"
        />
        <SummaryCard
          label="Niveau sonore moyen"
          value={sound.value == null ? "—" : `${formatValue(sound.value, "sound_level")} dBA`}
          detail={coverage(sound)}
          icon={Volume2}
          tone="violet"
        />
        <SummaryCard
          label="Occupation du laboratoire"
          value={occupancy.value == null ? "—" : `${formatValue(occupancy.value, "occupancy")} pers.`}
          detail={occupancy.value == null ? coverage(occupancy) : `${occupancyRate(occupancy.value)} % de la capacité`}
          icon={Users}
          tone="red"
        />
      </section>
      <section className="summary-grid three-columns" aria-label="Estimations énergétiques HVAC">
        <SummaryCard
          label="HVAC — conditions actuelles"
          value={hvacValue(currentHVAC.averageWh)}
          detail={hvacCount(currentHVAC.count)}
          icon={Zap}
          tone="amber"
        />
        <SummaryCard
          label="HVAC — prévision H+1"
          value={hvacValue(futureHVAC.averageWh)}
          detail={hvacCount(futureHVAC.count)}
          icon={Clock3}
          tone="blue"
        />
      </section>
      <section className="availability-card hvac-estimates" aria-label="Détail des estimations énergétiques HVAC">
        <h2>Estimations par espace</h2>
        <div className="hvac-estimate-list">
          {visibleZones.map((zone) => {
            const estimate = hvacEnergyEstimates.get(zone.code);
            return (
              <article className="hvac-estimate-zone" key={zone.code}>
                <h3>{zone.name}</h3>
                <div className="hvac-estimate-variants">
                  <section aria-label={`${zone.name} — actuel`}>
                    <h4>Actuel</h4>
                    <HVACVariantDetails estimate={estimate} variant="current" />
                  </section>
                  <section aria-label={`${zone.name} — prévision H+1`}>
                    <h4>H+1</h4>
                    <HVACVariantDetails estimate={estimate} variant="future_h1" />
                  </section>
                </div>
              </article>
            );
          })}
        </div>
      </section>
      <section className="availability-card">
        <div>
          <span className="section-kicker">Mesures à jour</span>
          <h2>Disponibilité par type de mesure</h2>
        </div>
        <div className="availability-grid">
          {DISPLAY_METRICS.map((type) => {
            const equipped = visibleZones.filter(
              (zone) => zone.metrics.includes(type) && isDisplayMetricForZone(type, zone.code),
            );
            const count = equipped.filter((zone) => isFresh(latest.get(readingKey(zone.code, type)), now)).length;
            const Icon = METRIC_VISUALS[type].icon;
            return (
              <div key={type}>
                <Icon size={18} style={{ color: METRIC_VISUALS[type].color }} aria-hidden="true" />
                <span>{METRIC_VISUALS[type].label}</span>
                <strong>
                  {count}/{equipped.length}
                </strong>
              </div>
            );
          })}
        </div>
      </section>
      <ClimatePredictions />
    </main>
  );
}
