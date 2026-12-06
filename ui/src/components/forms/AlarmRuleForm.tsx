import { Save, X } from "lucide-react";
import { useId, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { SEVERITY_LABELS } from "../../constants/alerts";
import {
  parseDecimal,
  validateAlarmRuleDraft,
  type AlarmMetadata,
  type AlarmRuleDraft,
  type AlarmRuleField,
  type AlarmRulePayload,
} from "../../resources/alarmRule";
import type { Zone } from "../../resources/zone";
import type { FieldErrors } from "../../types/common";
import { formatDuration, zoneDisplayName } from "../../utils/format";
import { ErrorMessage } from "../common/Feedback";

/**
 * Formulaire de création / modification d'une règle d'alarme.
 *
 * Validation immédiate côté interface (resources/alarmRule.ts), puis
 * affichage des erreurs renvoyées par l'API (`serverErrors`) sur les champs.
 */
export function AlarmRuleForm({
  initial,
  metadata,
  zones,
  submitting,
  serverMessage,
  serverErrors = {},
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: AlarmRuleDraft;
  metadata: AlarmMetadata;
  zones: Zone[];
  submitting: boolean;
  serverMessage?: string | null;
  serverErrors?: Record<string, string>;
  submitLabel: string;
  onSubmit: (payload: AlarmRulePayload) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState<AlarmRuleDraft>(initial);
  const [errors, setErrors] = useState<FieldErrors<AlarmRuleField>>({});
  const [submitted, setSubmitted] = useState(false);

  const metric = metadata.metrics.find((item) => item.key === draft.metric);
  const unit = metric?.unit ?? "";

  const update = <K extends keyof AlarmRuleDraft>(field: K, value: AlarmRuleDraft[K]) => {
    const next = { ...draft, [field]: value };
    if (field === "metric") {
      // Une condition non disponible pour le nouveau paramètre est réinitialisée.
      next.threshold = "";
      next.threshold_high = "";
      next.hysteresis = "0";
      next.operator = "outside_range";
    }
    setDraft(next);
    if (submitted) setErrors(validateAlarmRuleDraft(next, metadata).errors);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    const result = validateAlarmRuleDraft(draft, metadata);
    setErrors(result.errors);
    if (result.payload) onSubmit(result.payload);
  };

  const errorFor = (field: AlarmRuleField) => errors[field] ?? serverErrors[field];
  const describedBy = (field: AlarmRuleField) => (errorFor(field) ? `${id}-${field}-error` : undefined);
  const fieldError = (field: AlarmRuleField) =>
    errorFor(field) ? (
      <em className="field-error" id={`${id}-${field}-error`}>
        {errorFor(field)}
      </em>
    ) : null;

  const updateSliderBound = (field: "threshold" | "threshold_high", rawValue: string) => {
    const value = parseDecimal(rawValue);
    if (value === null || !metric || metric.min === null || metric.max === null) return;
    const low = parseDecimal(draft.threshold);
    const high = parseDecimal(draft.threshold_high);
    const constrained = field === "threshold"
      ? Math.max(metric.min, Math.min(value, Math.min(metric.max - 1, high === null ? metric.max - 1 : high - 1)))
      : Math.min(metric.max, Math.max(value, Math.max(metric.min + 1, low === null ? metric.min + 1 : low + 1)));
    update(field, String(constrained));
  };

  const rangeBoundField = (field: "threshold" | "threshold_high", label: string) => {
    if (!metric || metric.min === null || metric.max === null) return null;
    const isLow = field === "threshold";
    const sliderMin = isLow ? metric.min : metric.min + 1;
    const sliderMax = isLow ? metric.max - 1 : metric.max;
    const value = parseDecimal(draft[field]);
    const sliderValue = Math.min(sliderMax, Math.max(sliderMin, value ?? (isLow ? metric.min : metric.max)));

    return (
      <Field
        key={field}
        controlId={`${id}-${field}`}
        label={label}
        required
        error={fieldError(field)}
        hint={`Plage autorisée : ${metric.min} à ${metric.max} ${unit}.`}
      >
        <div className="alarm-threshold-control">
          <div className="alarm-threshold-slider">
            <input
              type="range"
              id={`${id}-${field}-range`}
              min={sliderMin}
              max={sliderMax}
              step={metric.integer ? 1 : 0.1}
              value={sliderValue}
              onChange={(event) => updateSliderBound(field, event.target.value)}
              aria-label={`Curseur ${label.toLocaleLowerCase()} ${metric.label.toLocaleLowerCase()}`}
              aria-valuetext={value === null ? `${label} non défini` : `${value} ${unit}`}
            />
            <div className="alarm-threshold-scale" aria-hidden="true">
              <span>{sliderMin} {unit}</span>
              <span>{sliderMax} {unit}</span>
            </div>
          </div>
          <div className="input-suffix">
            <input
              id={`${id}-${field}`}
              inputMode="decimal"
              value={draft[field]}
              onChange={(event) => update(field, event.target.value)}
              aria-label={label}
              aria-invalid={Boolean(errorFor(field))}
              aria-describedby={describedBy(field)}
            />
            <i>{unit}</i>
          </div>
        </div>
      </Field>
    );
  };

  const summary = useMemo(() => describeDraft(draft, metadata, zones), [draft, metadata, zones]);
  const generalServerErrors = [
    serverErrors.non_field_errors,
    serverErrors.zone && !errors.zone ? serverErrors.zone : null,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <form className="rule-form" onSubmit={submit} noValidate aria-label="Règle d’alarme">
      {serverMessage && <ErrorMessage>{[serverMessage, generalServerErrors].filter(Boolean).join(" ")}</ErrorMessage>}

      <fieldset>
        <legend>Identification</legend>
        <Field controlId={`${id}-name`} label="Nom de la règle" required error={fieldError("name")}>
          <input
            id={`${id}-name`}
            value={draft.name}
            maxLength={120}
            onChange={(event) => update("name", event.target.value)}
            aria-invalid={Boolean(errorFor("name"))}
            aria-describedby={describedBy("name")}
          />
        </Field>
        <Field controlId={`${id}-description`} label="Description (facultative)">
          <textarea
            id={`${id}-description`}
            rows={2}
            value={draft.description}
            onChange={(event) => update("description", event.target.value)}
          />
        </Field>
      </fieldset>

      <fieldset>
        <legend>Condition de déclenchement</legend>
        <div className="form-grid">
          <Field controlId={`${id}-metric`} label="Paramètre surveillé" required error={fieldError("metric")}>
            <select
              id={`${id}-metric`}
              value={draft.metric}
              onChange={(event) => update("metric", event.target.value as AlarmRuleDraft["metric"])}
              aria-invalid={Boolean(errorFor("metric"))}
              aria-describedby={describedBy("metric")}
            >
              <option value="">Choisir…</option>
              {metadata.metrics.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label} ({item.unit})
                </option>
              ))}
            </select>
          </Field>
          <Field controlId={`${id}-zone`} label="Espace" required error={fieldError("zone")}>
            <select
              id={`${id}-zone`}
              value={draft.zone}
              onChange={(event) => update("zone", event.target.value)}
              aria-invalid={Boolean(errorFor("zone"))}
              aria-describedby={describedBy("zone")}
            >
              <option value="">Choisir…</option>
              {zones.map((zone) => (
                <option key={zone.code} value={zone.code}>
                  {zoneDisplayName(zone)}
                </option>
              ))}
            </select>
          </Field>
          {rangeBoundField("threshold", "Minimum")}
          {rangeBoundField("threshold_high", "Maximum")}
        </div>
        {metric && (
          <p className="form-hint">
            Une alarme sera déclenchée sous le minimum ou au-dessus du maximum. Les deux bornes doivent être séparées
            d’au moins une unité; l’occupation utilise des nombres entiers.
          </p>
        )}
      </fieldset>

      <fieldset>
        <legend>Comportement</legend>
        <div className="form-grid">
          <Field controlId={`${id}-severity`} label="Gravité" required error={fieldError("severity")}>
            <select
              id={`${id}-severity`}
              value={draft.severity}
              onChange={(event) => update("severity", event.target.value as AlarmRuleDraft["severity"])}
            >
              {metadata.severities.map((item) => (
                <option key={item.key} value={item.key}>
                  {SEVERITY_LABELS[item.key] ?? item.label}
                </option>
              ))}
            </select>
          </Field>
          <Field
            controlId={`${id}-min_duration`}
            label="Durée minimale de dépassement"
            error={fieldError("min_duration") ?? fieldError("min_duration_seconds")}
            hint="0 = déclenchement immédiat."
          >
            <div className="input-group">
              <input
                id={`${id}-min_duration`}
                inputMode="decimal"
                value={draft.min_duration}
                onChange={(event) => update("min_duration", event.target.value)}
                aria-invalid={Boolean(errorFor("min_duration"))}
              />
              <select
                value={draft.min_duration_unit}
                onChange={(event) =>
                  update("min_duration_unit", event.target.value as AlarmRuleDraft["min_duration_unit"])
                }
                aria-label="Unité de durée"
              >
                <option value="s">secondes</option>
                <option value="min">minutes</option>
              </select>
            </div>
          </Field>
          <label className="toggle-field">
            <input
              type="checkbox"
              checked={draft.enabled}
              onChange={(event) => update("enabled", event.target.checked)}
            />
            <span>Règle active</span>
          </label>
        </div>
      </fieldset>

      <div className="rule-summary" aria-live="polite">
        <strong>Comportement attendu</strong>
        <p>{summary}</p>
      </div>

      <div className="form-actions">
        <button type="button" className="secondary-button" onClick={onCancel} disabled={submitting}>
          <X size={15} aria-hidden="true" /> Annuler
        </button>
        <button type="submit" className="primary-button" disabled={submitting}>
          <Save size={15} aria-hidden="true" /> {submitting ? "Enregistrement…" : submitLabel}
        </button>
      </div>
    </form>
  );
}

