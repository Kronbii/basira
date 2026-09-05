/**
 * Defensive normalizers: the backend contract is stable, but list envelopes
 * and summary shapes can vary slightly — these keep every page rendering.
 */

import { daysUntil } from "./format";
import type {
  Analysis,
  AnalysisRow,
  AnalysisStatus,
  Recall,
  RecallChannel,
  RecallStatus,
  RecentAnalysis,
  ReviewStatus,
  ShareLink,
  TimelineAnalysisSummary,
  TimelineStudy,
  Urgency,
  Verdict,
} from "./types";

/* eslint-disable @typescript-eslint/no-explicit-any */

const LIST_KEYS = [
  "items",
  "results",
  "analyses",
  "patients",
  "users",
  "entries",
  "studies",
  "timeline",
  "recalls",
  "shares",
  "share_links",
  "reports",
  "data",
];

/** Accept either a bare JSON array or a {items: [...]}-style envelope. */
export function listFrom(data: unknown): any[] {
  if (Array.isArray(data)) return data;
  if (data && typeof data === "object") {
    for (const key of LIST_KEYS) {
      const value = (data as Record<string, unknown>)[key];
      if (Array.isArray(value)) return value;
    }
  }
  return [];
}

export function fullName(
  p:
    | { first_name?: string | null; last_name?: string | null; name?: string | null }
    | null
    | undefined
): string {
  if (!p) return "—";
  if (p.name) return p.name;
  const name = [p.first_name, p.last_name].filter(Boolean).join(" ").trim();
  return name || "—";
}

function asStatus(value: unknown): AnalysisStatus {
  return value === "queued" || value === "running" || value === "failed"
    ? value
    : "done";
}

function asUrgency(value: unknown): Urgency | null {
  return value === "routine" || value === "soon" || value === "urgent"
    ? value
    : null;
}

function asVerdict(value: unknown): Verdict | null {
  return value === "unanimous" ||
    value === "majority" ||
    value === "split" ||
    value === "abstain"
    ? value
    : null;
}

function asReviewStatus(value: unknown): ReviewStatus | null {
  return value === "pending" || value === "confirmed" || value === "overridden"
    ? value
    : null;
}

/** Normalize one entry from GET /analyses (or a full Analysis) into a table row. */
export function rowFromAnalysis(raw: any): AnalysisRow {
  const consensus = raw?.consensus ?? {};
  return {
    id: String(raw?.id ?? raw?.analysis_id ?? ""),
    patientName: raw?.patient_name ?? fullName(raw?.patient),
    createdAt: raw?.created_at ?? null,
    status: asStatus(raw?.status),
    topLabel: raw?.top_label ?? consensus?.top_label ?? null,
    urgency: asUrgency(raw?.urgency ?? consensus?.urgency),
    verdict: asVerdict(raw?.verdict ?? consensus?.verdict),
    reviewStatus: asReviewStatus(raw?.review_status ?? raw?.review?.status),
    modality: raw?.modality ?? null,
    eye: raw?.eye ?? null,
  };
}

export function rowFromRecent(raw: RecentAnalysis): AnalysisRow {
  return rowFromAnalysis(raw);
}

export function rowFromFullAnalysis(a: Analysis): AnalysisRow {
  return rowFromAnalysis(a);
}

// ---------------------------------------------------------------------------
// Patient timeline
// ---------------------------------------------------------------------------

function analysisSummary(raw: any): TimelineAnalysisSummary {
  const consensus = raw?.consensus ?? {};
  return {
    id: String(raw?.id ?? raw?.analysis_id ?? ""),
    status: asStatus(raw?.status),
    top_label: raw?.top_label ?? consensus?.top_label ?? null,
    urgency: asUrgency(raw?.urgency ?? consensus?.urgency),
    verdict: asVerdict(raw?.verdict ?? consensus?.verdict),
    review_status: asReviewStatus(raw?.review_status ?? raw?.review?.status),
    created_at: raw?.created_at ?? null,
  };
}

function studyFrom(raw: any): TimelineStudy {
  const images = raw?.images;
  return {
    id: String(raw?.id ?? raw?.study_id ?? ""),
    modality: raw?.modality ?? "fundus",
    eye: raw?.eye ?? "OU",
    created_at: raw?.created_at ?? null,
    notes: raw?.notes ?? null,
    image_count:
      typeof raw?.image_count === "number"
        ? raw.image_count
        : Array.isArray(images)
          ? images.length
          : typeof images === "number"
            ? images
            : null,
    analyses: listFrom(raw?.analyses).map(analysisSummary),
  };
}

/**
 * Normalize GET /patients/{id}/timeline into studies with nested analyses.
 * Handles both nested (studies containing analyses) and flat (typed entries)
 * server shapes.
 */
