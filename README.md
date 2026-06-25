# SignalStack

**AI-powered incident triage dashboard that detects duplicate production
incidents with vector embeddings, then generates root-cause triage with an LLM.**

Engineers submit production incidents (error messages, logs, stack traces).
SignalStack embeds each incident with an embedding model, compares it against
historical incidents using **Postgres + pgvector** cosine similarity, suggests
likely duplicates/related incidents for a human to confirm, and uses an LLM to
generate a structured triage summary, likely root cause, suggested severity,
suggested owner, and a debugging checklist.

The technical centerpiece is **embedding-based duplicate detection** using
pgvector.

## Screenshots

### Operations dashboard

Wide ops workspace: KPI strip, incident queue with live preview, and
service/severity breakdowns.

![SignalStack operations dashboard](docs/screenshots/main-dashboard.png)

### Incident queue

Severity-prioritised queue with search and quick filters.

![Incident queue](docs/screenshots/incident-queue.png)

### Create incident

Submission form with inline guidance on what to include.

![Create incident form](docs/screenshots/create-incident.png)

### Incident detail

The main triage surface — metadata, raw input, AI triage, similar incidents,
human-confirmation relationships, and the event timeline.

_Header, raw input, and human-in-the-loop relationship confirmation:_

![Incident detail — header, raw input, and relationship confirmation](docs/screenshots/incident-details-1.png)

_AI triage (summary, root cause, suggested severity/owner, debugging checklist) and the event timeline:_

![Incident detail — AI triage and event timeline](docs/screenshots/incident-details-2.png)

_Embedding-based similar incidents (pgvector matches with similarity scores):_

![Incident detail — similar incidents](docs/screenshots/incident-details-3.png)

## Features

- **Incident submission** — title, service, environment, description, logs, stack trace, reporter, severity.
- **Embedding-based duplicate detection** — pgvector cosine similarity over a weighted incident text blob.
- **Similarity scoring & classification** — `likely_duplicate` / `possibly_related` / `weak_match` by threshold.
- **Human-in-the-loop confirmation** — suggested relationships are confirmed/rejected by a person, never auto-merged.
- **AI triage** — structured JSON: summary, likely root cause, suggested severity, suggested owner, debugging checklist.
- **Incident timeline** — events recorded for creation, embedding, suggestions, confirmations, triage, and status changes.
- **Dashboard** — totals, open/investigating counts, high/critical count, suggested/confirmed relationship counts, most-affected service, incidents by service/severity, and recent incidents.

## Tech Stack

| Layer      | Technology                                            |
| ---------- | ----------------------------------------------------- |
| Frontend   | React + TypeScript + Vite, React Router               |
| Backend    | FastAPI + Python, Pydantic                            |
| Database   | Postgres + pgvector                                   |
| ORM        | SQLAlchemy 2.x                                         |
| Migrations | Alembic                                               |
| AI         | OpenAI embeddings + chat (behind a service boundary)  |
| Testing    | pytest (backend)                                      |
| Local dev  | Docker Compose                                         |

## Architecture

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
    AI --> OPENAI
    INC --> DB
    SIM --> DB
    REL --> DB
    TRI --> DB
    EVT --> DB
    DASH --> DB
```

See [docs/architecture.md](docs/architecture.md) for request flows and the data model.

## How Duplicate Detection Works

1. On creation, the incident's fields are combined into a single **weighted text
   blob** — high-signal fields are repeated (title ×3, service ×2, logs ×3,
   stack trace ×2; environment, severity, description ×1) so they carry more
   weight in the embedding.
2. The blob is embedded (OpenAI `text-embedding-3-small`, 1536 dims) and the
   vector is stored in the `incidents.embedding` pgvector column.
3. A new/queried incident is compared against all other embedded incidents using
   **cosine distance** (`embedding <=> :vec`); similarity = `1 - distance`.
4. Matches are classified by threshold (chosen experimentally):
   - `>= 0.90` → `likely_duplicate`
   - `0.80–0.89` → `possibly_related`
   - `< 0.80` → `weak_match`
5. `likely_duplicate` and `possibly_related` matches are **persisted as
   suggestions** (`suggested_duplicate` / `suggested_related`); `weak_match` is
   ignored.

## How AI Triage Works

`POST /api/incidents/{id}/analyze` builds a prompt from the incident plus its
top similar incidents and asks the chat model for **structured JSON only**. The
system prompt instructs the model: _"Do not invent facts. If the root cause is
uncertain, say so. Return valid JSON only."_ The response is validated
(required fields present; `suggested_severity ∈ {low, medium, high, critical}`;
`suggested_owner ∈ {frontend, backend, database, infrastructure, unknown}`;
`debugging_checklist` is a list of strings) before being stored in
`triage_results`. Invalid output fails the request with a clear `502`.

## Human-in-the-Loop Workflow

SignalStack **suggests**, a person **decides**. Suggested relationships are
presented on the incident detail page with **Mark duplicate**, **Mark related**,
and **Reject** actions (`PATCH /api/relationships/{id}`). Each decision is
recorded on the incident timeline. The app never auto-merges incidents.

## Repository Structure

```
signal-stack/
├── docker-compose.yml      # Postgres (pgvector) + backend + frontend
├── .env.example            # Copy to .env and fill in values
├── backend/                # FastAPI service
│   ├── app/
│   │   ├── main.py         # App entrypoint + router wiring
│   │   ├── config.py       # Settings (pydantic-settings)
│   │   ├── database.py     # SQLAlchemy engine/session/Base
│   │   ├── models/         # incident, incident_similarity, triage_result, incident_event
│   │   ├── schemas/        # Pydantic request/response models
│   │   ├── routers/        # incidents, relationships, dashboard, health
│   │   ├── services/       # ai, embedding, similarity, relationship, triage, event, dashboard
│   │   └── tests/          # pytest
│   ├── alembic/            # Migrations (0001–0005)
│   └── scripts/            # seed_similarity_demo.py (dev pgvector check)
├── frontend/               # React + TS + Vite
│   └── src/
│       ├── api/            # client + types
│       ├── components/     # reusable UI (Badge)
│       └── pages/          # Dashboard, IncidentList, CreateIncident, IncidentDetail
└── docs/                   # architecture
```

## Local Setup

### Option A — Docker Compose (everything)

```bash
cp .env.example .env        # then set OPENAI_API_KEY
docker compose up --build
```

Services:

- Frontend: http://localhost:5173
- Backend: http://localhost:8000 (OpenAPI docs at http://localhost:8000/docs)
- Postgres: localhost:5432

Apply migrations (first run):

```bash
docker compose exec backend alembic upgrade head
```

### Option B — run each part locally

Backend:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

The Vite dev server proxies `/api` to the backend (`BACKEND_URL`, default
`http://localhost:8000`).

