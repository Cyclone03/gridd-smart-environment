import { Building2, Search } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { PageHeader } from "../components/common/PageHeader";
import { OutdoorWeather } from "../components/dashboard/OutdoorWeather";
import { ZoneCard } from "../components/measurements/ZoneCard";
import { LOCALE } from "../constants/app";
import { isDisplayMetricForZone } from "../constants/metrics";
import { routePath } from "../routes/definitions";
import { useDashboard } from "../stores/dashboardStore";
import { formatZoneType, zoneDisplayName } from "../utils/format";

export function SpacesView() {
  const { zones, latest, alerts, hvacEnergyEstimates, loading } = useDashboard();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const needle = query.trim().toLocaleLowerCase(LOCALE);
  const filtered = zones
    .filter((zone) => zone.metrics.some((metric) => isDisplayMetricForZone(metric, zone.code)))
    .filter((zone) =>
      `${zoneDisplayName(zone)} ${formatZoneType(zone.zone_type)}`.toLocaleLowerCase(LOCALE).includes(needle),
    );

  return (
    <main className="dashboard page-view">
      <PageHeader
        icon={Building2}
        overline="Espaces"
        title="Tous les espaces surveillés"
        description="Dernières mesures reçues, sans remplacer les valeurs absentes."
      />
      <section className="availability-card spaces-weather" aria-label="Conditions extérieures communes">
        <p className="muted-note">Météo Open-Meteo commune aux espaces, non spécifique à une zone.</p>
        <OutdoorWeather compact />
      </section>
      <section className="spaces-section">
        <div className="section-bar">
          <div>
            <span className="section-kicker">Toutes les zones</span>
            <h2>Espaces surveillés</h2>
            <p className="muted-note">Valeurs HVAC affichées en milliers de Wh.</p>
          </div>
          <label className="search-box">
            <Search size={17} aria-hidden="true" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Rechercher un espace"
              aria-label="Rechercher un espace"
            />
          </label>
        </div>
        <div className="zones-grid">
          {loading
            ? Array.from({ length: 6 }, (_, index) => <div className="zone-card skeleton" key={index} />)
            : filtered.map((zone) => (
                <ZoneCard
                  key={zone.code}
                  zone={zone}
                  latest={latest}
                  hvacEstimate={hvacEnergyEstimates.get(zone.code)}
                  alertCount={alerts.filter((alert) => alert.zone === zone.id).length}
                  onHistory={() => navigate(`${routePath("history")}?zone=${encodeURIComponent(zone.code)}`)}
                />
              ))}
          {!loading && !filtered.length && <p className="muted-note">Aucun espace ne correspond à la recherche.</p>}
        </div>
      </section>
    </main>
  );
}
