import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AlarmRuleForm } from "../src/components/forms/AlarmRuleForm";
import { draftFromRule, emptyAlarmRuleDraft } from "../src/resources/alarmRule";
import { metadata, rule, zones } from "./helpers";

function setup(props: Partial<Parameters<typeof AlarmRuleForm>[0]> = {}) {
  const onSubmit = vi.fn();
  render(
    <AlarmRuleForm
      initial={emptyAlarmRuleDraft()}
      metadata={metadata}
      zones={zones}
      submitting={false}
      submitLabel="Créer la règle"
      onSubmit={onSubmit}
      onCancel={() => undefined}
      {...props}
    />,
  );
  return { onSubmit, user: userEvent.setup() };
}

describe("AlarmRuleForm", () => {
  it("bloque l'envoi et signale les champs invalides", async () => {
    const { onSubmit, user } = setup();
    await user.click(screen.getByRole("button", { name: /Créer la règle/ }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByText("Le nom est obligatoire.")).toBeInTheDocument();
    expect(screen.getByLabelText(/Nom de la règle/)).toHaveAttribute("aria-invalid", "true");
  });

  it("affiche les trois paramètres et deux curseurs bornés par les plages configurées", async () => {
    const { user } = setup();
    const metric = screen.getByLabelText(/Paramètre surveillé/);
    expect(Array.from((metric as HTMLSelectElement).options).map((option) => option.value)).toEqual([
      "",
      "temperature",
      "humidity",
      "occupancy",
    ]);

    await user.selectOptions(metric, "temperature");
    const minimum = screen.getByRole("slider", { name: "Curseur minimum température" });
    const maximum = screen.getByRole("slider", { name: "Curseur maximum température" });
    expect(minimum).toHaveAttribute("min", "15");
    expect(minimum).toHaveAttribute("max", "29");
    expect(minimum).toHaveAttribute("step", "0.1");
    expect(maximum).toHaveAttribute("min", "16");
    expect(maximum).toHaveAttribute("max", "30");
    fireEvent.change(minimum, {
      target: { value: "24" },
    });
    expect(screen.getByLabelText("Minimum")).toHaveValue("24");
    fireEvent.change(maximum, { target: { value: "24" } });
    expect(screen.getByLabelText("Maximum")).toHaveValue("25");

    await user.selectOptions(metric, "humidity");
    const humidityMinimum = screen.getByRole("slider", { name: "Curseur minimum humidité" });
    const humidityMaximum = screen.getByRole("slider", { name: "Curseur maximum humidité" });
    expect(humidityMinimum).toHaveAttribute("min", "30");
    expect(humidityMinimum).toHaveAttribute("max", "59");
    expect(humidityMaximum).toHaveAttribute("min", "31");
    expect(humidityMaximum).toHaveAttribute("max", "60");

    await user.selectOptions(metric, "occupancy");
    const occupancyMinimum = screen.getByRole("slider", { name: "Curseur minimum occupation" });
    const occupancyMaximum = screen.getByRole("slider", { name: "Curseur maximum occupation" });
    expect(occupancyMinimum).toHaveAttribute("min", "0");
    expect(occupancyMinimum).toHaveAttribute("max", "45");
    expect(occupancyMinimum).toHaveAttribute("step", "1");
    expect(occupancyMaximum).toHaveAttribute("min", "1");
    expect(occupancyMaximum).toHaveAttribute("max", "46");
  });

  it("crée une règle avec une plage par espace et décrit le comportement attendu", async () => {
    const { onSubmit, user } = setup();
    await user.type(screen.getByLabelText(/Nom de la règle/), "Confort thermique");
    await user.selectOptions(screen.getByLabelText(/Paramètre surveillé/), "temperature");
    await user.selectOptions(screen.getByLabelText(/^Espace/), "meeting-room");
    await user.type(screen.getByLabelText("Minimum"), "27,5");
    await user.type(screen.getByLabelText("Maximum"), "28,5");
    await user.selectOptions(screen.getByLabelText(/Gravité/), "critical");

    expect(
      screen.getByText(/sera inférieure à 27,5 °C ou supérieure à 28,5 °C dans « Salle de réunion »/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Créer la règle/ }));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        name: "Confort thermique",
        zone: "meeting-room",
        operator: "outside_range",
        threshold: 27.5,
        threshold_high: 28.5,
        severity: "critical",
        hysteresis: 0,
      }),
    );
  });

  it("affiche les erreurs renvoyées par l'API", () => {
    setup({
      initial: draftFromRule(rule()),
      serverMessage: "Certaines données sont invalides.",
      serverErrors: { threshold: "Seuil hors de la plage autorisée." },
    });
    expect(screen.getByRole("alert")).toHaveTextContent("Certaines données sont invalides.");
    expect(screen.getByText("Seuil hors de la plage autorisée.")).toBeInTheDocument();
  });

  it("conserve la condition de plage quand le paramètre surveillé change", async () => {
    const limited = {
      ...metadata,
      metrics: metadata.metrics.map((item) => ({ ...item, operators: ["outside_range" as const] })),
    };
    const { user } = setup({
      metadata: limited,
      initial: { ...emptyAlarmRuleDraft(), metric: "temperature", threshold: "20", threshold_high: "25" },
    });
    await user.selectOptions(screen.getByLabelText(/Paramètre surveillé/), "occupancy");
    expect(screen.getByLabelText("Minimum")).toHaveValue("");
    expect(screen.getByLabelText("Maximum")).toHaveValue("");
  });

  it("réinitialise les valeurs numériques quand le paramètre surveillé change", async () => {
    const { user } = setup({
      initial: {
        ...emptyAlarmRuleDraft(),
        metric: "temperature",
        threshold: "28",
        threshold_high: "29",
      },
    });
    await user.selectOptions(screen.getByLabelText(/Paramètre surveillé/), "humidity");
    expect(screen.getByLabelText("Minimum")).toHaveValue("");
    expect(screen.getByLabelText("Maximum")).toHaveValue("");
    expect(screen.getByRole("slider", { name: "Curseur minimum humidité" })).toHaveAttribute("min", "30");
  });
});
