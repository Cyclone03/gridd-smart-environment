import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { REALTIME_RECONNECT_MS } from "../src/constants/app";
import type { HVACEnergyEstimate } from "../src/resources/hvacEnergyEstimate";
import type { Zone } from "../src/resources/zone";
import { alert, climatePrediction, dashboardApi, history, observations, renderApp, rule, weatherSnapshot, zones } from "./helpers";

describe("routes et vues principales", () => {
  it("affiche la vue d'ensemble avec les données de l'API", async () => {
    dashboardApi();
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "État environnemental du laboratoire" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("22,4 °C").length).toBeGreaterThan(0));
    expect(screen.getByText("Espaces suivis").nextSibling).toHaveTextContent("2");
    // Occupation du laboratoire : 6 personnes sur une capacité de 30.
    expect(screen.getByText("Occupation du laboratoire").nextSibling).toHaveTextContent("6 pers.");
    expect(screen.getByText("20 % de la capacité")).toBeInTheDocument();
    expect(screen.queryByText("Indice de confort sonore")).not.toBeInTheDocument();
    expect(screen.queryByText("Confort thermique")).not.toBeInTheDocument();
    expect(screen.queryByText("Énergie estimée (24 h)")).not.toBeInTheDocument();
    expect(screen.queryByText("Nombre de personnes dans le GRIDD")).not.toBeInTheDocument();
    expect(screen.queryByText("Taux d'occupation")).not.toBeInTheDocument();
    const currentEnergyCard = screen.getByText("HVAC — conditions actuelles").closest(".summary-card")?.textContent ?? "";
    const futureEnergyCard = screen.getByText("HVAC — prévision H+1").closest(".summary-card")?.textContent ?? "";
    expect(currentEnergyCard).toContain("—");
    expect(futureEnergyCard).toContain("—");
    expect(currentEnergyCard).not.toContain("kWh");
    expect(futureEnergyCard).not.toContain("kWh");
    const currentDetails = screen.getByRole("region", { name: "Salle de réunion — actuel" });
    const futureDetails = screen.getByRole("region", { name: "Salle de réunion — prévision H+1" });
    expect(currentDetails).toHaveTextContent("Indisponible");
    expect(futureDetails).toHaveTextContent("Indisponible");
    expect(currentDetails).not.toHaveTextContent("Données HVAC absentes");
    expect(screen.queryByRole("link", { name: "Confort" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Énergie" })).not.toBeInTheDocument();
    expect(document.title).toBe("Vue d'ensemble · GRIDD");
  });

  it("affiche les valeurs HVAC actuelles et H+1 sans détails intermédiaires", async () => {
    const partial = {
      basis: "hypothetical_hvac_scenario" as const,
      partial_subtotal_power_w: 521824.977,
      partial_subtotal_energy_wh: 521824.977,
      duration_hours: 1,
      components: {
        fan_power_w: 521824.977,
        compressor_power_w: null,
        auxiliary_power_w: null,
        condensate_pan_power_w: 0,
      },
      included_components: ["fan_power_w", "condensate_pan_power_w"],
      component_unavailable: {
        compressor_power_w: "negative_or_non_finite_result",
        auxiliary_power_w: "required_component_unavailable",
      },
      assumptions: ["Vdot=480 CFM; scénario seulement"],
      indoor_temperature_source: "gridd_observation" as const,
      indoor_humidity_source: "gridd_observation" as const,
      outdoor_temperature_source: "open_meteo_current" as const,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: null,
      weather_at: "2026-11-15T18:00:00+00:00",
      target_at: null,
    };
    const estimate: HVACEnergyEstimate = {
      hvac_energy_estimate_id: 25,
      hvac_energy_estimate_event_id: "9e94d913-9560-4b10-8f37-74675555bb00",
      zone_code: "meeting-room",
      generated_at: "2026-11-15T18:00:00+00:00",
      calculation_mode: "experimental",
      current_status: "partial",
      current_missing_inputs: ["total_power_kw_unresolved"],
      current: partial,
      future_h1_status: "partial",
      future_h1_missing_inputs: ["total_power_kw_unresolved"],
      future_h1: {
        ...partial,
        indoor_temperature_source: "ai_prediction",
        indoor_humidity_source: "ai_prediction",
        outdoor_temperature_source: "open_meteo_h1_forecast",
        target_at: "2026-11-15T19:00:00+00:00",
      },
      validation_warnings: ["hvac_estimate_is_a_hypothetical_scenario"],
    };
    dashboardApi(undefined, { hvac_energy_estimates: [estimate] });
    renderApp("/");

    const currentDetails = await screen.findByRole("region", {
      name: "Salle de réunion — actuel",
    });
    const futureDetails = screen.getByRole("region", {
      name: "Salle de réunion — prévision H+1",
    });
    expect(currentDetails).toHaveTextContent("521,82 Wh");
    expect(currentDetails).not.toHaveTextContent(/partielle|partial/i);
    expect(futureDetails).toHaveTextContent("521,82 Wh");
    expect(futureDetails).not.toHaveTextContent(/partielle|partial/i);
    expect(currentDetails).not.toHaveTextContent("W ·");
    expect(currentDetails).not.toHaveTextContent("Composantes incluses");
    expect(currentDetails).not.toHaveTextContent("Non calculées");
    expect(currentDetails).not.toHaveTextContent("Entrées");
    expect(currentDetails).not.toHaveTextContent("Hypothèses");
    expect(currentDetails).not.toHaveTextContent("Occupation");
    expect(currentDetails).not.toHaveTextContent("Expérimental");
    expect(screen.queryByText(/Moyennes HVAC expérimentales en milliers de Wh/)).not.toBeInTheDocument();
    const currentSummary = screen
      .getByText("HVAC — conditions actuelles")
      .closest(".summary-card");
    expect(currentSummary).toHaveTextContent("521,82 Wh");
    expect(currentSummary).toHaveTextContent("1 zone prise en compte");
    expect(currentSummary).not.toHaveTextContent(/partielle|partial/i);
    expect(currentSummary).not.toHaveTextContent("0,02 kWh");
  });

  it("affiche la moyenne des estimations HVAC disponibles pour l'actuel et H+1", async () => {
    const total = {
      estimated_power_w: 521824.977,
      estimated_energy_wh: 521824.977,
      duration_hours: 1,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: 1,
      weather_at: "2026-11-15T18:00:00+00:00",
    };
    const estimate: HVACEnergyEstimate = {
      hvac_energy_estimate_id: 25,
      hvac_energy_estimate_event_id: "9e94d913-9560-4b10-8f37-74675555bb00",
      zone_code: "meeting-room",
      generated_at: "2026-11-15T18:00:00+00:00",
      calculation_mode: "experimental",
      current_status: "estimated",
      current_missing_inputs: [],
      current: total,
      future_h1_status: "estimated",
      future_h1_missing_inputs: [],
      future_h1: { ...total, weather_at: "2026-11-15T19:00:00+00:00" },
      validation_warnings: [],
    };
    dashboardApi(undefined, {
      hvac_energy_estimates: [
        estimate,
        {
          ...estimate,
          hvac_energy_estimate_id: 26,
          hvac_energy_estimate_event_id: "664c8b13-c0f1-4ca0-9e83-0b427d4e5cf7",
          zone_code: "gridd",
        },
      ],
    });
    renderApp("/");

    expect(await screen.findAllByText("521,82 Wh")).toHaveLength(6);
    expect(screen.getByText("HVAC — conditions actuelles").closest(".summary-card"))
      .toHaveTextContent("521,82 Wh");
    expect(screen.getByText("HVAC — conditions actuelles").closest(".summary-card"))
      .toHaveTextContent("2 zones prises en compte");
    expect(screen.getByText("HVAC — prévision H+1").closest(".summary-card"))
      .toHaveTextContent("521,82 Wh");
    expect(screen.getByText("HVAC — prévision H+1").closest(".summary-card"))
      .toHaveTextContent("2 zones prises en compte");
  });

  it("affiche les espaces avec les seules mesures de leurs capteurs", async () => {
    const total = {
      estimated_power_w: 12345.67,
      estimated_energy_wh: 12345.67,
      duration_hours: 1,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: 0,
      weather_at: "2026-11-15T18:00:00+00:00",
    };
    const estimate: HVACEnergyEstimate = {
      hvac_energy_estimate_id: 25,
      hvac_energy_estimate_event_id: "9e94d913-9560-4b10-8f37-74675555bb00",
      zone_code: "meeting-room",
      generated_at: "2026-11-15T18:00:00+00:00",
      calculation_mode: "experimental",
      current_status: "estimated",
      current_missing_inputs: [],
      current: total,
      future_h1_status: "estimated",
      future_h1_missing_inputs: [],
      future_h1: total,
      validation_warnings: [],
    };
    dashboardApi(
      undefined,
      {
        zones: [{ ...zones[0], name: "Meeting room" }, zones[1]],
        hvac_energy_estimates: [estimate],
      },
    );
    renderApp("/spaces");
    const card = (await screen.findByRole("heading", { name: "Salle de réunion" })).closest("article")!;
    expect(within(card).getByText("Température")).toBeInTheDocument();
    expect(within(card).queryByText("Occupation")).not.toBeInTheDocument();
    const lab = screen.getByRole("heading", { name: "Laboratoire GRIDD" }).closest("article")!;
    expect(within(lab).getByText("Occupation")).toBeInTheDocument();
    expect(within(lab).getByText("6")).toBeInTheDocument();
    const energy = within(card).getByRole("region", { name: "Estimations énergétiques HVAC" });
    expect(energy).toHaveTextContent("Actuel");
    expect(energy).toHaveTextContent("H+1");
    expect(within(energy).getAllByText("12,35 Wh")).toHaveLength(2);
    // Pas de modèle IA pour le laboratoire entier : pas de prévision intérieure.
    expect(within(lab).queryByText("Prévision intérieure")).not.toBeInTheDocument();
  });

  it("distingue le statut partiel actuel de l'indisponibilité H+1 dans une carte d'espace", async () => {
    const partial = {
      basis: "hypothetical_hvac_scenario" as const,
      partial_subtotal_power_w: 1234.56,
      partial_subtotal_energy_wh: 1234.56,
      duration_hours: 1,
      components: {
        fan_power_w: 1234.56,
        compressor_power_w: null,
        auxiliary_power_w: null,
        condensate_pan_power_w: null,
      },
      included_components: ["fan_power_w"],
      component_unavailable: { compressor_power_w: "not_available" },
      assumptions: ["hypothetical"],
      indoor_temperature_source: "gridd_observation" as const,
      indoor_humidity_source: "gridd_observation" as const,
      outdoor_temperature_source: "open_meteo_current" as const,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: null,
      weather_at: "2026-11-15T18:00:00+00:00",
      target_at: null,
    };
    const estimate: HVACEnergyEstimate = {
      hvac_energy_estimate_id: 25,
      hvac_energy_estimate_event_id: "9e94d913-9560-4b10-8f37-74675555bb00",
      zone_code: "meeting-room",
      generated_at: "2026-11-15T18:00:00+00:00",
      calculation_mode: "experimental",
      current_status: "partial",
      current_missing_inputs: ["compressor_power_w"],
      current: partial,
      future_h1_status: "unavailable",
      future_h1_missing_inputs: ["weather"],
      future_h1: null,
      validation_warnings: [],
    };
    dashboardApi(undefined, { hvac_energy_estimates: [estimate] });
    renderApp("/spaces");

    const card = (await screen.findByRole("heading", { name: "Salle de réunion" })).closest("article")!;
    const energy = within(card).getByRole("region", { name: "Estimations énergétiques HVAC" });
    const current = within(energy).getByText("Actuel").parentElement!;
    const future = within(energy).getByText("H+1").parentElement!;
    expect(current).not.toHaveTextContent(/partielle|partial/i);
    expect(current).toHaveTextContent("1,23 Wh");
    expect(future).toHaveTextContent("Indisponible");
    expect(future).not.toHaveTextContent(/partielle|partial/i);
  });

  it("affiche météo extérieure et prévision de l'espace sans météo H+1", async () => {
    dashboardApi((request) =>
      request.path === "/api/weather/latest/" ? { body: weatherSnapshot() } : undefined,
    );
    renderApp("/spaces");
    const card = (await screen.findByRole("heading", { name: "Salle de réunion" })).closest("article")!;
    const weather = await screen.findByRole("region", { name: "Météo extérieure" });
    expect(weather).toBeInTheDocument();
    expect(screen.getAllByRole("region", { name: "Météo extérieure" })).toHaveLength(1);
    expect(within(weather).getByText("Température actuelle")).toBeInTheDocument();
    expect(within(weather).getByText("Humidité actuelle")).toBeInTheDocument();
    expect(within(weather).getByText("19,2 °C")).toBeInTheDocument();
    expect(within(weather).getByText("55,4 %")).toBeInTheDocument();
    expect(screen.getByText("Météo Open-Meteo commune aux espaces, non spécifique à une zone.")).toBeInTheDocument();
    expect(within(card).getByText("Prévision intérieure")).toBeInTheDocument();
    expect(within(card).getByText("Température prévue")).toBeInTheDocument();
    expect(within(card).getByText("Humidité prévue")).toBeInTheDocument();
    expect(within(card).getAllByText("Indisponible").length).toBeGreaterThan(0);
  });

  it("affiche l'occupation seulement dans le laboratoire GRIDD", async () => {
    const meetingRoom: Zone = { ...zones[0], metrics: [...zones[0].metrics, "occupancy"] };
    const openWorkspace: Zone = {
      ...zones[0],
      id: 3,
      name: "Espace ouvert",
      code: "open-workspace",
      zone_type: "open_workspace",
      metrics: ["temperature", "occupancy"],
    };
    dashboardApi(undefined, { zones: [meetingRoom, openWorkspace, zones[1]] });
    renderApp("/spaces");
    const meetingCard = (await screen.findByRole("heading", { name: "Salle de réunion" })).closest("article")!;
    const openWorkspaceCard = (await screen.findByRole("heading", { name: "Espace ouvert" })).closest("article")!;
    const labCard = (await screen.findByRole("heading", { name: "Laboratoire GRIDD" })).closest("article")!;
    expect(within(meetingCard).queryByText("Occupation")).not.toBeInTheDocument();
    expect(within(openWorkspaceCard).queryByText("Occupation")).not.toBeInTheDocument();
    expect(within(labCard).getByText("Occupation")).toBeInTheDocument();
  });

  it("ne compte pas l'occupation de l'espace ouvert dans la synthèse du laboratoire", async () => {
    const openWorkspace: Zone = {
      ...zones[0],
      id: 3,
      name: "Espace ouvert",
      code: "open-workspace",
      zone_type: "open_workspace",
      metrics: ["temperature", "occupancy"],
    };
    const openWorkspaceOccupancy = {
      ...observations[1],
      id: 12,
      zone: openWorkspace.id,
      zone_code: openWorkspace.code,
      zone_name: openWorkspace.name,
      value: 20,
    };
    dashboardApi(undefined, {
      zones: [zones[0], openWorkspace, zones[1]],
      latest: [...observations, openWorkspaceOccupancy],
    });
    renderApp("/");
    await waitFor(() => {
      expect(screen.getByText("Occupation du laboratoire").nextSibling).toHaveTextContent("6 pers.");
    });
  });

  it("navigue entre les vues depuis la barre principale", async () => {
    dashboardApi();
    const user = userEvent.setup();
    const { router } = renderApp("/");
    await user.click(await screen.findByRole("link", { name: "Alertes" }));
    expect(router.state.location.pathname).toBe("/alerts");
    expect(await screen.findByText("Aucune alerte active")).toBeInTheDocument();
  });

  it("affiche une page 404 pour une adresse inconnue", async () => {
    dashboardApi();
    renderApp("/inexistant");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
  });

  it("affiche une page 404 pour les anciennes routes confort et énergie", async () => {
    dashboardApi();
    const comfortRoute = renderApp("/comfort");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
    comfortRoute.unmount();

    dashboardApi();
    renderApp("/energy");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
  });

  it("n'expose plus de connexion", async () => {
    dashboardApi();
    renderApp("/login");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Connexion/ })).not.toBeInTheDocument();
  });
});

