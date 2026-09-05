# Basira Backend (FastAPI, port 8000)

Multi-tenant clinic API: auth, patients, studies, image uploads, analysis jobs,
doctor review, PDF reports, credits, audit log. All endpoints under `/api/v1`.

## Quickstart (zero configuration)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
source .venv/bin/activate

python -m app.seed                 # demo clinic, users, patients, studies
uvicorn app.main:app --port 8000   # API
python -m app.workers.runner       # analysis worker (second terminal)
```

Demo login: `demo@basira.health` / `demo1234` (owner). Also
`doctor@basira.health` and `tech@basira.health`, same password.

Data lives under `DATA_DIR` (default: `<repo>/data` — SQLite db, uploads,
heatmaps, reports). The worker calls the ML service at `ML_SERVICE_URL`
(default `http://localhost:8001`); if it is down, jobs retry 3 times with
backoff, then fail and refund the clinic's credit.

## Configuration (env vars, all optional)

| Variable | Default |
|---|---|
| `DATA_DIR` | `<repo>/data` |
| `DATABASE_URL` | `sqlite:///<DATA_DIR>/basira.db` |
| `ML_SERVICE_URL` | `http://localhost:8001` |
| `JWT_SECRET` | dev value — set in production |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` |

## Tests

```bash
.venv/bin/python -m pytest
```

Tests use a throwaway `DATA_DIR` + SQLite and mock the ML client at its HTTP
boundary — no services required.
