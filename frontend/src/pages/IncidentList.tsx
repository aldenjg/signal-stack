import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getIncidents } from "../api/client";
import type { IncidentListItem, IncidentSeverity } from "../api/types";
import { SeverityBadge, StatusBadge } from "../components/Badge";

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

// Highest severity first; ties broken by most-recent created_at.
const SEVERITY_RANK: Record<IncidentSeverity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

function rowClass(incident: IncidentListItem): string {
  if (incident.status === "resolved" || incident.status === "closed") {
    return "row-muted";
  }
  if (incident.severity === "critical") return "row-critical";
  if (incident.severity === "high") return "row-high";
  return "";
}

export default function IncidentList() {
  const [incidents, setIncidents] = useState<IncidentListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    getIncidents()
      .then((data) => {
        if (active) setIncidents(data);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const visible = useMemo(() => {
    if (!incidents) return [];
    const q = query.trim().toLowerCase();
    const filtered = q
      ? incidents.filter(
          (i) =>
            i.title.toLowerCase().includes(q) ||
            i.service_name.toLowerCase().includes(q)
        )
      : incidents;
    return [...filtered].sort((a, b) => {
      const rank = SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity];
      if (rank !== 0) return rank;
      return b.created_at.localeCompare(a.created_at);
    });
  }, [incidents, query]);

  return (
    <section>
      <div className="page-header">
        <div className="page-title">
          <h1>Incident Queue</h1>
          <p className="muted-text">All incidents, highest severity first</p>
        </div>
      </div>

      {error && <div className="error">Failed to load incidents: {error}</div>}

      {!error && incidents === null && (
        <div className="state">Loading incidents…</div>
      )}

      {!error && incidents !== null && incidents.length === 0 && (
        <div className="state">
          No incidents yet. <Link to="/incidents/new">Create the first one.</Link>
        </div>
      )}

      {!error && incidents !== null && incidents.length > 0 && (
        <>
          <div className="queue-tools">
            <input
              className="search-input"
              type="search"
              placeholder="Filter by title or service…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          {visible.length === 0 ? (
            <div className="state">No incidents match “{query}”.</div>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Service</th>
                  <th>Environment</th>
                  <th>Severity</th>
                  <th>Status</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((incident) => (
                  <tr key={incident.id} className={rowClass(incident)}>
                    <td>
                      <Link
                        to={`/incidents/${incident.id}`}
                        className="link-strong"
                      >
                        {incident.title}
                      </Link>
                    </td>
                    <td className="svc">{incident.service_name}</td>
                    <td>{incident.environment}</td>
                    <td>
                      <SeverityBadge value={incident.severity} />
                    </td>
                    <td>
                      <StatusBadge value={incident.status} />
                    </td>
                    <td className="time">{formatDate(incident.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </section>
  );
}
