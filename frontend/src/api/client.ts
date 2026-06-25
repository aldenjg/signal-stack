// Thin API client. All backend calls go through here so request logic stays
// out of components and pages.

import type {
  DashboardServiceCount,
  DashboardSeverityCount,
  DashboardSummary,
  IncidentCreate,
  IncidentEventRead,
  IncidentListItem,
  IncidentRead,
  IncidentUpdate,
  RelationshipRead,
  RelationshipUpdate,
  SimilarIncidentRead,
  TriageResultRead,
} from "./types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export interface HealthResponse {
  status: string;
}

// Error carrying the HTTP status so callers can branch (e.g. 404 -> no triage).
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init);
  if (!response.ok) {
    // FastAPI errors come back as {"detail": "..."} (or a validation array).
    let message = `Request failed: ${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body?.detail) {
        message =
          typeof body.detail === "string"
            ? body.detail
            : JSON.stringify(body.detail);
      }
    } catch {
      // Non-JSON error body; keep the status-based message.
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/api/health");
}

export function getIncidents(): Promise<IncidentListItem[]> {
  return request<IncidentListItem[]>("/api/incidents");
}

export function getIncident(id: number): Promise<IncidentRead> {
  return request<IncidentRead>(`/api/incidents/${id}`);
}

export function createIncident(payload: IncidentCreate): Promise<IncidentRead> {
  return request<IncidentRead>("/api/incidents", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateIncident(
  id: number,
  payload: IncidentUpdate
): Promise<IncidentRead> {
  return request<IncidentRead>(`/api/incidents/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getSimilarIncidents(
  id: number,
  limit?: number
): Promise<SimilarIncidentRead[]> {
  const query = limit ? `?limit=${limit}` : "";
  return request<SimilarIncidentRead[]>(`/api/incidents/${id}/similar${query}`);
}

export function getRelationships(id: number): Promise<RelationshipRead[]> {
  return request<RelationshipRead[]>(`/api/incidents/${id}/relationships`);
}

export function updateRelationship(
  relationshipId: number,
  payload: RelationshipUpdate
): Promise<RelationshipRead> {
  return request<RelationshipRead>(`/api/relationships/${relationshipId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function analyzeIncident(id: number): Promise<TriageResultRead> {
  return request<TriageResultRead>(`/api/incidents/${id}/analyze`, {
    method: "POST",
  });
}

// Returns null when no triage exists yet (backend responds 404).
export async function getTriage(id: number): Promise<TriageResultRead | null> {
  try {
    return await request<TriageResultRead>(`/api/incidents/${id}/triage`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

export function getEvents(id: number): Promise<IncidentEventRead[]> {
  return request<IncidentEventRead[]>(`/api/incidents/${id}/events`);
}

export function getDashboardSummary(): Promise<DashboardSummary> {
  return request<DashboardSummary>("/api/dashboard/summary");
}

export function getIncidentsByService(): Promise<DashboardServiceCount[]> {
  return request<DashboardServiceCount[]>("/api/dashboard/incidents-by-service");
}

export function getIncidentsBySeverity(): Promise<DashboardSeverityCount[]> {
  return request<DashboardSeverityCount[]>(
    "/api/dashboard/incidents-by-severity"
  );
}

export function getRecentIncidents(): Promise<IncidentListItem[]> {
  return request<IncidentListItem[]>("/api/dashboard/recent");
}
