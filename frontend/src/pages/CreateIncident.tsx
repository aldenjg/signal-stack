import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { createIncident } from "../api/client";
import {
  ENVIRONMENTS,
  SEVERITIES,
  type IncidentCreate,
  type IncidentEnvironment,
  type IncidentSeverity,
} from "../api/types";

const EMPTY_FORM = {
  title: "",
  service_name: "",
  environment: "production" as IncidentEnvironment,
  description: "",
  logs: "",
  stack_trace: "",
  reporter: "",
  severity: "medium" as IncidentSeverity,
};

export default function CreateIncident() {
  const navigate = useNavigate();
  const [form, setForm] = useState(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function update<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);

    // Only send optional fields when non-empty.
    const payload: IncidentCreate = {
      title: form.title.trim(),
      service_name: form.service_name.trim(),
      environment: form.environment,
      severity: form.severity,
      description: form.description.trim() || null,
      logs: form.logs.trim() || null,
      stack_trace: form.stack_trace.trim() || null,
      reporter: form.reporter.trim() || null,
    };

    try {
      const created = await createIncident(payload);
      navigate(`/incidents/${created.id}`);
    } catch (err) {
      setError((err as Error).message);
      setSubmitting(false);
    }
  }

  return (
    <section>
      <div className="page-header">
        <div className="page-title">
          <h1>New incident</h1>
          <p className="muted-text">
            Submit an incident to embed it and detect duplicates
          </p>
        </div>
      </div>

      <div className="form-layout">
        <div className="form-col">
          {error && (
            <div className="error">Could not create incident: {error}</div>
          )}

          <form className="form" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="title">
            Title <span className="req">*</span>
          </label>
          <input
            id="title"
            required
            value={form.title}
            onChange={(e) => update("title", e.target.value)}
            placeholder="Checkout API returning 500 errors"
          />
          <span className="field-help">
            A short, specific summary used for duplicate detection.
          </span>
        </div>

        <div className="field-row">
          <div className="field">
            <label htmlFor="service_name">
              Service <span className="req">*</span>
            </label>
            <input
              id="service_name"
              required
              value={form.service_name}
              onChange={(e) => update("service_name", e.target.value)}
              placeholder="payments-api"
            />
          </div>
          <div className="field">
            <label htmlFor="environment">Environment</label>
            <select
              id="environment"
              value={form.environment}
              onChange={(e) =>
                update("environment", e.target.value as IncidentEnvironment)
              }
            >
              {ENVIRONMENTS.map((env) => (
                <option key={env} value={env}>
                  {env}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="field-row">
          <div className="field">
            <label htmlFor="severity">Severity</label>
            <select
              id="severity"
              value={form.severity}
              onChange={(e) =>
                update("severity", e.target.value as IncidentSeverity)
              }
            >
              {SEVERITIES.map((sev) => (
                <option key={sev} value={sev}>
                  {sev}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="reporter">Reporter</label>
            <input
              id="reporter"
              value={form.reporter}
              onChange={(e) => update("reporter", e.target.value)}
              placeholder="your name"
            />
          </div>
        </div>

        <div className="field">
          <label htmlFor="description">Description</label>
          <textarea
            id="description"
            value={form.description}
            onChange={(e) => update("description", e.target.value)}
            placeholder="What is happening and who is affected?"
          />
        </div>

        <div className="field">
          <label htmlFor="logs">Logs</label>
          <textarea
            id="logs"
            value={form.logs}
            onChange={(e) => update("logs", e.target.value)}
            placeholder="TimeoutError: request to Stripe API exceeded 10s"
          />
          <span className="field-help">
            High-signal text — weighted heavily when matching similar incidents.
          </span>
        </div>

        <div className="field">
          <label htmlFor="stack_trace">Stack trace</label>
          <textarea
            id="stack_trace"
            value={form.stack_trace}
            onChange={(e) => update("stack_trace", e.target.value)}
            placeholder='File "checkout.py", line 84, in create_payment_intent'
          />
        </div>

        <div className="form-actions">
          <button className="button" type="submit" disabled={submitting}>
            {submitting ? "Analyzing…" : "Analyze incident"}
          </button>
        </div>
          </form>
        </div>

        <aside className="help-card">
          <h2>What to include</h2>
          <ul>
            <li>
              <strong>Clear title</strong>
              A short, specific summary used for duplicate detection.
            </li>
            <li>
              <strong>Affected service</strong>
              The service or component where the incident occurred.
            </li>
            <li>
              <strong>Logs / error messages</strong>
              Paste the key error output — weighted heavily when matching.
            </li>
            <li>
              <strong>Stack trace</strong>
              Include the relevant frames if you have them.
            </li>
            <li>
              <strong>Severity notes</strong>
              Your initial read; AI triage can suggest an adjustment.
            </li>
          </ul>
          <p className="help-foot">
            Submitting generates an embedding via the AI provider, so the backend
            needs a valid OPENAI_API_KEY. Any error is shown next to the form.
          </p>
        </aside>
      </div>
    </section>
  );
}