## Environment Variables

| Variable            | Used by  | Default                         | Purpose                                                   |
| ------------------- | -------- | ------------------------------- | --------------------------------------------------------- |
| `DATABASE_URL`      | backend  | local Postgres URL              | SQLAlchemy connection string                              |
| `OPENAI_API_KEY`    | backend  | _(empty)_                       | Required to create incidents (embeddings) and run triage  |
| `EMBEDDING_MODEL`   | backend  | `text-embedding-3-small`        | Embedding model (output size must be 1536)                |
| `TRIAGE_MODEL`      | backend  | `gpt-5.4-mini`                  | Chat model for triage                                     |
| `ENVIRONMENT`       | backend  | `development`                   | Environment label                                         |
| `FRONTEND_URL`      | backend  | `http://localhost:5173`         | CORS allow-origin(s), comma-separated                     |
| `BACKEND_URL`       | frontend | `http://localhost:8000`         | Vite dev-server proxy target                              |
| `VITE_API_BASE_URL` | frontend | _(empty → relative `/api`)_     | API base for production builds                            |

> Without `OPENAI_API_KEY`, creating an incident returns a clear `502` (the
> embedding call fails). The frontend surfaces this message instead of failing
> silently.

## Running Migrations

```bash
cd backend
alembic upgrade head           # apply all migrations
alembic history                # list migrations 0001–0005
alembic downgrade -1           # roll back one
```

`0002` enables the pgvector extension (`CREATE EXTENSION IF NOT EXISTS vector`)
and adds the `incidents.embedding` column.

## Running Tests

```bash
cd backend
pytest                         # 80 tests; runs on in-memory SQLite, no OpenAI calls
```

Tests never call the real OpenAI API (the AI service is stubbed/mocked) and
never require an API key.

### pgvector integration check (local dev only)

Unit tests run on SQLite and cannot exercise real pgvector nearest-neighbor
search. To verify similarity search against the actual Postgres + pgvector
database, run the dev-only seed script while the database is up and migrated:

```bash
cd backend
python scripts/seed_similarity_demo.py
```

It seeds incidents with deterministic, hand-built embeddings (no OpenAI call),
runs the live similarity service for a payment incident, persists suggestions,
and prints the matches with similarity scores and classifications. Demo records
are marked `reporter="seed-script"` and cleared on each run. Not part of
production startup; no tests depend on it.

## Known Limitations

- **No authentication / multi-tenancy** — single shared workspace.
- **Synchronous AI calls** — embedding/triage happen inline in the request; a
  slow provider slows the request, and there is no retry/queue.
- **Heuristic thresholds** — similarity cut-offs are hand-tuned, not learned,
  and there is no labeled evaluation set yet.
- **Single provider** — OpenAI only (kept behind a service class so it can be
  swapped).
- **Brute-force vector search** — no ANN index (e.g. HNSW/IVFFlat) yet; fine for
  demo-scale data.
- **No frontend test suite** — backend is well-covered; frontend is verified via
  `tsc --noEmit` and `npm run build`.

## Future Improvements

- Labeled **evaluation dataset** to measure duplicate-detection precision/recall and tune thresholds.
- **ANN index** (HNSW/IVFFlat) for large-scale similarity search.
- **Background jobs** for embedding/triage (queue + retries) instead of synchronous calls.
- **Incident clusters** page grouping related incidents.
- **CSV / GitHub issue import** and Markdown export.
- **Authentication** and role-based access.
- Provider-agnostic AI layer with additional embedding/LLM backends.

## Documentation

- [docs/architecture.md](docs/architecture.md) — components, request flows, data model
