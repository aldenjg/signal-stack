import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  getDashboardSummary,
  getEvents,
  getIncident,
  getIncidents,
  getIncidentsByService,
  getIncidentsBySeverity,
  getRelationships,
  getTriage,
} from "../api/client";
import type {
  DashboardServiceCount,
  DashboardSeverityCount,
  DashboardSummary,
  IncidentEventRead,
  IncidentListItem,
  IncidentRead,
  IncidentSeverity,
  RelationshipRead,
  TriageResultRead,
} from "../api/types";
import { SeverityBadge, StatusBadge } from "../components/Badge";

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

const SEVERITY_RANK: Record<IncidentSeverity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

function byPriority(a: IncidentListItem, b: IncidentListItem): number {
  const rank = SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity];
  if (rank !== 0) return rank;
  return b.created_at.localeCompare(a.created_at);
}

type QuickFilter =
  | "all"
  | "open"
  | "investigating"
  | "high"
  | "resolved";

const FILTERS: { key: QuickFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "open", label: "Open" },
  { key: "investigating", label: "Investigating" },
  { key: "high", label: "High / Critical" },
  { key: "resolved", label: "Resolved / Closed" },
];

function matchesFilter(i: IncidentListItem, filter: QuickFilter): boolean {
  switch (filter) {
    case "open":
      return i.status === "open";
    case "investigating":
      return i.status === "investigating";
    case "high":
      return i.severity === "high" || i.severity === "critical";
    case "resolved":
      return i.status === "resolved" || i.status === "closed";
    default:
      return true;
  }
}

function BarList({ rows }: { rows: { label: string; count: number }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <ul className="barlist">
      {rows.map((r) => (
        <li key={r.label}>
          <span className="barlist-label">{r.label}</span>
          <span className="barlist-track">
            <span
              className="barlist-fill"
              style={{ width: `${(r.count / max) * 100}%` }}
            />
          </span>
          <span className="barlist-count">{r.count}</span>
        </li>
      ))}
    </ul>
  );
}

