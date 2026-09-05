# Basira — Architecture & API Contract

> This file is the single source of truth for service boundaries. Change it *before*
> changing response shapes in code.

## Services

```
┌──────────────┐   /api/v1 (rewrite)   ┌──────────────┐    poll jobs    ┌──────────────┐
│  frontend    │ ────────────────────► │  backend     │ ◄────────────── │  worker      │
│  Next.js :3000│                      │  FastAPI :8000│                │ (backend img) │
└──────────────┘                       └──────┬───────┘                 └──────┬───────┘
                                              │  SQLAlchemy                    │ httpx
                                       ┌──────▼───────┐                 ┌──────▼───────┐
                                       │ Postgres /   │                 │  ml service  │
                                       │ SQLite (dev) │                 │ FastAPI :8001 │
                                       └──────────────┘                 └──────────────┘
                          Shared DATA_DIR volume: uploads/, heatmaps/, reports/, basira.db
```

- **backend** — auth/tenancy, patients/studies/uploads, job queue (DB table), reviews,
  reports, billing, audit, dashboard. Never imports torch.
- **worker** — same codebase (`python -m app.workers.runner`); polls queued `AnalysisJob`s,
  calls ml service, stores result JSON, retries ×3 with backoff, refunds credit on failure.
- **ml service** — stateless inference: quality gate → adapters (council) → consensus →
  heatmaps. Falls back per-model to deterministic mock adapters when weights/torch absent
  (`stub: true` flags propagate to the UI's demo banner).
- **frontend** — Next.js app router; rewrites `/api/*` → backend in dev.

## Canonical label space (fundus v1)

`["normal","dr_mild","dr_moderate","dr_severe","dr_proliferative","glaucoma_suspect","amd","media_opacity","other"]`

- Referable: `{dr_moderate, dr_severe, dr_proliferative, glaucoma_suspect, amd}`
- Urgency: `dr_severe|dr_proliferative → urgent`; `dr_moderate|glaucoma_suspect|amd → soon`; else `routine`
- Each model's native labels map to this space in `ml/service/registry.yaml`.

## ML service API (:8001)

`POST /v1/analyze` `{image_path, modality: "fundus"|"oct", models?: [id]}` →

```jsonc
{
  "quality": {"gradeable": true, "score": 0.82, "issues": []},
  "results": [{
    "model_id": "retfound_green", "display_name": "Dr. R. Green — retinal generalist",
    "version": "…", "stub": true,
    "probabilities": {"normal": 0.61, "dr_mild": 0.2, "...": 0.0},
    "top_label": "normal",
    "heatmap_path": "heatmaps/<uuid>/retfound_green.png",   // DATA_DIR-relative
    "latency_ms": 42
  }],
  "consensus": {
    "probabilities": {"…": 0.0}, "top_label": "normal",
    "verdict": "unanimous" | "majority" | "split" | "abstain",
    "agreement_score": 0.93, "urgency": "routine" | "soon" | "urgent",
    "referable": false, "recommendation": "Rescreen in 12 months"
  }
}
```

`GET /v1/models`, `GET /health`.

### Consensus algorithm

- Per-model probabilities are temperature-calibrated (registry) then **averaged**.
- `verdict`: all top labels equal → unanimous; strict majority → majority; else split.
  Quality-gate failure → abstain (no diagnosis, retake guidance in recommendation).
- `agreement_score = 0.6·(fraction of model pairs with equal top label) + 0.4·(1 − mean pairwise JSD_norm)`.
- Mock adapters: hidden "truth" label derived from image-bytes hash (same for all models),
  per-model Dirichlet noise → realistic council behavior (~15% single dissent, ~5% split),
  fully deterministic per image.

## Backend API (:8000, prefix /api/v1, JWT bearer)

See CLAUDE.md for the demo login. Roles: `owner | doctor | technician`. All data scoped by
clinic_id from JWT; cross-tenant access returns 404.

| Endpoint | Notes |
|---|---|
| `POST /auth/login` | → `{access_token, user:{…, clinic}}` |
| `GET/POST /patients`, `GET/PUT /patients/{id}`, `GET /patients/{id}/timeline` | |
| `POST /studies`, `GET /studies/{id}`, `POST /studies/{id}/images` | multipart `file` |
| `POST /studies/{id}/analyze` | creates job, −1 credit (402 when empty) |
| `GET /analyses`, `GET /analyses/{id}` | shape below |
| `POST /analyses/{id}/review` | `{action: confirm|override, label?, notes?}` → review + the recall it schedules |
| `POST /analyses/{id}/report {lang,kind}` → `{report_id,url,lang,kind}`, `GET /reports/{id}.pdf` | M4 §Reports |
| `GET /dashboard/stats` | stat cards + urgency breakdown + recent 10 |
| `GET /assets/{path}?token=` | serves DATA_DIR files, traversal-safe; token in query because `<img>` can't set headers. `uploads/`, `reports/` and `branding/` are `<kind>/<clinic_id>/…` and tenancy-checked |
| `GET /billing/ledger`, `GET/POST /users`, `GET/PUT /clinics/me` | |
| `POST /clinics/me/logo`, `DELETE /clinics/me/logo` | multipart `file`, owner only — M4 §Branding |
| `POST /reports/{id}/share`, `DELETE /reports/{id}/share/{share_id}`, `GET /analyses/{id}/shares` | M4 §Share links |
| `GET /analyses/{id}/whatsapp?lang=&kind=` | M4 §WhatsApp |
| `GET /recalls`, `GET /recalls/stats`, `PATCH /recalls/{id}` | M4 §Recalls |

**Unauthenticated**, mounted at the app root (and mirrored under `/api/v1` so a deployment
that only proxies `/api/*` still works): `GET /public/reports/{token}`.

`GET /analyses/{id}`:

```jsonc
{
  "id": "…", "study_id": 1,
  "patient": {"id":1,"first_name":"…","last_name":"…","dob":"1960-01-01","sex":"F"},
  "status": "queued|running|done|failed",
  "created_at": "…", "completed_at": "…", "modality": "fundus", "eye": "OD",
  "image_urls": ["/api/v1/assets/uploads/…"],          // frontend appends ?token=
  "quality": {…} | null,
  "models": [{…, "heatmap_url": "/api/v1/assets/heatmaps/…"}] | null,
  "consensus": {…} | null,
  "review": {"status":"pending|confirmed|overridden","label":…,"notes":…,"reviewer":…,"reviewed_at":…},
  "stub_mode": true, "error": null,

  // --- M4, additive ---
  "models_licensing": [{                    // one row per council member, order as "models"
    "model_id": "retfound_green", "display_name": "RETFound-Green", "stub": true,
    "licence_class": "non_commercial" | "unlicensed" | "permissive" | "mock",
    "licence_name": "CNCRL (custom non-commercial)",
    "commercial_use_permitted": false, "notes": "…"
  }],
  "research_mode": true,                    // any member stubbed or not commercially licensed
  "recall": {…} | null                      // the follow-up task, once a doctor has signed off
}
```

## M4 — reports v2, sharing, recalls

### Reports

`POST /analyses/{id}/report {lang:"en"|"fr"|"ar", kind:"clinical"|"patient"}` →
`{report_id, url, lang, kind}` (409 unless the analysis is `done`).

- `kind="clinical"` — the chart copy: council table, per-model confidence, quality, image +
  heatmap thumbnails, consensus, follow-up, doctor sign-off, weight-licence table.
- `kind="patient"` — **one page**: traffic-light verdict, the retinal photograph, what it
  means, what to do next, the follow-up date. No probabilities, no model internals.
- Both kinds in all three languages print the decision-support disclaimer and the clinic's
  `consent_text` (falling back to the Law 81/2018 art. 91 default) in the page footer.
- Arabic: `arabic_reshaper` → `python-bidi.get_display` → embedded Noto Naskh Arabic (OFL,
  `backend/app/assets/fonts/`), right-aligned with mirrored tables and header. The Arabic
  face has no Latin glyphs, so each shaped line is split into runs and non-Arabic runs are
  drawn with Helvetica. `lang` in the response is what was actually rendered: `ar` degrades
  to `fr` when the font or the shaping libraries are missing.

### Branding

`POST /clinics/me/logo` — multipart `file`, PNG/JPEG, ≤2 MB, **owner only**; the pixels are
validated, not the declared content type. Stored at `DATA_DIR/branding/<clinic_id>/logo.<ext>`
(one per clinic; a replacement deletes the old file).

`DELETE /clinics/me/logo` — **owner only**, idempotent, → `ClinicOut` with `logo_url: null`.
It deletes the stored file as well as the reference, so a wrong mark comes off every future
report. `PUT /clinics/me` deliberately **cannot** clear the logo (its update schema has no
`logo_url`); removal has its own endpoint because the logo is a file, not a text field.

`GET/PUT /clinics/me` carry `logo_url` (read-only on `PUT`), `license_number`,
`doctor_signature_name`, `consent_text`, `consult_fee_usd`. The logo is rendered in the PDF
header; without one the header is text-only. `consent_text` is printed **verbatim**, in
whatever language the clinic wrote it; left unset (the demo clinic's state) each language
prints its own localised Law 81/2018 art. 91 default from `report_strings`.

### Share links

| Endpoint | Notes |
|---|---|
| `POST /reports/{id}/share {expires_in_days?}` | doctor/owner → `{share_id, id, report_id, share_url, token, expires_at, created_at, view_count, revoked, expired, lang, kind}` |
| `GET /public/reports/{token}` | **no auth**, PDF `inline`; 404 unknown/revoked, 410 expired, 429 throttled; increments `view_count`; errors carry no clinic or patient data |
| `DELETE /reports/{id}/share/{share_id}` | doctor/owner; revokes (idempotent) |
| `GET /analyses/{id}/shares` | every link ever minted for this analysis's reports |

Token: `secrets.token_urlsafe(32)`. Default lifetime `SHARE_LINK_DEFAULT_DAYS` (14), clamped
to `SHARE_LINK_MAX_DAYS` (90). Per-IP token bucket (20 burst, 0.2/s). Creation and every view
are audit-logged (`report.share.created` / `.viewed` / `.revoked`).

### WhatsApp

`GET /analyses/{id}/whatsapp?lang=&kind=` (doctor/owner, `kind` defaults to `patient`) →
`{wa_url, message_preview, share_url, expires_at, phone_e164, report_id, lang, kind}`.
Reuses the newest matching report and its live share link, or mints them. The message is
patient-appropriate, in the requested language, and states no finding — the diagnosis lives
behind the expiring link. Phones are normalized to E.164 for Lebanon (`+961`, leading trunk
`0` stripped, 7–8 digit subscriber numbers); without a usable number the link opens WhatsApp
with the message ready and no recipient. **Nothing is sent server-side.**

### Recalls

Interval mapping (`app/services/recall.py`) — a **Basira clinical-workflow convention for
screening recall, not a medical guideline**; the treating physician sets the final date, and
every report prints that caveat:

| Finding | Interval | Action |
|---|---|---|
| `dr_proliferative`, `dr_severe` | 2 weeks | urgent referral |
| `dr_moderate` | 3 months | ophthalmology review |
| `dr_mild` | 6 months | rescreen |
| `glaucoma_suspect`, `amd`, `other` | 1 month | specialist opinion |
| `normal` (diabetic / not) | 12 / 24 months | rescreen |
| `media_opacity` or an `abstain` verdict | 2 weeks | retake the image |

A `RecallTask` is created when a doctor confirms or overrides a review — one per analysis.
Re-reviewing re-derives the interval and due date from the corrected label but keeps the
clinic's own work (status, channel, notes, first-contact timestamp).

| Endpoint | Notes |
|---|---|
| `GET /recalls?status=&due_before=&overdue=true` | rows: `{id, patient_id, patient_name, patient_phone, analysis_id, finding, urgency, due_date, interval, interval_months, status, overdue, channel, notes, contacted_at, last_contacted_at, created_at}` |
| `PATCH /recalls/{id} {status?, channel?, notes?}` | 422 on an unknown status/channel |
| `GET /recalls/stats` | `{due_this_week, overdue, contacted_this_month, booked_this_month, estimated_revenue_usd, consult_fee_usd}` |

Status vocabulary: `pending → contacted → booked → completed`, or `cancelled`
(`due`/`open`/`scheduled`/`done` accepted as input aliases). Channels: `whatsapp|sms|phone`.
`interval` is the interval key (`2_weeks`, `3_months`, …) and `interval_months` its numeric
form, where the two-week interval is `0.5` — a client must render that as weeks, never as
"0.5 months". A client that shows a *proposed* interval before sign-off must reproduce the
table above exactly, or the doctor sees one interval before signing and another after.
`contacted_at` is stamped on first engagement, so a patient contacted *and* booked is counted
once. `estimated_revenue_usd = (recalls contacted or booked this month) × consult_fee_usd` —
a pipeline estimate of what the worklist is worth, not billed revenue.

## Data model (backend)

Clinic, User, Patient, Study, ImageAsset, AnalysisJob (result/quality/consensus JSON columns),
DoctorReview (1:1 analysis), Report, CreditLedgerEntry, AuditLog. SQLite dev / Postgres prod.

M4 adds: **ReportShare** (`token` unique, `expires_at`, `revoked_at`, `view_count`,
`last_viewed_at`) and **RecallTask** (`analysis_id` unique, `due_date`, `reason_label`,
`interval_label`, `status`, `channel`, `notes`, `contacted_at`). **Report** gains `kind`
(default `clinical`, so pre-M4 rows stay valid) alongside `lang`. **Clinic** gains
`logo_path`, `license_number`, `doctor_signature_name`, `consent_text`, `consult_fee_usd`.
SQLite dev databases are migrated additively at startup by `core/db._add_missing_columns`.

## Stub mode

The whole platform runs with zero weights, GPU, docker, or network. Real adapters lazy-import
torch in `load()`; on failure the registry substitutes the mock adapter for that model_id with
`stub=true`. The UI shows a demo banner whenever any result is stubbed.

## Ports & env

| Var | Default |
|---|---|
| `DATA_DIR` | `<repo>/data` |
| `DATABASE_URL` | `sqlite:///<DATA_DIR>/basira.db` |
| `ML_SERVICE_URL` | `http://localhost:8001` |
| `JWT_SECRET` | dev default; must be set in prod |
| `NEXT_PUBLIC_API_URL` | unset (Next rewrite to :8000) |
| `PUBLIC_BASE_URL` | `http://localhost:8000` — origin patient share links are built on. Must be the **backend** origin (the Next dev server only proxies `/api/*`) and reachable from a phone |
| `SHARE_LINK_DEFAULT_DAYS` / `SHARE_LINK_MAX_DAYS` | `14` / `90` |
