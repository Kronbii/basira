# Basira (بصيرة) — AI Retinal Screening Platform

Commercial web platform for eye clinics (initial market: Lebanon). Doctors upload fundus/OCT
images; three ophthalmology foundation models (RETFound-Green, VisionFM, HRVRL) analyze each
image as a **council of doctors**; a consensus engine produces a verdict + agreement score;
the doctor confirms/overrides; the clinic gets branded trilingual PDF reports.
Positioning: **decision support**, never autonomous diagnosis.

## Session continuation protocol (IMPORTANT)

This project is built across multiple agent sessions. At the START of every session:

1. Read `PROGRESS.md` — current state, last session's log, explicit "NEXT STEPS".
2. Read `PLAN.md` — milestones with checkboxes; work the first unchecked tasks of the
   active milestone.
3. Before ending a session: check off completed tasks in `PLAN.md`, append a session log
   entry + updated NEXT STEPS to `PROGRESS.md`.

The user expects continuous implementation until interrupted — don't stop to ask
permission for work that follows the plan.

## Repo map

| Path | What |
|---|---|
| `backend/` | FastAPI app (port 8000), SQLAlchemy 2, JWT multi-tenant, worker in `app/workers/runner.py` |
| `ml/` | FastAPI inference service (port 8001): model adapters, quality gate, consensus engine |
| `frontend/` | Next.js 14 app router + TS + Tailwind (port 3000) |
| `deploy/`, `docker-compose.yml`, `Makefile` | Docker + dev tooling |
| `docs/` | ARCHITECTURE.md (API contract — **follow it exactly**), FEATURES.md, RESEARCH.md |
| `data/` | Runtime data dir (gitignored): uploads, heatmaps, reports, sqlite db |

## Conventions

- Python 3.11+, FastAPI, pydantic v2, SQLAlchemy 2.0, full type hints. Frontend: minimal deps.
- **Stub mode is sacred**: everything must run with no GPU, no weights, no docker, no network
  (SQLite + local FS + deterministic mock adapters). Real-model code imports torch lazily.
- Canonical label space + API contract live in `docs/ARCHITECTURE.md`. Never invent new
  response shapes; change the contract doc first if a change is needed.
- Tests: `cd backend && pytest`, `cd ml && pytest`. Keep them green.
- Demo login: `demo@basira.health` / `demo1234` (created by `python -m app.seed`).
- Dev run: `make dev` (or 4 processes: ml uvicorn :8001, backend uvicorn :8000,
  `python -m app.workers.runner`, `npm run dev`).
- Commits: only when the user asks.

## Business-critical facts

- Model weight licenses are the #1 commercial risk (most retinal FMs are non-commercial
  licensed) — see `docs/RESEARCH.md`. Architecture is adapter-based so models are swappable.
- Foundation models are encoders; diagnosis requires fine-tuned heads (`ml/scripts/finetune.py`).
- Lebanon specifics: USD cash pricing, power/internet instability (offline resilience +
  on-prem option matter), WhatsApp-centric communication, AR/FR/EN trilingual reports,
  Law 81/2018 data protection.
