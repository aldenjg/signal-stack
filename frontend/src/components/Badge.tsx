import type {
  IncidentSeverity,
  IncidentStatus,
  RelationshipType,
} from "../api/types";

export function SeverityBadge({ value }: { value: IncidentSeverity }) {
  return <span className={`badge sev-${value}`}>{value}</span>;
}

export function StatusBadge({ value }: { value: IncidentStatus }) {
  return <span className={`badge status-${value}`}>{value}</span>;
}

function labelize(value: string): string {
  return value.replace(/_/g, " ");
}

export function ClassificationBadge({ value }: { value: string }) {
  return <span className={`badge cls-${value}`}>{labelize(value)}</span>;
}

export function RelationshipBadge({ value }: { value: RelationshipType }) {
  return <span className={`badge rel-${value}`}>{labelize(value)}</span>;
}
