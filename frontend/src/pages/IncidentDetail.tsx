import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  analyzeIncident,
  getEvents,
  getIncident,
  getRelationships,
  getSimilarIncidents,
  getTriage,
  updateIncident,
  updateRelationship,
} from "../api/client";
import {
  STATUSES,
  type IncidentEventRead,
  type IncidentRead,
  type IncidentStatus,
  type RelationshipRead,
  type RelationshipUpdateType,
  type SimilarIncidentRead,
  type TriageResultRead,
} from "../api/types";
import {
  ClassificationBadge,
  RelationshipBadge,
  SeverityBadge,
  StatusBadge,
} from "../components/Badge";

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

function labelize(value: string): string {
  return value.replace(/_/g, " ");
}

// User-facing event copy. The stored triage message embeds the model name
// (e.g. "Triage generated (…)"); show a clean, model-agnostic label instead.
function displayEventMessage(event: IncidentEventRead): string {
  if (event.event_type === "triage_generated") {
    return "AI triage generated";
  }
  return event.event_message;
}

export default function IncidentDetail() {
  const { id } = useParams<{ id: string }>();
  const incidentId = Number(id);
  const validId = Number.isInteger(incidentId);

  const [incident, setIncident] = useState<IncidentRead | null>(null);
  const [incidentError, setIncidentError] = useState<string | null>(null);
  const [statusSaving, setStatusSaving] = useState(false);

  const [similar, setSimilar] = useState<SimilarIncidentRead[] | null>(null);
  const [similarError, setSimilarError] = useState<string | null>(null);

  const [relationships, setRelationships] = useState<RelationshipRead[] | null>(
    null
  );
  const [relationshipsError, setRelationshipsError] = useState<string | null>(
    null
  );
  const [relSavingId, setRelSavingId] = useState<number | null>(null);

  const [triage, setTriage] = useState<TriageResultRead | null>(null);
  const [triageLoading, setTriageLoading] = useState(true);
  const [triageError, setTriageError] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const [events, setEvents] = useState<IncidentEventRead[] | null>(null);
  const [eventsError, setEventsError] = useState<string | null>(null);

  const loadIncident = useCallback(() => {
    setIncidentError(null);
    getIncident(incidentId)
      .then(setIncident)
      .catch((err: Error) => setIncidentError(err.message));
  }, [incidentId]);

  const loadSimilar = useCallback(() => {
    setSimilarError(null);
    getSimilarIncidents(incidentId)
      .then(setSimilar)
      .catch((err: Error) => setSimilarError(err.message));
  }, [incidentId]);

  const loadRelationships = useCallback(() => {
    setRelationshipsError(null);
    getRelationships(incidentId)
      .then(setRelationships)
      .catch((err: Error) => setRelationshipsError(err.message));
  }, [incidentId]);

  const loadTriage = useCallback(() => {
    setTriageLoading(true);
    setTriageError(null);
    getTriage(incidentId)
      .then((result) => setTriage(result))
      .catch((err: Error) => setTriageError(err.message))
      .finally(() => setTriageLoading(false));
  }, [incidentId]);

  const loadEvents = useCallback(() => {
    setEventsError(null);
    getEvents(incidentId)
      .then(setEvents)
      .catch((err: Error) => setEventsError(err.message));
  }, [incidentId]);

  useEffect(() => {
    if (!validId) {
      setIncidentError("Invalid incident id.");
      return;
    }
    loadIncident();
    loadSimilar();
    loadRelationships();
    loadTriage();
    loadEvents();
  }, [validId, loadIncident, loadSimilar, loadRelationships, loadTriage, loadEvents]);

  async function handleStatusChange(status: IncidentStatus) {
    if (!incident || status === incident.status) return;
    setStatusSaving(true);
    try {
      const updated = await updateIncident(incidentId, { status });
      setIncident(updated);
      loadEvents();
    } catch (err) {
      setIncidentError((err as Error).message);
    } finally {
      setStatusSaving(false);
    }
  }

  async function handleRelationshipAction(
    relationshipId: number,
    relationship_type: RelationshipUpdateType
  ) {
    setRelSavingId(relationshipId);
    try {
      await updateRelationship(relationshipId, { relationship_type });
      loadRelationships();
      loadEvents();
    } catch (err) {
      setRelationshipsError((err as Error).message);
    } finally {
      setRelSavingId(null);
    }
  }

  async function handleAnalyze() {
    setAnalyzing(true);
    setTriageError(null);
    try {
      const result = await analyzeIncident(incidentId);
      setTriage(result);
      loadEvents();
    } catch (err) {
      setTriageError((err as Error).message);
    } finally {
      setAnalyzing(false);
    }
  }

  if (incidentError && !incident) {
    return (
      <section>
        <div className="page-header">
          <h1>Incident</h1>
          <Link to="/incidents">← Back to incidents</Link>
        </div>
        <div className="error">Failed to load incident: {incidentError}</div>
      </section>
    );
  }

  if (!incident) {
    return (
      <section>
        <div className="page-header">
          <h1>Incident</h1>
          <Link to="/incidents">← Back to incidents</Link>
        </div>
        <div className="state">Loading incident…</div>
      </section>
    );
  }

  return (
    <section className="detail">
      <div className="page-header">
        <Link to="/incidents" className="muted-text">
          ← Back to incident queue
        </Link>
      </div>

      {incidentError && <div className="error">{incidentError}</div>}

      {/* A. Header / metadata + B. Status */}
      <div className="detail-hero">
        <div className="hero-top">
          <h1>{incident.title}</h1>
          <SeverityBadge value={incident.severity} />
          <StatusBadge value={incident.status} />
        </div>
        <dl className="meta-grid inline">
          <dt>Incident</dt>
          <dd className="mono">#{incident.id}</dd>
          <dt>Service</dt>
          <dd className="mono">{incident.service_name}</dd>
          <dt>Environment</dt>
          <dd>{incident.environment}</dd>
          <dt>Reporter</dt>
          <dd>{incident.reporter ?? "—"}</dd>
          <dt>Created</dt>
          <dd className="mono">{formatDate(incident.created_at)}</dd>
          <dt>Updated</dt>
          <dd className="mono">{formatDate(incident.updated_at)}</dd>
          <dt>Status</dt>
          <dd>
            <span className="status-control">
              <select
                aria-label="Update status"
                value={incident.status}
                disabled={statusSaving}
                onChange={(e) =>
                  handleStatusChange(e.target.value as IncidentStatus)
                }
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              {statusSaving && <span className="muted-text">saving…</span>}
            </span>
          </dd>
        </dl>
      </div>

      <div className="detail-grid">
        <div className="detail-col">
      {/* C. Raw input */}
      <div className="card">
        <h2>Raw input</h2>
        <h3>Description</h3>
        <p className="raw-text">{incident.description || "—"}</p>
        <h3>Logs</h3>
        {incident.logs ? <pre className="code">{incident.logs}</pre> : <p>—</p>}
        <h3>Stack trace</h3>
        {incident.stack_trace ? (
          <pre className="code">{incident.stack_trace}</pre>
        ) : (
          <p>—</p>
        )}
      </div>

      {/* F. AI triage */}
      <div className="card">
        <div className="card-head">
          <h2>AI triage</h2>
          {triage && (
            <button
              className="button"
              onClick={handleAnalyze}
              disabled={analyzing}
            >
              {analyzing ? "Analyzing…" : "Re-analyze"}
            </button>
          )}
        </div>

        {triageError && <div className="error">{triageError}</div>}

        {triageLoading && <div className="state">Loading triage…</div>}

        {!triageLoading && !triage && !triageError && (
          <div className="empty-block">
            <p>No triage generated yet.</p>
            <button
              className="button"
              onClick={handleAnalyze}
              disabled={analyzing}
            >
              {analyzing ? "Analyzing…" : "Analyze incident"}
            </button>
          </div>
        )}

        {triage && (
          <div className="triage">
            <h3>Summary</h3>
            <p className="triage-summary">{triage.summary}</p>
            <h3>Likely root cause</h3>
            <p>{triage.likely_root_cause}</p>
            <div className="triage-tags">
              <div className="triage-tag">
                Suggested severity
                <strong>{triage.suggested_severity}</strong>
              </div>
              <div className="triage-tag">
                Suggested owner
                <strong>{triage.suggested_owner}</strong>
              </div>
            </div>
            <h3>Debugging checklist</h3>
            <ol className="checklist">
              {triage.debugging_checklist.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
            <p className="triage-foot">
              Generated {formatDate(triage.created_at)} · AI-assisted
            </p>
          </div>
        )}
      </div>

      {/* D. Similar incidents */}
      <div className="card">
        <h2>Similar incidents</h2>
        {similarError && <div className="error">{similarError}</div>}
        {!similarError && similar === null && (
          <div className="state">Loading…</div>
        )}
        {!similarError && similar !== null && similar.length === 0 && (
          <p className="muted-text">No similar incidents found.</p>
        )}
        {!similarError && similar !== null && similar.length > 0 && (
          <table className="table">
            <thead>
              <tr>
                <th>Title</th>
                <th>Service</th>
                <th>Severity</th>
                <th>Status</th>
                <th>Similarity</th>
                <th>Classification</th>
              </tr>
            </thead>
            <tbody>
              {similar.map((s) => {
                const pct = Math.round(s.similarity_score * 100);
                return (
                  <tr key={s.id}>
                    <td>
                      <Link to={`/incidents/${s.id}`} className="link-strong">
                        {s.title}
                      </Link>
                    </td>
                    <td className="svc">{s.service_name}</td>
                    <td>
                      <SeverityBadge value={s.severity} />
                    </td>
                    <td>
                      <StatusBadge value={s.status} />
                    </td>
                    <td>
                      <span className="sim-pct">{pct}%</span>
                      <span className="sim-bar">
                        <span style={{ width: `${pct}%` }} />
                      </span>
                    </td>
                    <td>
                      <ClassificationBadge value={s.classification} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
        </div>

        <div className="detail-col">
      {/* E. Relationships / human confirmation */}
      <div className="card rel-card">
        <h2>Relationships · human confirmation</h2>
        {relationshipsError && (
          <div className="error">{relationshipsError}</div>
        )}
        {!relationshipsError && relationships === null && (
          <div className="state">Loading…</div>
        )}
        {!relationshipsError &&
          relationships !== null &&
          relationships.length === 0 && (
            <p className="muted-text">No suggested relationships.</p>
          )}
        {!relationshipsError &&
          relationships !== null &&
          relationships.length > 0 && (
            <table className="table table-compact rel-table">
              <thead>
                <tr>
                  <th>Matched</th>
                  <th>Type</th>
                  <th>Similarity</th>
                  <th>Confirmed</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {relationships.map((rel) => (
                  <tr key={rel.id}>
                    <td className="mono">
                      <Link to={`/incidents/${rel.matched_incident_id}`}>
                        #{rel.matched_incident_id}
                      </Link>
                    </td>
                    <td className="rel-type">
                      <RelationshipBadge value={rel.relationship_type} />
                      <div className="rel-reason">
                        {rel.ai_reason ? (
                          <>
                            {rel.ai_reason}
                            <span className="rel-source" title={rel.ai_model ?? ""}>
                              Model check
                            </span>
                          </>
                        ) : (
                          <span className="rel-source">Similarity score only</span>
                        )}
                      </div>
                    </td>
                    <td className="rel-score">
                      <span className="sim-pct">
                        {Math.round(rel.similarity_score * 100)}%
                      </span>
                    </td>
                    <td className="rel-confirmed">
                      {rel.confirmed_by_user ? (
                        <span className="badge status-resolved">yes</span>
                      ) : (
                        <span className="badge">no</span>
                      )}
                    </td>
                    <td className="rel-actions">
                      <div className="row-actions">
                        <button
                          className="button-sm"
                          disabled={relSavingId === rel.id}
                          onClick={() =>
                            handleRelationshipAction(rel.id, "confirmed_duplicate")
                          }
                        >
                          Mark duplicate
                        </button>
                        <button
                          className="button-sm"
                          disabled={relSavingId === rel.id}
                          onClick={() =>
                            handleRelationshipAction(rel.id, "related")
                          }
                        >
                          Mark related
                        </button>
                        <button
                          className="button-sm button-ghost"
                          disabled={relSavingId === rel.id}
                          onClick={() =>
                            handleRelationshipAction(rel.id, "rejected")
                          }
                        >
                          Reject
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
      </div>

      {/* G. Timeline */}
      <div className="card">
        <h2>Timeline</h2>
        {eventsError && <div className="error">{eventsError}</div>}
        {!eventsError && events === null && <div className="state">Loading…</div>}
        {!eventsError && events !== null && events.length === 0 && (
          <p className="muted-text">No events yet.</p>
        )}
        {!eventsError && events !== null && events.length > 0 && (
          <ul className="timeline">
            {events.map((event) => (
              <li key={event.id} className="timeline-item">
                <span className="timeline-dot" />
                <div className="timeline-head">
                  <span className="badge">{labelize(event.event_type)}</span>
                  <span className="timeline-time">
                    {formatDate(event.created_at)}
                  </span>
                </div>
                <div className="timeline-msg">
                  {displayEventMessage(event)}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
        </div>
      </div>
    </section>
  );
}