/* ---------- Right panel: selected incident preview ---------- */
function IncidentPreview({ incidentId }: { incidentId: number }) {
  const [incident, setIncident] = useState<IncidentRead | null>(null);
  const [incidentError, setIncidentError] = useState<string | null>(null);
  const [triage, setTriage] = useState<TriageResultRead | null>(null);
  const [relationships, setRelationships] = useState<RelationshipRead[]>([]);
  const [events, setEvents] = useState<IncidentEventRead[]>([]);

  useEffect(() => {
    let active = true;
    setIncident(null);
    setIncidentError(null);
    setTriage(null);
    setRelationships([]);
    setEvents([]);

    getIncident(incidentId)
      .then((d) => active && setIncident(d))
      .catch((e: Error) => active && setIncidentError(e.message));
    getTriage(incidentId)
      .then((d) => active && setTriage(d))
      .catch(() => active && setTriage(null));
    getRelationships(incidentId)
      .then((d) => active && setRelationships(d))
      .catch(() => active && setRelationships([]));
    getEvents(incidentId)
      .then((d) => active && setEvents(d))
      .catch(() => active && setEvents([]));

    return () => {
      active = false;
    };
  }, [incidentId]);

  if (incidentError) {
    return <div className="error">Failed to load incident: {incidentError}</div>;
  }
  if (!incident) {
    return (
      <div className="preview-skeletons">
        <div className="skeleton skeleton-line" style={{ width: "60%" }} />
        <div className="skeleton skeleton-line" style={{ width: "40%" }} />
        <div className="skeleton skeleton-block" />
      </div>
    );
  }

  const recentEvents = [...events].slice(-4).reverse();

  return (
    <div className="preview">
      <div className="preview-head">
        <div className="preview-title">
          <h2>{incident.title}</h2>
          <div className="preview-badges">
            <SeverityBadge value={incident.severity} />
            <StatusBadge value={incident.status} />
          </div>
        </div>
        <Link to={`/incidents/${incident.id}`} className="button">
          View full incident
        </Link>
      </div>

      <dl className="preview-meta">
        <div>
          <dt>Service</dt>
          <dd className="mono">{incident.service_name}</dd>
        </div>
        <div>
          <dt>Environment</dt>
          <dd>{incident.environment}</dd>
        </div>
        <div>
          <dt>Reporter</dt>
          <dd>{incident.reporter ?? "—"}</dd>
        </div>
        <div>
          <dt>Updated</dt>
          <dd className="mono">{formatDate(incident.updated_at)}</dd>
        </div>
      </dl>

      {incident.description && (
        <div className="preview-section">
          <h3>Description</h3>
          <p className="preview-desc">{incident.description}</p>
        </div>
      )}

      <div className="preview-section">
        <h3>AI triage</h3>
        {triage ? (
          <p className="preview-desc">{triage.summary}</p>
        ) : (
          <p className="muted-text">
            No triage yet —{" "}
            <Link to={`/incidents/${incident.id}`}>analyze on the detail page</Link>
            .
          </p>
        )}
      </div>

      <div className="preview-stats">
        <span>
          <strong>{relationships.length}</strong> relationship
          {relationships.length === 1 ? "" : "s"}
        </span>
        <span>
          <strong>{events.length}</strong> event
          {events.length === 1 ? "" : "s"}
        </span>
      </div>

      {recentEvents.length > 0 && (
        <div className="preview-section">
          <h3>Recent activity</h3>
          <ul className="preview-timeline">
            {recentEvents.map((e) => (
              <li key={e.id}>
                <span className="badge">{e.event_type.replace(/_/g, " ")}</span>
                <span className="preview-timeline-msg">
                  {e.event_type === "triage_generated"
                    ? "AI triage generated"
                    : e.event_message}
                </span>
                <span className="preview-timeline-time mono">
                  {formatDate(e.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function Dashboard() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const [incidents, setIncidents] = useState<IncidentListItem[] | null>(null);
  const [incidentsError, setIncidentsError] = useState<string | null>(null);

  const [byService, setByService] = useState<DashboardServiceCount[] | null>(
    null
  );
  const [bySeverity, setBySeverity] = useState<DashboardSeverityCount[] | null>(
    null
  );

  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<QuickFilter>("all");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  useEffect(() => {
    getDashboardSummary()
      .then(setSummary)
      .catch((e: Error) => setSummaryError(e.message));
    getIncidents()
      .then(setIncidents)
      .catch((e: Error) => setIncidentsError(e.message));
    getIncidentsByService()
      .then(setByService)
      .catch(() => setByService([]));
    getIncidentsBySeverity()
      .then(setBySeverity)
      .catch(() => setBySeverity([]));
  }, []);

  const visible = useMemo(() => {
    if (!incidents) return [];
    const q = query.trim().toLowerCase();
    return incidents
      .filter((i) => matchesFilter(i, filter))
      .filter(
        (i) =>
          !q ||
          i.title.toLowerCase().includes(q) ||
          i.service_name.toLowerCase().includes(q)
      )
      .sort(byPriority);
  }, [incidents, query, filter]);

  // Auto-select highest priority; re-select first visible if selection drops out.
  useEffect(() => {
    if (visible.length === 0) {
      setSelectedId(null);
      return;
    }
    setSelectedId((prev) =>
      prev !== null && visible.some((i) => i.id === prev)
        ? prev
        : visible[0].id
    );
  }, [visible]);

  const kpis = summary
    ? [
        { label: "Total", value: summary.total_incidents },
        { label: "Open", value: summary.open_incidents },
        { label: "Investigating", value: summary.investigating_incidents },
        {
          label: "High / Critical",
          value: summary.high_or_critical_incidents,
          danger: true,
        },
        { label: "Suggested links", value: summary.suggested_relationships },
        { label: "Confirmed dups", value: summary.confirmed_duplicates },
      ]
    : [];

  const noIncidents =
    incidents !== null && incidents.length === 0 && !incidentsError;

  return (
    <div className="ops">
      <div className="ops-header">
        <div className="page-title">
          <h1>Operations Dashboard</h1>
          <p className="muted-text">Triage queue and incident overview</p>
        </div>
      </div>

      {/* KPI strip */}
      {summaryError && (
        <div className="error">Failed to load summary: {summaryError}</div>
      )}
      <div className="kpi-strip">
        {summary
          ? kpis.map((k) => (
              <div
                className={`kpi${k.danger ? " kpi-danger" : ""}`}
                key={k.label}
              >
                <span className="kpi-value">{k.value}</span>
                <span className="kpi-label">{k.label}</span>
              </div>
            ))
          : Array.from({ length: 6 }).map((_, i) => (
              <div className="kpi skeleton" key={i} style={{ height: 64 }} />
            ))}
        <div className="kpi kpi-wide">
          <span className="kpi-label">Most affected service</span>
          <span className="kpi-service mono">
            {summary?.most_affected_service ?? "—"}
          </span>
        </div>
      </div>

      {/* Main workspace: queue + preview */}
      {noIncidents ? (
        <div className="ops-empty">
          <h2>No incidents yet</h2>
          <p className="muted-text">
            Create your first incident to start triaging.
          </p>
          <Link to="/incidents/new" className="button">
            New incident
          </Link>
        </div>
      ) : (
        <div className="ops-grid">
          {/* Left: incident queue */}
          <section className="ops-panel queue-panel">
            <div className="panel-head">
              <h2>Incident Queue</h2>
              {incidents && (
                <span className="panel-count">{visible.length}</span>
              )}
            </div>

            <div className="queue-controls">
              <input
                className="search-input"
                type="search"
                placeholder="Filter by title or service…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <div className="chips">
                {FILTERS.map((f) => (
                  <button
                    key={f.key}
                    className={`chip${filter === f.key ? " chip-active" : ""}`}
                    onClick={() => setFilter(f.key)}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {incidentsError && (
              <div className="error">Failed to load incidents: {incidentsError}</div>
            )}

            {!incidentsError && incidents === null && (
              <div className="queue-list">
                {Array.from({ length: 6 }).map((_, i) => (
                  <div className="skeleton queue-row-skeleton" key={i} />
                ))}
              </div>
            )}

            {!incidentsError && incidents !== null && visible.length === 0 && (
              <div className="queue-empty muted-text">
                No incidents match the current filter.
              </div>
            )}

            {!incidentsError && visible.length > 0 && (
              <ul className="queue-list">
                {visible.map((i) => {
                  const sev =
                    i.severity === "critical"
                      ? " q-critical"
                      : i.severity === "high"
                      ? " q-high"
                      : "";
                  const muted =
                    i.status === "resolved" || i.status === "closed"
                      ? " q-muted"
                      : "";
                  const active = i.id === selectedId ? " q-active" : "";
                  return (
                    <li
                      key={i.id}
                      className={`queue-row${sev}${muted}${active}`}
                      onClick={() => setSelectedId(i.id)}
                    >
                      <div className="queue-row-main">
                        <SeverityBadge value={i.severity} />
                        <span className="queue-title">{i.title}</span>
                      </div>
                      <div className="queue-row-sub">
                        <span className="mono queue-svc">{i.service_name}</span>
                        <span className="queue-env">{i.environment}</span>
                        <StatusBadge value={i.status} />
                        <span className="mono queue-time">
                          {formatDate(i.created_at)}
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {/* Right: selected incident preview */}
          <section className="ops-panel preview-panel">
            <div className="panel-head">
              <h2>Incident Preview</h2>
            </div>
            {selectedId !== null ? (
              <IncidentPreview incidentId={selectedId} />
            ) : (
              <div className="queue-empty muted-text">
                Select an incident to preview it here.
              </div>
            )}
          </section>
        </div>
      )}

      {/* Lower context row */}
      <div className="ops-context">
        <div className="ops-panel context-card">
          <div className="panel-head">
            <h2>Incidents by Service</h2>
          </div>
          {byService === null ? (
            <div className="skeleton skeleton-block" />
          ) : byService.length === 0 ? (
            <p className="muted-text">No data.</p>
          ) : (
            <BarList
              rows={byService.map((r) => ({
                label: r.service_name,
                count: r.count,
              }))}
            />
          )}
        </div>

        <div className="ops-panel context-card">
          <div className="panel-head">
            <h2>Incidents by Severity</h2>
          </div>
          {bySeverity === null ? (
            <div className="skeleton skeleton-block" />
          ) : bySeverity.length === 0 ? (
            <p className="muted-text">No data.</p>
          ) : (
            <BarList
              rows={bySeverity.map((r) => ({
                label: r.severity,
                count: r.count,
              }))}
            />
          )}
        </div>

        <div className="ops-panel context-card">
          <div className="panel-head">
            <h2>Recent Incidents</h2>
            <Link to="/incidents" className="muted-text">
              View all
            </Link>
          </div>
          {incidents === null ? (
            <div className="skeleton skeleton-block" />
          ) : incidents.length === 0 ? (
            <p className="muted-text">No incidents yet.</p>
          ) : (
            <ul className="recent-list">
              {[...incidents]
                .sort((a, b) => b.created_at.localeCompare(a.created_at))
                .slice(0, 5)
                .map((i) => (
                  <li key={i.id}>
                    <SeverityBadge value={i.severity} />
                    <Link
                      to={`/incidents/${i.id}`}
                      className="recent-title link-strong"
                    >
                      {i.title}
                    </Link>
                    <span className="mono recent-svc">{i.service_name}</span>
                  </li>
                ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
