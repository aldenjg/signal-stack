# SignalStack

SignalStack is an incident triage dashboard that catches duplicate production incidents. It finds similar past incidents with pgvector, has a language model judge each match, and leaves the final decision to a person.

![Operations dashboard showing incident counts, the severity-sorted queue, and a preview of the selected incident](docs/screenshots/dashboard.png)

**Stack:** React, TypeScript and Vite · FastAPI, SQLAlchemy and Alembic · Postgres with pgvector · OpenAI

[Results](#results) · [How it works](#how-it-works) · [Getting started](#getting-started) · [Development](#development) · [Architecture](docs/architecture.md)

## Results

Duplicate detection is measured on 36 hand-labeled incident pairs, including deliberately hard cases: the same error with a different cause, and the same cause described in different words.

| Method | Duplicate precision | Duplicate recall |
| --- | --- | --- |
| Embeddings only, best single threshold | 0.65 | 1.00 |
| **Embeddings + model check** | **0.92** | **1.00** |

Embedding scores alone can't separate duplicates from incidents that are merely related, because their score ranges overlap. Adding the model check cuts false duplicates from six to one without missing a real one.

The trade-off is on related incidents. Counting both duplicates and related incidents as matches, recall drops from 0.89 to 0.78 while precision rises from 0.94 to 1.00. The dataset is small and synthetic, so treat these numbers as a guide.

## How it works

### Duplicate detection

```mermaid
flowchart LR
    A[New incident] --> B[Embed]
    B --> C[Vector search]
    C -->|score ≥ 0.58| D[Model check]
    D -->|duplicate or related| E[Suggestion]
    E --> F[Human decision]
```

1. **Embed.** The incident's fields are combined into one text, with the title, logs, service and stack trace repeated so they carry more weight. It is embedded with `text-embedding-3-small` and stored in Postgres.
2. **Search.** pgvector returns the five nearest incidents by cosine similarity. Those scoring 0.58 or higher become candidates.
3. **Check.** A chat model compares each candidate with the new incident and returns a reason and a verdict: `duplicate`, `related` or `unrelated`. Unrelated candidates are dropped. If the check fails, the similarity score decides instead, with 0.70 as the duplicate cut-off.
4. **Confirm.** Suggestions appear on the incident page with the model's reason. A person marks each one as duplicate or related, or rejects it. Nothing is merged automatically.

Below, two earlier reports of the same Stripe timeouts are suggested as duplicates, despite different wording. The webhook incident scores almost as high but has a different cause, so the model left it out.

<p align="center">
  <img src="docs/screenshots/duplicate-detection.png" width="720" alt="Similar incidents ranked by similarity score, above two suggested duplicates with the model's reasons and buttons to mark or reject each one">
</p>

### AI triage

On request, a chat model drafts a summary, likely root cause, severity, owner and debugging checklist from the incident and its closest matches. The response must be valid JSON with allowed values, or the request fails and nothing is saved.

<p align="center">
  <img src="docs/screenshots/ai-triage.png" width="720" alt="AI triage for a checkout incident, with a summary, likely root cause, suggested severity and owner, and a debugging checklist">
</p>

Creation, suggestions, decisions, triage and status changes are all recorded on the incident's timeline.

## Getting started

You need Docker and an OpenAI API key.

```bash
cp .env.example .env    # then set OPENAI_API_KEY
docker compose up --build -d
docker compose exec backend alembic upgrade head
```

| Service | URL |
| --- | --- |
| App | http://localhost:5173 |
| API docs | http://localhost:8000/docs |

Without an API key the app still loads, but creating an incident returns a `502` because it can't be embedded.

<details>
<summary><strong>Run the backend and frontend without Docker</strong></summary>

<br>

You still need Postgres with pgvector. `docker compose up -d db` starts just the database, once the root `.env` exists.

The backend reads `backend/.env` when run this way, so put `OPENAI_API_KEY` there. Leave out `DATABASE_URL` to use the database on `localhost`.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

</details>

<details>
<summary><strong>Environment variables</strong></summary>

<br>

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | _(empty)_ | Needed to create incidents and run triage |
| `DATABASE_URL` | Local Postgres | SQLAlchemy connection string |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model; must output 1536 dimensions |
| `DUPLICATE_CHECK_MODEL` | `gpt-5.4-mini` | Chat model for the duplicate check |
| `TRIAGE_MODEL` | `gpt-5.4-mini` | Chat model for triage |
| `FRONTEND_URL` | `http://localhost:5173` | Allowed CORS origins, comma-separated |
| `ENVIRONMENT` | `development` | Environment label |
| `BACKEND_URL` | `http://localhost:8000` | Where the Vite dev server proxies `/api` |
| `VITE_API_BASE_URL` | _(empty)_ | API base URL for production frontend builds; empty uses relative `/api` |

</details>

## Development

```text
backend/
  app/routers/     HTTP handlers
  app/services/    Business logic and AI provider access
  app/models/      SQLAlchemy models
  app/schemas/     Pydantic schemas
  app/evals/       Eval scoring and reports
  app/tests/       pytest suite
  alembic/         Migrations
  evals/           Labeled incident pairs and saved results
  scripts/         Eval runner and pgvector demo
frontend/src/
  api/             Typed API client
  components/      Shared UI
  pages/           Dashboard, queue, new incident, incident detail
docs/              Architecture, API reference and data model
```

Run these from `backend/`.

**Tests** use in-memory SQLite and a mocked AI service, so they need no database or API key.

```bash
pytest
```

**The eval** runs the app's own detection pipeline over the labeled pairs. Results are cached, so re-runs only pay for what changed.

```bash
python scripts/run_duplicate_eval.py --check      # embeddings + model check
python scripts/run_duplicate_eval.py --offline    # word-overlap baseline, no API calls
```

**The pgvector demo** exercises real vector search, which the SQLite tests can't. It needs the database running and makes no API calls.

```bash
python scripts/seed_similarity_demo.py
```

## Limitations

- There is no authentication; everyone shares one workspace.
- AI calls run inside the request rather than in a background queue, so a slow provider slows the app.
- Vector search has no index yet, which is fine at demo scale but not for large datasets.
- OpenAI is the only supported provider, though access is isolated in one service class.
- The frontend has no automated tests.

## License

[MIT](LICENSE)