describe("données du tableau de bord par WebSocket", () => {
  const DASHBOARD_PATHS = ["/api/zones/", "/api/observations/latest/", "/api/alerts/"];

  it("reçoit les données du tableau de bord par WebSocket et charge les prédictions par REST", async () => {
    const { requests } = dashboardApi(undefined, {
      alerts: { active: [alert()], history: [alert({ id: 2, active: false, resolution: "returned_to_normal" })] },
    });
    const user = userEvent.setup();
    renderApp("/");
    await waitFor(() => expect(screen.getAllByText("22,4 °C").length).toBeGreaterThan(0));
    await user.click(screen.getByRole("link", { name: /Alertes/ }));
    expect(await screen.findByText("Retour à la normale")).toBeInTheDocument();
    expect(requests.filter((request) => DASHBOARD_PATHS.includes(request.path))).toEqual([]);
    expect(requests.filter((request) => request.path === "/api/climate-predictions/latest/")).toHaveLength(1);
  });

  it("applique les alertes et les mesures poussées par le serveur", async () => {
    const { realtime, requests } = dashboardApi();
    renderApp("/alerts");
    expect(await screen.findByText("Aucune alerte active")).toBeInTheDocument();

    realtime.push({ event: "alerts.changed", data: { active: [alert()], history: [] } });
    expect(await screen.findByText("Température trop élevée")).toBeInTheDocument();

    realtime.push({
      event: "observation.created",
      data: { ...realtime.state.latest[0], id: 99, value: 24.8, observed_at: new Date().toISOString() },
    });

    await userEvent.setup().click(screen.getByRole("link", { name: /Vue d’ensemble|Vue d'ensemble/ }));
    await waitFor(() => expect(screen.getAllByText("24,8 °C").length).toBeGreaterThan(0));
    expect(requests.filter((request) => DASHBOARD_PATHS.includes(request.path))).toEqual([]);
  });

  it("conserve l'accès aux détails d'une alerte après son retour à la normale", async () => {
    const { realtime } = dashboardApi();
    const user = userEvent.setup();
    renderApp("/alerts");
    await screen.findByText("Aucune alerte active");

    realtime.push({ event: "alerts.changed", data: { active: [alert()], history: [] } });
    expect(await screen.findByText("Température trop élevée")).toBeInTheDocument();

    realtime.push({
      event: "alerts.changed",
      data: {
        active: [],
        history: [
          alert({
            active: false,
            resolved_at: "2026-10-27T10:01:00Z",
            resolution: "returned_to_normal",
          }),
        ],
      },
    });

    expect(await screen.findByText("Aucune alerte active")).toBeInTheDocument();
    const showDetails = await screen.findByRole("button", { name: /Afficher les détails de l’alerte/ });
    await user.click(showDetails);

    expect(screen.getByText("Température trop élevée")).toBeInTheDocument();
    expect(screen.getByText("Valeur au déclenchement")).toBeInTheDocument();
    expect(screen.getByText("29,0")).toBeInTheDocument();
  });

  it("met à jour le widget météo via le WebSocket après le chargement", async () => {
    const { realtime } = dashboardApi();
    renderApp("/spaces");
    await screen.findByRole("heading", { name: "Salle de réunion" });
    const weather = screen.getByRole("region", { name: "Météo extérieure" });
    expect(await within(weather).findByText("Indisponible")).toBeInTheDocument();
    realtime.push({ event: "weather_snapshot.created", data: weatherSnapshot() });
    expect(await within(weather).findByText("19,2 °C")).toBeInTheDocument();
    expect(within(weather).getByText("55,4 %")).toBeInTheDocument();
    expect(within(weather).queryByText("20,1 °C")).not.toBeInTheDocument();
  });

  it("le bouton Rafraîchir redemande l'instantané par le WebSocket", async () => {
    const { realtime, requests } = dashboardApi();
    const user = userEvent.setup();
    renderApp("/");
    await screen.findAllByText("22,4 °C");
    await user.click(screen.getByRole("button", { name: "Rafraîchir" }));
    expect(realtime.received).toContainEqual({ action: "snapshot" });
    await waitFor(() =>
      expect(requests.filter((request) => request.path === "/api/climate-predictions/latest/")).toHaveLength(2),
    );
  });

  it("affiche mesures réelles et prédictions séparément, puis applique la mise à jour de la zone", async () => {
    const prediction = climatePrediction();
    const humidity = {
      ...observations[0],
      id: 12,
      type: "humidity" as const,
      value: 45.2,
      unit: "%",
    };
    const otherZone = { ...zones[0], id: 3, name: "Bureau des professeurs", code: "professors-office" };
    let response = [prediction];
    const { realtime } = dashboardApi(
      (request) =>
        request.path === "/api/climate-predictions/latest/"
          ? { body: response }
          : request.path === "/api/weather/latest/"
            ? { body: weatherSnapshot() }
            : undefined,
      { zones: [...zones, otherZone], latest: [...observations, humidity] },
    );
    renderApp("/");
    const section = screen.getByRole("region", { name: "Mesures et prévisions" });
    expect(await within(section).findByText("23,8 °C")).toBeInTheDocument();
    expect(within(section).getByText("22,4 °C")).toBeInTheDocument();
    expect(within(section).getByText("45,2 %")).toBeInTheDocument();
    expect(within(section).getByText("48,2 %")).toBeInTheDocument();
    expect(within(section).getByText("Météo extérieure")).toBeInTheDocument();
    expect(within(section).getByText("19,2 °C")).toBeInTheDocument();
    expect(within(section).getByText("55,4 %")).toBeInTheDocument();
    expect(within(section).getByText(/Prévue pour/)).toBeInTheDocument();

    await userEvent.setup().selectOptions(
      within(section).getByLabelText("Espace pour les prévisions"),
      "professors-office",
    );
    response = [
      climatePrediction({
        prediction_id: 18,
        prediction_event_id: "664c8b13-c0f1-4ca0-9e83-0b427d4e5cf7",
        zone_code: "professors-office",
        predicted_temperature_c: 24.1,
        prediction_mode: "operational",
        model_version: "office-model-v2",
      }),
    ];
    realtime.push({
      event: "climate_prediction.created",
      data: response[0],
    });
    expect(await within(section).findByText("24,1 °C")).toBeInTheDocument();
    expect(within(section).getByRole("heading", { name: "Bureau des professeurs" })).toBeInTheDocument();
  });

  it("signale l'absence et l'expiration sans inventer de valeurs", async () => {
    const { realtime } = dashboardApi((request) =>
      request.path === "/api/climate-predictions/latest/"
        ? {
            body: [
              climatePrediction({
                generated_at: new Date(Date.now() - 120_000).toISOString(),
                target_at: new Date(Date.now() - 60_000).toISOString(),
              }),
            ],
          }
        : undefined,
    );
    renderApp("/");
    const section = screen.getByRole("region", { name: "Mesures et prévisions" });
    expect(await within(section).findByText("Indisponible")).toBeInTheDocument();
    expect(within(section).queryByText("23,8 °C")).not.toBeInTheDocument();
    realtime.push({ event: "climate_prediction.created", data: { zone_code: "meeting-room" } });
    expect(await within(section).findByText("Prévision indisponible.")).toBeInTheDocument();
  });

  it("affiche l'absence de prédictions disponibles", async () => {
    dashboardApi();
    renderApp("/");
    const section = screen.getByRole("region", { name: "Mesures et prévisions" });
    expect(await within(section).findByText("Température prévue")).toBeInTheDocument();
    const predictedTemperature = within(section).getByText("Température prévue").closest("article")!;
    const predictedHumidity = within(section).getByText("Humidité prévue").closest("article")!;
    expect(within(predictedTemperature).getByText("—")).toBeInTheDocument();
    expect(within(predictedHumidity).getByText("—")).toBeInTheDocument();
    expect(within(predictedTemperature).getByText("Indisponible")).toBeInTheDocument();
    expect(within(predictedHumidity).getByText("Indisponible")).toBeInTheDocument();
  });

  it("recharge les prédictions et signale la coupure lors d'une reconnexion WebSocket", async () => {
    let predictions = [climatePrediction()];
    const { requests, realtime } = dashboardApi((request) =>
      request.path === "/api/climate-predictions/latest/" ? { body: predictions } : undefined,
    );
    renderApp("/");
    const section = screen.getByRole("region", { name: "Mesures et prévisions" });
    expect(await within(section).findByText("23,8 °C")).toBeInTheDocument();
    expect(requests.filter((request) => request.path === "/api/climate-predictions/latest/")).toHaveLength(1);

    predictions = [
      climatePrediction({
        prediction_id: 18,
        prediction_event_id: "664c8b13-c0f1-4ca0-9e83-0b427d4e5cf7",
        generated_at: new Date(Date.now() + 60_000).toISOString(),
        predicted_temperature_c: 24.2,
      }),
    ];
    vi.useFakeTimers();
    try {
      await act(async () => {
        realtime.disconnect();
        await Promise.resolve();
      });
      expect(
        within(section).getByText(
          "Connexion interrompue.",
        ),
      ).toBeInTheDocument();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(REALTIME_RECONNECT_MS);
        realtime.openLatest();
      });
    } finally {
      vi.useRealTimers();
    }

    await waitFor(() =>
      expect(requests.filter((request) => request.path === "/api/climate-predictions/latest/")).toHaveLength(2),
    );
    expect(await within(section).findByText("24,2 °C")).toBeInTheDocument();
  });
});

describe("espaces sans données récentes", () => {
  // Capteurs de la salle de réunion muets depuis 5 jours.
  const old = new Date(Date.now() - 5 * 86_400_000).toISOString();
  const silentLatest = observations.map((item) =>
    item.zone_code === "meeting-room" ? { ...item, observed_at: old, received_at: old } : item,
  );

  it("signale l'espace muet au lieu de présenter ses anciennes valeurs comme actuelles", async () => {
    dashboardApi(undefined, { latest: silentLatest });
    renderApp("/spaces");
    expect(await screen.findByText("Pas de données récentes")).toBeInTheDocument();
    expect(screen.getByText(/^Aucune mesure depuis/)).toBeInTheDocument();
  });

  it("exclut les mesures anciennes des moyennes du laboratoire", async () => {
    dashboardApi(undefined, { latest: silentLatest });
    renderApp("/");
    expect(await screen.findAllByText("0/1 espaces à jour")).not.toHaveLength(0);
    expect(screen.queryByText("22,4 °C")).not.toBeInTheDocument();
  });

  it("explique un historique vide par l'arrêt des données", async () => {
    dashboardApi((request) => (request.path.endsWith("/history/") ? { body: history(0) } : undefined), {
      latest: silentLatest,
    });
    renderApp("/history?zone=meeting-room&metric=temperature&period=6h");
    expect(await screen.findByText(/Dernière mesure reçue le .*n’envoie plus de données/)).toBeInTheDocument();
    expect(screen.getByText(/aucune donnée depuis/)).toBeInTheDocument();
  });
});

describe("analyse historique et période d'observation", () => {
  it("propose le CO₂ et l'occupation dans les onglets lorsqu'ils existent dans la zone", async () => {
    const zone: (typeof zones)[number] = {
      ...zones[0],
      metrics: ["temperature", "humidity", "co2", "sound_level", "occupancy"],
    };
    dashboardApi(
      (request) => request.path === "/api/zones/meeting-room/history/"
        ? { body: history(3, { type: request.query.get("type") as never }) }
        : undefined,
      { zones: [zone] },
    );
    renderApp("/history?zone=meeting-room&metric=co2&period=6h");
    expect(await screen.findByRole("tab", { name: "CO₂" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Occupation" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Énergie HVAC" })).toBeInTheDocument();
  });

  it("rassemble les mesures réelles, les prévisions, la météo commune et l'historique HVAC persisté", async () => {
    const generatedAt = new Date(Date.now() - 30 * 60_000).toISOString();
    const targetAt = new Date(Date.now() + 30 * 60_000).toISOString();
    const partial = {
      basis: "hypothetical_hvac_scenario" as const,
      partial_subtotal_power_w: 1000,
      partial_subtotal_energy_wh: 1000,
      duration_hours: 1,
      components: {
        fan_power_w: 1000,
        compressor_power_w: null,
        auxiliary_power_w: null,
        condensate_pan_power_w: null,
      },
      included_components: ["fan_power_w"],
      component_unavailable: { compressor_power_w: "not_available" },
      assumptions: ["hypothetical"],
      indoor_temperature_source: "gridd_observation" as const,
      indoor_humidity_source: "gridd_observation" as const,
      outdoor_temperature_source: "open_meteo_current" as const,
      indoor_wet_bulb_temperature_c: 16,
      indoor_wet_bulb_temperature_f: 60.8,
      outdoor_dry_bulb_temperature_f: 50,
      occupancy: null,
      weather_at: generatedAt,
      target_at: null,
    };
    const estimate: HVACEnergyEstimate = {
      hvac_energy_estimate_id: 45,
      hvac_energy_estimate_event_id: "9e94d913-9560-4b10-8f37-74675555bb45",
      zone_code: "meeting-room",
      generated_at: generatedAt,
      calculation_mode: "experimental",
      current_status: "partial",
      current_missing_inputs: ["compressor_power_w"],
      current: partial,
      future_h1_status: "partial",
      future_h1_missing_inputs: ["compressor_power_w"],
      future_h1: {
        ...partial,
        indoor_temperature_source: "ai_prediction",
        indoor_humidity_source: "ai_prediction",
        outdoor_temperature_source: "open_meteo_h1_forecast",
        target_at: targetAt,
      },
      validation_warnings: [],
    };
    const { requests } = dashboardApi((request) => {
      if (request.path === "/api/weather/latest/") return { body: weatherSnapshot() };
      if (request.path === "/api/climate-predictions/latest/") return { body: [climatePrediction()] };
      if (request.path === "/api/zones/meeting-room/history/") {
        return { body: history(3, { type: request.query.get("type") as never }) };
      }
      if (request.path === "/api/zones/meeting-room/hvac-energy-history/") {
        return { body: { zone_code: "meeting-room", estimates: [estimate] } };
      }
      return undefined;
    }, { hvac_energy_estimates: [estimate] });

    renderApp("/history?zone=meeting-room&metric=temperature&period=6h");

    const details = await screen.findByRole("region", { name: "Dernières données de l’espace" });
    expect(details).toHaveTextContent("Mesure réelle");
    expect(details).not.toHaveTextContent(/partielle|partial/i);
    expect(details).toHaveTextContent("Prévision IA intérieure H+1");
    expect(details).toHaveTextContent("23,8 °C");
    expect(details).toHaveTextContent("1,00 Wh");
    expect(screen.getByRole("region", { name: "Conditions extérieures communes" }))
      .toHaveTextContent("Météo Open-Meteo commune");
    expect(screen.getByRole("region", { name: "Météo extérieure" })).toHaveTextContent("19,2 °C");
    const user = userEvent.setup();
    await user.click(screen.getByRole("tab", { name: "Énergie HVAC" }));
    const energyChart = await screen.findByRole("region", { name: "Graphique historique énergétique HVAC" });
    expect(energyChart).not.toHaveTextContent("Échelle : milliers de Wh");
    expect(energyChart).toHaveTextContent("Estimation énergétique actuelle");
    expect(energyChart).toHaveTextContent("Prévision énergétique H+1");
    const energyRequest = requests.find((request) => request.path === "/api/zones/meeting-room/hvac-energy-history/");
    expect(energyRequest?.query.get("start")).toBeTruthy();
    expect(energyRequest?.query.get("end")).toBeTruthy();
  });

  it("signale l’absence d’un historique HVAC persisté sans créer de série", async () => {
    dashboardApi((request) => {
      if (request.path === "/api/zones/meeting-room/history/") return { body: history(0) };
      return undefined;
    });
    const user = userEvent.setup();
    renderApp("/history?zone=meeting-room&metric=temperature&period=6h");
    await user.click(await screen.findByRole("tab", { name: "Énergie HVAC" }));
    expect(await screen.findByText("Aucune estimation HVAC persistée pour cette période.")).toBeInTheDocument();
  });

  it("met à jour la courbe et les statistiques avec les mesures reçues en direct", async () => {
    const { realtime, requests } = dashboardApi((request) =>
      request.path.endsWith("/history/")
        ? { body: history(24, { type: request.query.get("type") as never }) }
        : undefined,
    );
    renderApp("/history?zone=meeting-room&metric=temperature&period=6h");
    await screen.findByText("Moyennes par créneau de 5 min");
    const stat = () => screen.getByText("Mesures").nextSibling;
    expect(stat()).toHaveTextContent("72");
    const before = requests.length;

    const now = new Date().toISOString();
    realtime.push({
      event: "observation.created",
      data: { ...realtime.state.latest[0], id: 100, value: 30, observed_at: now, received_at: now },
    });
    await waitFor(() => expect(stat()).toHaveTextContent("73"));
    // Lot de mesures (message groupé du serveur).
    const later = new Date(Date.now() + 1000).toISOString();
    realtime.push({
      event: "observations.created",
      data: [101, 102].map((id) => ({
        ...realtime.state.latest[0],
        id,
        value: 31,
        observed_at: later,
        received_at: later,
      })),
    });
    await waitFor(() => expect(stat()).toHaveTextContent("75"));
    // Aucune nouvelle requête : la mesure vient du WebSocket.
    expect(requests.length).toBe(before);
  });

  it("charge la période depuis l'URL et la transmet à l'API", async () => {
    const { requests } = dashboardApi((request) =>
      request.path.endsWith("/history/") ? { body: history(24) } : undefined,
    );
    renderApp("/history?zone=meeting-room&metric=temperature&period=6h");
    expect(await screen.findByText("Moyennes par créneau de 5 min")).toBeInTheDocument();
    const call = requests.find(
      (item) => item.path === "/api/zones/meeting-room/history/" && item.query.get("type") === "temperature",
    )!;
    const span = Date.parse(call.query.get("end")!) - Date.parse(call.query.get("start")!);
    expect(span).toBe(6 * 3_600_000);
    expect(screen.getByText("En hausse")).toBeInTheDocument();
    expect(screen.queryByText("Prochaine valeur (indicative)")).not.toBeInTheDocument();
  });

  it("affiche les corrélations sans conclusions génériques", async () => {
    dashboardApi((request) =>
      request.path.endsWith("/history/")
        ? { body: history(24, { type: request.query.get("type") as never }) }
        : undefined,
    );
    renderApp("/history?zone=meeting-room&metric=temperature&period=6h");
    expect(await screen.findByText("Matrice de corrélation")).toBeInTheDocument();
    expect(screen.queryByText("Conclusions")).not.toBeInTheDocument();
    expect(screen.queryByText(/Synthèse pour/)).not.toBeInTheDocument();
    expect(screen.getByText(/corrélation indique que deux mesures varient ensemble/)).toBeInTheDocument();
  });

  it("recharge le graphique sans recharger la page quand la période change", async () => {
    const { requests } = dashboardApi((request) =>
      request.path.endsWith("/history/") ? { body: history(24) } : undefined,
    );
    const user = userEvent.setup();
    const { router } = renderApp("/history?zone=meeting-room&metric=temperature&period=6h");
    await screen.findByText("Moyennes par créneau de 5 min");
    const before = requests.length;

    await user.selectOptions(screen.getByLabelText("Période"), "7d");

    await waitFor(() => expect(router.state.location.search).toContain("period=7d"));
    await waitFor(() => {
      const spans = requests
        .slice(before)
        .filter((item) => item.query.get("type") === "temperature")
        .map((item) => Date.parse(item.query.get("end")!) - Date.parse(item.query.get("start")!));
      expect(spans).toContain(7 * 86_400_000);
      // Aucun rechargement intermédiaire avec l'ancienne période.
      expect(spans).not.toContain(6 * 3_600_000);
    });
    expect(screen.getByText("7 derniers jours", { selector: ".chart-heading strong" })).toBeInTheDocument();
  });

  it("gère l'absence de données et les erreurs", async () => {
    let fail = true;
    dashboardApi((request) => {
      if (!request.path.endsWith("/history/")) return undefined;
      if (request.query.get("type") !== "temperature") return { body: history(0) };
      return fail
        ? { status: 400, body: { detail: "La période demandée dépasse la limite de 31 jours." } }
        : { body: history(0) };
    });
    const user = userEvent.setup();
    renderApp("/history?zone=meeting-room&metric=temperature&period=24h");
    // L'erreur s'affiche dans le graphique et dans le panneau de corrélations.
    expect((await screen.findAllByText("La période demandée dépasse la limite de 31 jours.")).length).toBeGreaterThan(
      0,
    );
    fail = false;
    await user.click(screen.getAllByRole("button", { name: "Réessayer" })[0]);
    expect(await screen.findByText("Aucune mesure enregistrée pour cette période.")).toBeInTheDocument();
  });
});

describe("gestion des règles d'alarme", () => {
  it("affiche les paramètres d'alarme aux administrateurs", async () => {
    dashboardApi((request) => (request.path === "/api/alarm-rules/" ? { body: [rule()] } : undefined));
    renderApp("/alarms/rules");
    expect(await screen.findByText("Trop chaud")).toBeInTheDocument();
    expect(screen.getByText("hors de [28 ; 29] °C")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Désactiver/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Nouvelle règle/ })).toBeInTheDocument();
  });

  it("demande une session administrateur avant de montrer les fonctions de modification", async () => {
    let loggedIn = false;
    const { requests } = dashboardApi((request) => {
      if (request.path === "/api/alarm-admin/session/" && request.method === "GET") {
        return { body: { authenticated: loggedIn, is_admin: loggedIn, username: loggedIn ? "admin" : null } };
      }
      if (request.path === "/api/alarm-admin/session/" && request.method === "POST") {
        loggedIn = request.body != null && (request.body as { username?: string }).username === "admin";
        return loggedIn
          ? { body: { authenticated: true, is_admin: true, username: "admin" } }
          : { status: 403, body: { detail: "Accès administrateur refusé." } };
      }
      if (request.path === "/api/alarm-rules/") return { body: [rule()] };
      return undefined;
    });
    const user = userEvent.setup();
    renderApp("/alarms/rules");

    expect(await screen.findByRole("heading", { name: "Connexion administrateur" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Nouvelle règle/ })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Identifiant"), "admin");
    await user.type(screen.getByLabelText("Mot de passe"), "secret");
    await user.click(screen.getByRole("button", { name: "Se connecter" }));

    expect(await screen.findByText("Trop chaud")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Nouvelle règle/ })).toBeInTheDocument();
    expect(requests.find((request) => request.method === "POST")?.path).toBe("/api/alarm-admin/session/");
  });

  it("crée une règle puis revient à la liste", async () => {
    const created = rule({
      id: 9,
      name: "Capacité",
      metric: "occupancy",
      threshold: 30,
      threshold_high: 31,
      zone: "gridd",
      zone_name: "Laboratoire GRIDD",
      condition_label: "hors de [30 ; 31] personnes",
    });
    let rules = [rule()];
    const { requests } = dashboardApi((request) => {
      if (request.path === "/api/alarm-rules/" && request.method === "POST") {
        rules = [...rules, created];
        return { status: 201, body: created };
      }
      if (request.path === "/api/alarm-rules/") return { body: rules };
      return undefined;
    });
    const user = userEvent.setup();
    const { router } = renderApp("/alarms/rules/new");

    await user.type(await screen.findByLabelText(/Nom de la règle/), "Capacité");
    await user.selectOptions(screen.getByLabelText(/Paramètre surveillé/), "occupancy");
    await user.selectOptions(screen.getByLabelText(/^Espace/), "gridd");
    await user.type(screen.getByLabelText("Minimum"), "30");
    await user.type(screen.getByLabelText("Maximum"), "31");
    await user.click(screen.getByRole("button", { name: /Créer la règle/ }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/alarms/rules"));
    const post = requests.find((item) => item.method === "POST")!;
    expect(post.headers.Authorization).toBeUndefined();
    expect(post.body).toMatchObject({
      name: "Capacité",
      metric: "occupancy",
      operator: "outside_range",
      threshold: 30,
      threshold_high: 31,
      zone: "gridd",
    });
    expect(await screen.findByText("Capacité")).toBeInTheDocument();
  });

  it("modifie, désactive et supprime une règle", async () => {
    let current = rule();
    const { requests } = dashboardApi((request) => {
      if (request.path === "/api/alarm-rules/7/" && request.method === "PATCH") {
        current = { ...current, ...(request.body as object) };
        return { body: current };
      }
      if (request.path === "/api/alarm-rules/7/" && request.method === "DELETE") return { status: 204 };
      if (request.path === "/api/alarm-rules/7/") return { body: current };
      if (request.path === "/api/alarm-rules/") return { body: [current] };
      return undefined;
    });
    const user = userEvent.setup();
    const { router } = renderApp("/alarms/rules/7/edit");

    const minimum = await screen.findByLabelText("Minimum");
    const maximum = screen.getByLabelText("Maximum");
    expect(minimum).toHaveValue("28");
    await user.clear(minimum);
    await user.type(minimum, "29");
    await user.clear(maximum);
    await user.type(maximum, "30");
    await user.click(screen.getByRole("button", { name: /Enregistrer les modifications/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/alarms/rules"));
    expect(requests.find((item) => item.method === "PATCH")!.body).toMatchObject({ threshold: 29, threshold_high: 30 });

    await user.click(await screen.findByRole("button", { name: /Désactiver/ }));
    await waitFor(() =>
      expect(
        requests.some((item) => item.method === "PATCH" && (item.body as { enabled?: boolean }).enabled === false),
      ).toBe(true),
    );

    await user.click(await screen.findByRole("button", { name: /Supprimer/ }));
    await user.click(screen.getByRole("button", { name: "Oui" }));
    await waitFor(() => expect(requests.some((item) => item.method === "DELETE")).toBe(true));
  });

  it("affiche les erreurs de validation renvoyées par l'API", async () => {
    dashboardApi((request) =>
      request.path === "/api/alarm-rules/" && request.method === "POST"
        ? {
            status: 400,
            body: { detail: "Certaines données sont invalides.", errors: { name: ["Nom déjà utilisé."] } },
          }
        : undefined,
    );
    const user = userEvent.setup();
    renderApp("/alarms/rules/new");
    await user.type(await screen.findByLabelText(/Nom de la règle/), "Doublon");
    await user.selectOptions(screen.getByLabelText(/Paramètre surveillé/), "temperature");
    await user.selectOptions(screen.getByLabelText(/^Espace/), "meeting-room");
    await user.type(screen.getByLabelText("Minimum"), "20");
    await user.type(screen.getByLabelText("Maximum"), "25");
    await user.click(screen.getByRole("button", { name: /Créer la règle/ }));
    expect(await screen.findByText("Nom déjà utilisé.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Certaines données sont invalides.");
  });
});
