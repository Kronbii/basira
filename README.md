# Basira (بصيرة)

**AI retinal screening for eye clinics — a council of doctors in software.**

Basira is a multi-tenant web platform for eye clinics in Lebanon. A doctor or
technician uploads a fundus or OCT image; three independent ophthalmology
foundation models — **RETFound-Green**, **VisionFM**, and **HRVRL** — each
analyze it like members of a medical council, and a consensus engine merges
their opinions into a single verdict with an agreement score (unanimous /
majority / split), an urgency level, and a referral recommendation. The
reviewing doctor confirms or overrides the verdict, and the clinic gets a
branded PDF report for the patient file. Basira is **decision support**: it
prioritizes and second-reads, it never diagnoses on its own.

## Architecture

```
   Browser
      |
      v
+---------------------+     REST /api/v1 (JWT)      +----------------------+
|  frontend           | --------------------------> |  backend             |
|  Next.js 14  :3000  |                             |  FastAPI     :8000   |
+---------------------+                             |  auth, patients,     |
                                                    |  studies, analyses,  |
                                                    |  reviews, reports,   |
                                                    |  billing, dashboard  |
                                                    +----------+-----------+
                                                               |
                                          AnalysisJob queue (DB table)
                                                               |
                                                    +----------v-----------+
                                                    |  worker              |
                                                    |  app.workers.runner  |
                                                    +----------+-----------+
                                                               |
                                                    POST /v1/analyze
                                                               |
                                                    +----------v-----------+
                                                    |  ml service  :8001   |
                                                    |  RETFound-Green      |
                                                    |  VisionFM            |
                                                    |  HRVRL               |
                                                    |  + quality gate      |
                                                    |  + consensus engine  |
                                                    +----------+-----------+
                                                               |
+--------------------------------------------------------------v----------+
|  DATA_DIR (shared folder / docker volume)                               |
|  uploads/   heatmaps/   reports/   basira.db (SQLite in dev)            |
+-------------------------------------------------------------------------+
```

The backend and the ML service share `DATA_DIR` (default: `./data`, env
`DATA_DIR`): the backend writes uploads there, the ML service writes heatmaps
there, the report generator writes PDFs there. In docker they share the
`./data:/data` volume; in dev they share the folder directly.

## Quickstart — dev (no docker, no GPU, no weights)

Prerequisites: Python 3.11+, Node 20+.

```bash
make install    # backend/.venv + ml/.venv + frontend npm install
make seed       # creates the SQLite db with a demo clinic, users, patients
make dev        # runs ml + backend + worker + frontend in one terminal
```

`make dev` runs these four processes (you can also run them in separate
terminals yourself):

```bash
(cd ml       && .venv/bin/uvicorn service.main:app --host 0.0.0.0 --port 8001)
(cd backend  && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000)
(cd backend  && .venv/bin/python -m app.workers.runner)
(cd frontend && npm run dev)
```

Then open <http://localhost:3000> and log in with the demo account:

> **demo@basira.health** / **demo1234**

Run the test suites with `make test`.

## Quickstart — docker

```bash
cp .env.example .env      # set JWT_SECRET and POSTGRES_PASSWORD for real use
make up                   # docker compose up -d --build
make seed-docker          # seed demo data (first run only)
make logs                 # tail everything
```

Frontend on :3000, backend API on :8000, ML service on :8001. The docker
stack uses PostgreSQL 16 instead of SQLite and shares `./data` between
backend, worker, and ML service. `make down` stops it.

Note on `NEXT_PUBLIC_API_URL`: it is baked into the frontend bundle at build
time and used by the **browser**, so it must be reachable from the user's
machine — `http://localhost:8000` on a single host, your public API URL in
production (`docker compose build frontend` again after changing it).

## Stub mode (default)

Everything above runs **without model weights, GPU, or any external
service**. Each model adapter has a deterministic mock implementation that
derives plausible probabilities from the image content, so the full flow —
upload → quality gate → three model opinions → consensus → review → PDF
report — works end to end on a laptop. Responses are flagged with
`"stub": true` and the UI labels them accordingly.

To use real models: download weights with `python ml/scripts/download_weights.py`
(places them under `ml/weights/`, which is gitignored) and install torch in
the ML venv. The service detects available weights at startup and switches
those adapters out of stub mode; torch is imported lazily, so machines
without it keep working in stub mode.

## Backups

`make backup` (see `scripts/backup.sh`) archives `DATA_DIR` — and a
`pg_dump` when the docker stack is running — into `backups/` with a dated
filename, keeping the newest 14. Clinics on unstable power should run it
nightly from cron and copy archives off-site:

```cron
0 2 * * * cd /path/to/opthamology-ai && bash scripts/backup.sh >> backups/backup.log 2>&1
```

## Repository map

| Path | What it is |
|---|---|
| `backend/` | FastAPI API + SQLAlchemy models + analysis worker |
| `ml/` | ML inference service (model adapters, quality gate, consensus) |
| `frontend/` | Next.js 14 clinic web app |
| `deploy/docker/` | Dockerfiles for backend, ml, frontend |
| `scripts/` | `dev.sh` (dev runner), `backup.sh` |
| `data/` | Runtime data (gitignored): uploads, heatmaps, reports, SQLite db |
| `docs/` | Product and technical documentation |

See **[PLAN.md](PLAN.md)** for the build plan, **[PROGRESS.md](PROGRESS.md)**
for current status, and **[docs/](docs/)** for detailed documentation.

## Medical disclaimer

Basira is a clinical **decision-support** tool. It does not provide medical
diagnoses, and its output is not a substitute for examination by a qualified
ophthalmologist. Every analysis must be reviewed, and confirmed or
overridden, by a licensed physician before any clinical action. The
demo/stub mode produces synthetic results and must never be used with real
patients.

---

Proprietary software. The source is public so you can read it, but using,
copying or hosting it needs a written license from me. See [LICENSE](LICENSE).
