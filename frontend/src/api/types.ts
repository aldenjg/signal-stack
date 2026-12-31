// Types mirroring the backend incident schemas.

export type IncidentStatus = "open" | "investigating" | "resolved" | "closed";

export type IncidentSeverity = "low" | "medium" | "high" | "critical";

export type IncidentEnvironment =
  | "production"
  | "staging"
  | "local"
  | "development"
  | "other";

// Backend: schemas.incident.IncidentListItem
export interface IncidentListItem {
  id: number;
  title: string;
  service_name: string;
  environment: IncidentEnvironment;
  status: IncidentStatus;
  severity: IncidentSeverity;
  created_at: string;
}

// Backend: schemas.incident.IncidentRead
export interface IncidentRead {
  id: number;
  title: string;
  service_name: string;
  environment: IncidentEnvironment;
  description: string | null;
  logs: string | null;
  stack_trace: string | null;
  status: IncidentStatus;
  severity: IncidentSeverity;
  reporter: string | null;
  combined_text: string;
  created_at: string;
  updated_at: string;
}

// Backend: schemas.incident.IncidentCreate
export interface IncidentCreate {
  title: string;
  service_name: string;
  environment: IncidentEnvironment;
  description?: string | null;
  logs?: string | null;
  stack_trace?: string | null;
  reporter?: string | null;
  status?: IncidentStatus;
  severity?: IncidentSeverity;
}

// Backend: schemas.incident.IncidentUpdate (all fields optional)
export interface IncidentUpdate {
  title?: string;
  service_name?: string;
  environment?: IncidentEnvironment;
  description?: string | null;
  logs?: string | null;
  stack_trace?: string | null;
  reporter?: string | null;
  status?: IncidentStatus;
  severity?: IncidentSeverity;
}

// Backend: schemas.incident.SimilarIncidentRead
export interface SimilarIncidentRead {
  id: number;
  title: string;
  service_name: string;
  status: IncidentStatus;
  severity: IncidentSeverity;
  similarity_score: number;
  classification: string;
}

export type RelationshipType =
  | "suggested_duplicate"
  | "suggested_related"
  | "confirmed_duplicate"
  | "related"
  | "rejected";

// Relationship types a user may set via PATCH.
export type RelationshipUpdateType =
  | "confirmed_duplicate"
  | "related"
  | "rejected";

// Backend: schemas.relationship.RelationshipRead
export interface RelationshipRead {
  id: number;
  source_incident_id: number;
  matched_incident_id: number;
  similarity_score: number;
  relationship_type: RelationshipType;
  confirmed_by_user: boolean;
  // Model that decided the suggestion and its reason; null = score only.
  ai_model: string | null;
  ai_reason: string | null;
  created_at: string;
}

// Backend: schemas.relationship.RelationshipUpdate
export interface RelationshipUpdate {
  relationship_type: RelationshipUpdateType;
  confirmed_by_user?: boolean;
}

// Backend: schemas.triage.TriageResultRead
export interface TriageResultRead {
  id: number;
  incident_id: number;
  summary: string;
  likely_root_cause: string;
  suggested_severity: string;
  suggested_owner: string;
  debugging_checklist: string[];
  model_name: string;
  created_at: string;
}

export type EventType =
  | "incident_created"
  | "embedding_generated"
  | "duplicate_suggested"
  | "marked_duplicate"
  | "marked_related"
  | "relationship_rejected"
  | "triage_generated"
  | "status_changed";

// Backend: schemas.event.IncidentEventRead
export interface IncidentEventRead {
  id: number;
  incident_id: number;
  event_type: EventType;
  event_message: string;
  created_at: string;
}

// Backend: schemas.dashboard.DashboardSummary
export interface DashboardSummary {
  total_incidents: number;
  open_incidents: number;
  investigating_incidents: number;
  high_or_critical_incidents: number;
  suggested_relationships: number;
  confirmed_duplicates: number;
  most_affected_service: string | null;
}

// Backend: schemas.dashboard.DashboardServiceCount
export interface DashboardServiceCount {
  service_name: string;
  count: number;
}

// Backend: schemas.dashboard.DashboardSeverityCount
export interface DashboardSeverityCount {
  severity: string;
  count: number;
}

export const ENVIRONMENTS: IncidentEnvironment[] = [
  "production",
  "staging",
  "local",
  "development",
  "other",
];

export const SEVERITIES: IncidentSeverity[] = [
  "low",
  "medium",
  "high",
  "critical",
];

export const STATUSES: IncidentStatus[] = [
  "open",
  "investigating",
  "resolved",
  "closed",
];
