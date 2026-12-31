# Architecture

SignalStack is a three-tier application: a React + TypeScript frontend, a
FastAPI backend, and a Postgres database with the pgvector extension. The
backend talks to an external AI provider (OpenAI) for embeddings, duplicate
checks and triage.

```mermaid
flowchart TD
    UI[React + TS Frontend]
    API[FastAPI Backend]
    subgraph Services
      INC[incident_service]
      AI[ai_service]
      EMB[embedding_service]
      SIM[similarity_service]
      REL[relationship_service]
      TRI[triage_service]
      EVT[event_service]
      DASH[dashboard_service]
    end
    OPENAI[(OpenAI API)]
    DB[(Postgres + pgvector)]

    UI -->|REST /api| API
    API --> Services
    INC --> AI
    REL --> AI
    TRI --> AI
    AI --> OPENAI
    INC --> DB
    SIM --> DB
    REL --> DB
    TRI --> DB
    EVT --> DB
    DASH --> DB
```

## Frontend

- React + TypeScript + Vite, React Router.
- `src/api/` holds the typed API client (`client.ts`) and response types
  (`types.ts`). All HTTP lives here; pages and components never call `fetch`
  directly.
- `src/pages/` — `Dashboard`, `IncidentList`, `CreateIncident`, `IncidentDetail`.
- `src/components/` — small reusable UI (e.g. severity/status `Badge`).
- Styling is a single global stylesheet (`src/index.css`) — a light,
  professional theme using IBM Plex Sans/Mono; no CSS framework.
- The dev server proxies `/api` to the backend, so the browser uses relative
  paths.

## Backend

A router / service / schema / model split:

- **routers/** — thin HTTP handlers; no business logic. `incidents`,
  `relationships`, `dashboard`, `health`.
- **services/** — business logic. AI provider access stays behind service
  classes so the app is not coupled to one vendor and is easy to mock:
  - `ai_service` — embeddings, model duplicate check and structured triage (the
    only OpenAI caller).
  - `embedding_service` — embed/store helper.
  - `incident_service` — incident CRUD, weighted `combined_text`, atomic
    create-with-embedding.
  - `similarity_service` — pgvector nearest-neighbor query + threshold
    classification.
  - `relationship_service` — run the model duplicate check on candidates, then
    persist/confirm/reject suggestions.
  - `triage_service` — orchestrate triage generation + storage.
  - `event_service` — timeline events.
  - `dashboard_service` — aggregate read queries.
- **schemas/** — Pydantic request/response models.
- **models/** — SQLAlchemy ORM models.

### API surface (all under `/api`)

| Method | Path                               | Purpose                                 |
| ------ | ---------------------------------- | --------------------------------------- |
| GET    | `/health`                          | Liveness                                |
| POST   | `/incidents`                       | Create incident (embed, check, suggest) |
| GET    | `/incidents`                       | List incidents                          |
| GET    | `/incidents/{id}`                  | Get one incident                        |
| PATCH  | `/incidents/{id}`                  | Update (e.g. status/severity)           |
| DELETE | `/incidents/{id}`                  | Delete                                  |
| GET    | `/incidents/{id}/similar`          | Nearest incidents (pgvector)            |
| GET    | `/incidents/{id}/relationships`    | Persisted relationships                 |
| POST   | `/incidents/{id}/analyze`          | Generate + store triage                 |
| GET    | `/incidents/{id}/triage`           | Latest triage (404 if none)             |
| GET    | `/incidents/{id}/events`           | Timeline (oldest → newest)              |
| PATCH  | `/relationships/{id}`              | Confirm/reject a relationship           |
| GET    | `/dashboard/summary`               | Summary counts                          |
| GET    | `/dashboard/incidents-by-service`  | Counts grouped by service               |
| GET    | `/dashboard/incidents-by-severity` | Counts grouped by severity              |
| GET    | `/dashboard/recent`                | Latest 5 incidents                      |

## Request flow: create an incident

```mermaid
sequenceDiagram
    participant UI
    participant API as FastAPI
    participant INC as incident_service
    participant AI as ai_service
    participant SIM as similarity_service
    participant REL as relationship_service
    participant EVT as event_service
    participant DB as Postgres+pgvector

    UI->>API: POST /api/incidents
    API->>INC: create_incident_with_embedding
    INC->>INC: build weighted combined_text
    INC->>AI: generate_embedding(combined_text)
    AI-->>INC: vector (1536)
    INC->>DB: INSERT incident (+embedding), commit
    INC->>EVT: incident_created, embedding_generated
    API->>SIM: find_similar_incidents(id)
    SIM->>DB: nearest neighbors (cosine)
    SIM-->>API: classified matches
    API->>REL: create_similarity_suggestions(matches)
    loop each match scoring 0.58 or higher
        REL->>AI: check_duplicate(incident, candidate)
        AI-->>REL: reason + verdict
    end
    REL->>DB: INSERT duplicate and related suggestions
    REL->>EVT: duplicate_suggested (per suggestion)
    API-->>UI: 201 IncidentRead
```

The embedding is generated **before** the incident is committed, so a failed
embedding persists nothing (atomic create → clear `502`).

The model duplicate check decides what is stored:

- `duplicate` and `related` verdicts become suggestions, saved with the model
  name and its reason.
- `unrelated` verdicts store nothing.
- If a check fails, that candidate falls back to its similarity score (0.70 or
  higher suggests a duplicate, otherwise related), so a provider outage never
  hides a match.

The five nearest incidents are considered, so creating an incident makes at most
five checks. They run one after another inside the request.

## Request flow: similarity detection

```mermaid
sequenceDiagram
    participant UI
    participant API as FastAPI
    participant SIM as similarity_service
    participant DB as Postgres+pgvector

    UI->>API: GET /api/incidents/{id}/similar
    API->>SIM: find_similar_incidents(id, limit=5)
    SIM->>DB: SELECT ... ORDER BY embedding <=> :vec LIMIT 5
    DB-->>SIM: nearest rows + cosine distance
    SIM->>SIM: score = 1 - distance, then classify
    SIM-->>API: list[SimilarIncidentRead]
    API-->>UI: 200 (404 if missing, 409 if not embedded)
```

This list is classified by score alone and doesn't call the model. A match can
therefore show as `possibly_related` here while its stored relationship is a
suggested duplicate.

## Request flow: triage generation

```mermaid
sequenceDiagram
    participant UI
    participant API as FastAPI
    participant TRI as triage_service
    participant SIM as similarity_service
    participant AI as ai_service
    participant EVT as event_service
    participant DB as Postgres

    UI->>API: POST /api/incidents/{id}/analyze
    API->>TRI: generate_and_store_triage_result
    TRI->>SIM: find_similar_incidents (if embedded)
    TRI->>AI: generate_triage_summary(incident, similar)
    AI->>AI: prompt ("return valid JSON only")
    AI-->>TRI: validated dict (severity/owner/checklist checked)
    TRI->>DB: INSERT triage_results, commit
    TRI->>EVT: triage_generated
    TRI-->>API: TriageResultRead
    API-->>UI: 201 (404 if missing, 502 on AI error)
```

## Database tables

```mermaid
erDiagram
    incidents ||--o{ incident_similarities : "source"
    incidents ||--o{ incident_similarities : "matched"
    incidents ||--o{ triage_results : has
    incidents ||--o{ incident_events : has

    incidents {
        int id PK
        string title
        string service_name
        enum environment
        text description
        text logs
        text stack_trace
        enum status
        enum severity
        string reporter
        text combined_text
        vector embedding "1536, nullable"
        datetime created_at
        datetime updated_at
    }
    incident_similarities {
        int id PK
        int source_incident_id FK
        int matched_incident_id FK
        float similarity_score
        enum relationship_type
        bool confirmed_by_user
        string ai_model "nullable"
        text ai_reason "nullable"
        datetime created_at
    }
    triage_results {
        int id PK
        int incident_id FK
        text summary
        text likely_root_cause
        string suggested_severity
        string suggested_owner
        json debugging_checklist
        string model_name
        datetime created_at
    }
    incident_events {
        int id PK
        int incident_id FK
        enum event_type
        text event_message
        datetime created_at
    }
```

- **incidents** — the core record plus the pgvector `embedding`.
- **incident_similarities** — suggested/confirmed relationships
  (`suggested_duplicate`, `suggested_related`, `confirmed_duplicate`, `related`,
  `rejected`) with a `confirmed_by_user` flag for the human-in-the-loop step.
  `ai_model` and `ai_reason` record the model check, and are null when the
  suggestion came from the similarity score alone.
- **triage_results** — one row per AI triage run; the latest is returned.
- **incident_events** — append-only timeline (`incident_created`,
  `embedding_generated`, `duplicate_suggested`, `marked_duplicate`,
  `marked_related`, `relationship_rejected`, `triage_generated`,
  `status_changed`).

Schema is managed by Alembic migrations `0001`–`0006`.