export function normalizeTimeline(data: unknown): TimelineStudy[] {
  const entries = listFrom(data);
  const studies: TimelineStudy[] = [];
  const byId = new Map<string, TimelineStudy>();
  const orphanAnalyses: any[] = [];

  for (const entry of entries) {
    if (!entry || typeof entry !== "object") continue;
    const type = (entry as any).type;
    const looksLikeAnalysis =
      type === "analysis" ||
      (!type &&
        (entry as any).consensus !== undefined &&
        (entry as any).modality === undefined) ||
      (!type && (entry as any).analysis_id !== undefined);

    if (looksLikeAnalysis) {
      orphanAnalyses.push(entry);
    } else {
      const study = studyFrom((entry as any).study ?? entry);
      studies.push(study);
      if (study.id) byId.set(study.id, study);
    }
  }

  for (const a of orphanAnalyses) {
    const studyId = String(a?.study_id ?? "");
    const parent = studyId ? byId.get(studyId) : undefined;
    if (parent) {
      parent.analyses.push(analysisSummary(a));
    } else {
      // Analysis without a visible study — surface it as its own entry.
      const pseudo: TimelineStudy = {
        id: studyId || String(a?.id ?? ""),
        modality: a?.modality ?? "fundus",
        eye: a?.eye ?? "OU",
        created_at: a?.created_at ?? null,
        notes: null,
        image_count: null,
        analyses: [analysisSummary(a)],
      };
      studies.push(pseudo);
      if (pseudo.id) byId.set(pseudo.id, pseudo);
    }
  }

  return studies;
}

// ---------------------------------------------------------------------------
// M4 — recalls
// ---------------------------------------------------------------------------

function asRecallStatus(value: unknown): RecallStatus {
  switch (value) {
    case "overdue":
    case "contacted":
    case "booked":
    case "completed":
    case "cancelled":
      return value;
    case "due":
    case "pending":
    case "scheduled":
    case "open":
      return "due";
    default:
      return "due";
  }
}

function asRecallChannel(value: unknown): RecallChannel | null {
  return value === "whatsapp" || value === "sms" || value === "phone"
    ? value
    : null;
}

/**
 * Normalize one GET /recalls row. The overdue state is derived client-side
 * when the server reports a plain "due" status with a past due date, so the
 * worklist is never quietly wrong about what the clinic has missed.
 */
export function normalizeRecall(raw: any): Recall {
  const status = asRecallStatus(raw?.status);
  const dueDate: string | null = raw?.due_date ?? raw?.due_on ?? null;
  // Whole days, matching the server's `overdue = due_date < today`: a recall due
  // *today* is due, not overdue, and must not be painted red.
  const days = daysUntil(dueDate);
  const isPast = days !== null && days < 0;
  const overdueFlag = raw?.overdue === true;

  return {
    id: String(raw?.id ?? raw?.recall_id ?? ""),
    patient_id: raw?.patient_id ?? raw?.patient?.id ?? null,
    patient_name: raw?.patient_name ?? fullName(raw?.patient),
    patient_phone: raw?.patient_phone ?? raw?.patient?.phone ?? null,
    analysis_id: raw?.analysis_id ?? null,
    finding: raw?.finding ?? raw?.label ?? raw?.top_label ?? null,
    due_date: dueDate,
    interval: typeof raw?.interval === "string" ? raw.interval : null,
    interval_months:
      typeof raw?.interval_months === "number"
        ? raw.interval_months
        : typeof raw?.interval === "number"
          ? raw.interval
          : null,
    status:
      status === "due" && (overdueFlag || isPast) ? "overdue" : status,
    channel: asRecallChannel(raw?.channel),
    notes: raw?.notes ?? null,
    last_contacted_at: raw?.last_contacted_at ?? raw?.contacted_at ?? null,
    urgency: asUrgency(raw?.urgency),
  };
}

/** Normalize a share-link row from any of the shapes the API may return. */
export function normalizeShare(raw: any): ShareLink | null {
  const url = raw?.share_url ?? raw?.url ?? null;
  if (!url) return null;
  return {
    id: raw?.id ?? raw?.share_id ?? null,
    share_id: raw?.share_id ?? raw?.id ?? null,
    report_id: raw?.report_id ?? null,
    share_url: String(url),
    token: raw?.token ?? null,
    expires_at: raw?.expires_at ?? null,
    created_at: raw?.created_at ?? null,
    view_count:
      typeof raw?.view_count === "number"
        ? raw.view_count
        : typeof raw?.views === "number"
          ? raw.views
          : null,
    revoked: raw?.revoked ?? null,
    lang: raw?.lang ?? null,
    kind: raw?.kind ?? null,
  };
}