function Field({
  controlId,
  label,
  required,
  error,
  hint,
  suffix,
  children,
}: {
  controlId: string;
  label: string;
  required?: boolean;
  error?: ReactNode;
  hint?: string;
  suffix?: string;
  children: ReactNode;
}) {
  return (
    <div className="field">
      <label htmlFor={controlId}>
        {label}
        {required && <b aria-hidden="true"> *</b>}
      </label>
      {suffix ? (
        <div className="input-suffix">
          {children}
          <i>{suffix}</i>
        </div>
      ) : (
        children
      )}
      {hint && !error && <small>{hint}</small>}
      {error}
    </div>
  );
}

/** Phrase récapitulant la règle en cours de saisie. */
export function describeDraft(draft: AlarmRuleDraft, metadata: AlarmMetadata, zones: Zone[]): string {
  const metric = metadata.metrics.find((item) => item.key === draft.metric);
  if (!metric) return "Choisissez un paramètre pour voir le comportement de la règle.";
  const low = draft.threshold || "…";
  const high = draft.threshold_high || "…";
  const condition = `sera inférieure à ${low} ${metric.unit} ou supérieure à ${high} ${metric.unit}`;
  const zone = zones.find((item) => item.code === draft.zone);
  const where = zone ? `dans « ${zoneDisplayName(zone)} »` : "dans l’espace choisi";
  const durationValue = parseDecimal(draft.min_duration || "0") ?? 0;
  const seconds = Math.round(durationValue * (draft.min_duration_unit === "min" ? 60 : 1));
  const duration = seconds > 0 ? ` pendant au moins ${formatDuration(seconds)}` : "";
  const recovery = ` Elle sera résolue dès que la valeur reviendra dans [${low} ; ${high}] ${metric.unit}.`;
  const state = draft.enabled ? "" : " (règle inactive : aucune alarme ne sera déclenchée)";
  return `Une alarme « ${SEVERITY_LABELS[draft.severity].toLowerCase()} » sera déclenchée lorsque la mesure « ${metric.label} » ${condition} ${where}${duration}.${recovery}${state}`;
}
