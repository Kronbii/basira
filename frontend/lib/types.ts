/**
 * Types mirroring the Basira backend API contract (backend port 8000, /api/v1).
 */

// ---------------------------------------------------------------------------
// Canonical condition labels (fundus v1)
// ---------------------------------------------------------------------------

export const CONDITION_LABELS = [
  "normal",
  "dr_mild",
  "dr_moderate",
  "dr_severe",
  "dr_proliferative",
  "glaucoma_suspect",
  "amd",
  "media_opacity",
  "other",
] as const;

export type ConditionLabel = (typeof CONDITION_LABELS)[number];

export const LABEL_DISPLAY: Record<ConditionLabel, string> = {
  normal: "No referable disease",
  dr_mild: "Mild NPDR",
  dr_moderate: "Moderate NPDR",
  dr_severe: "Severe NPDR",
  dr_proliferative: "Proliferative DR",
  glaucoma_suspect: "Glaucoma suspect",
  amd: "Age-related macular degeneration",
  media_opacity: "Media opacity / ungradeable region",
  other: "Other abnormality",
};

/** Badge / chip classes per condition label. */
export const LABEL_COLORS: Record<ConditionLabel, string> = {
  normal: "bg-emerald-50 text-emerald-700 border-emerald-200",
  dr_mild: "bg-lime-50 text-lime-700 border-lime-200",
  dr_moderate: "bg-amber-50 text-amber-700 border-amber-200",
  dr_severe: "bg-red-50 text-red-700 border-red-200",
  dr_proliferative: "bg-red-50 text-red-700 border-red-200",
  glaucoma_suspect: "bg-violet-50 text-violet-700 border-violet-200",
  amd: "bg-orange-50 text-orange-700 border-orange-200",
  media_opacity: "bg-gray-100 text-gray-600 border-gray-200",
  other: "bg-sky-50 text-sky-700 border-sky-200",
};

export const REFERABLE_LABELS: ReadonlySet<ConditionLabel> = new Set<ConditionLabel>([
  "dr_moderate",
  "dr_severe",
  "dr_proliferative",
  "glaucoma_suspect",
  "amd",
]);

export function labelDisplay(label: string | null | undefined): string {
  if (!label) return "—";
  return LABEL_DISPLAY[label as ConditionLabel] ?? label;
}

export function labelColor(label: string | null | undefined): string {
  return (
    LABEL_COLORS[label as ConditionLabel] ??
    "bg-gray-100 text-gray-600 border-gray-200"
  );
}

// ---------------------------------------------------------------------------
// Urgency / verdict / status
// ---------------------------------------------------------------------------

export type Urgency = "routine" | "soon" | "urgent";
export type Verdict = "unanimous" | "majority" | "split" | "abstain";
export type AnalysisStatus = "queued" | "running" | "done" | "failed";
export type ReviewStatus = "pending" | "confirmed" | "overridden";
export type Modality = "fundus" | "oct";
export type Eye = "OD" | "OS" | "OU";
export type Role = "owner" | "doctor" | "technician";
export type Lang = "en" | "fr" | "ar";

export const URGENCY_COLORS: Record<Urgency, string> = {
  routine: "bg-emerald-50 text-emerald-700 border-emerald-200",
  soon: "bg-amber-50 text-amber-700 border-amber-200",
  urgent: "bg-red-50 text-red-700 border-red-200",
};

export const URGENCY_DOT: Record<Urgency, string> = {
  routine: "bg-emerald-500",
  soon: "bg-amber-500",
  urgent: "bg-red-500",
};

export const VERDICT_COLORS: Record<Verdict, string> = {
  unanimous: "bg-teal-50 text-teal-700 border-teal-200",
  majority: "bg-sky-50 text-sky-700 border-sky-200",
  split: "bg-orange-50 text-orange-700 border-orange-200",
  abstain: "bg-gray-100 text-gray-600 border-gray-200",
};

// ---------------------------------------------------------------------------
// Auth / users / clinic
// ---------------------------------------------------------------------------

export interface ClinicRef {
  id: string;
  name: string;
}

export interface SessionUser {
  id: string;
  name: string;
  email: string;
  role: Role;
  clinic: ClinicRef;
}

export interface LoginResponse {
  access_token: string;
  user: SessionUser;
}

export interface ClinicProfile {
  id?: string;
  name: string;
  address?: string | null;
  phone?: string | null;
  report_footer?: string | null;
  credits?: number | null;
  /** M4 branding / compliance fields. */
  logo_url?: string | null;
  consult_fee_usd?: number | null;
  license_number?: string | null;
  doctor_signature_name?: string | null;
  consent_text?: string | null;
}

/**
 * Partial update body for PUT /clinics/me.
 *
 * `logo_url` is deliberately absent: the logo is a stored file, uploaded with
 * `POST /clinics/me/logo` and removed with `DELETE /clinics/me/logo`. The
 * backend's ClinicUpdate schema ignores it, so sending it here would look like
 * a working control that silently does nothing.
 */
export interface ClinicUpdate {
  name: string;
  address?: string | null;
  phone?: string | null;
  report_footer?: string | null;
  consult_fee_usd?: number | null;
  license_number?: string | null;
  doctor_signature_name?: string | null;
  consent_text?: string | null;
}

export interface ClinicUser {
  id: string;
  name: string;
  email: string;
  role: Role;
  created_at?: string | null;
}

// ---------------------------------------------------------------------------
// Patients / studies
// ---------------------------------------------------------------------------

export interface Patient {
  id: string;
  first_name: string;
  last_name: string;
  dob?: string | null;
  sex?: string | null;
  phone?: string | null;
  diabetic?: boolean | null;
  notes?: string | null;
  created_at?: string | null;
}

export interface PatientCreate {
  first_name: string;
  last_name: string;
  dob?: string | null;
  sex?: string | null;
  phone?: string | null;
  diabetic?: boolean;
  notes?: string | null;
}

export interface Study {
  id: string;
  patient_id: string;
  modality: Modality;
  eye: Eye;
  notes?: string | null;
  created_at?: string | null;
}

export interface UploadedImage {
  image_id: string;
  url: string;
}

// ---------------------------------------------------------------------------
// ML analysis payloads (as embedded in backend analysis responses)
// ---------------------------------------------------------------------------

export interface Quality {
  gradeable: boolean;
  score: number;
  issues: string[];
}

export interface ModelResult {
  model_id: string;
  display_name: string;
  version: string;
  stub: boolean;
  probabilities: Record<string, number>;
  top_label: ConditionLabel;
  heatmap_url?: string | null;
  latency_ms?: number;
}

export interface Consensus {
  probabilities: Record<string, number>;
  top_label: ConditionLabel;
  verdict: Verdict;
  agreement_score: number;
  urgency: Urgency;
  referable: boolean;
  recommendation: string;
}

export interface Review {
  status: ReviewStatus;
  label: string | null;
  notes: string | null;
  reviewer: string | null;
  reviewed_at: string | null;
}

export interface AnalysisPatientRef {
  id: string;
  first_name: string;
  last_name: string;
  dob?: string | null;
  sex?: string | null;
}

export interface Analysis {
  id: string;
  study_id: string;
  patient: AnalysisPatientRef | null;
  status: AnalysisStatus;
  created_at: string;
  completed_at?: string | null;
  modality?: Modality;
  eye?: Eye;
  image_urls: string[];
  quality: Quality | null;
  models: ModelResult[] | null;
  consensus: Consensus | null;
  review: Review | null;
  stub_mode?: boolean;
  error?: string | null;
  /** M4: per-council-member licence disclosure. */
  models_licensing?: ModelLicensing[] | null;
  /** M4: optional server-computed follow-up recall for this analysis. */
  recall?: Recall | null;
  /** M4: optional server-listed share links (falls back to local state). */
  shares?: ShareLink[] | null;
}

/** Normalized row used by the shared analyses table. */
export interface AnalysisRow {
  id: string;
  patientName: string;
  createdAt: string | null;
  status: AnalysisStatus;
  topLabel: string | null;
  urgency: Urgency | null;
  verdict: Verdict | null;
  reviewStatus: ReviewStatus | null;
  modality?: string | null;
  eye?: string | null;
}

// ---------------------------------------------------------------------------
// Dashboard / billing / reports
// ---------------------------------------------------------------------------

export interface RecentAnalysis {
  id: string;
  patient_name?: string | null;
  created_at?: string | null;
  status?: AnalysisStatus;
  top_label?: string | null;
  urgency?: Urgency | null;
  verdict?: Verdict | null;
  review_status?: ReviewStatus | null;
}

export interface DashboardStats {
  screenings_today: number;
  screenings_month: number;
  referable_month: number;
  pending_reviews: number;
  credits_remaining: number;
  urgency_breakdown: { routine: number; soon: number; urgent: number };
  recent: RecentAnalysis[];
}

export interface LedgerEntry {
  delta: number;
  reason: string;
  created_at: string;
  actor?: string | null;
}

export interface Ledger {
  balance: number;
  entries: LedgerEntry[];
}

export interface ReportResponse {
  report_id: string;
  url: string;
  /** What was actually rendered: `ar` degrades to `fr` without the Arabic font. */
  lang?: Lang | null;
  kind?: ReportKind | null;
}

// ---------------------------------------------------------------------------
// M4 — reports v2, sharing, WhatsApp
// ---------------------------------------------------------------------------

/** Audience a report is written for. */
export type ReportKind = "clinical" | "patient";

export const REPORT_KINDS: ReportKind[] = ["clinical", "patient"];

/** Languages a report can be rendered in (same set as the UI). */
export const REPORT_LANGS: Lang[] = ["en", "fr", "ar"];

/** POST /reports/{id}/share response, plus optional listing fields. */
export interface ShareLink {
  /** Share id — required by DELETE /reports/{id}/share/{share_id}. */
  id?: string | null;
  share_id?: string | null;
  report_id?: string | null;
  share_url: string;
  token?: string | null;
  expires_at?: string | null;
  created_at?: string | null;
  view_count?: number | null;
  revoked?: boolean | null;
  expired?: boolean | null;
  lang?: Lang | null;
  kind?: ReportKind | null;
}

/** GET /analyses/{id}/whatsapp response. */
export interface WhatsAppLink {
  wa_url: string;
  message_preview: string;
  share_url: string;
  expires_at?: string | null;
  /** E.164 recipient, or null when the patient has no usable number on file. */
  phone_e164?: string | null;
  report_id?: string | null;
  lang?: Lang | null;
  kind?: ReportKind | null;
}

/** The share id used by the revoke endpoint, whichever field carries it. */
export function shareId(s: ShareLink): string | null {
  return s.share_id ?? s.id ?? null;
}

// ---------------------------------------------------------------------------
// M4 — model licensing disclosure (honest research-mode notice)
// ---------------------------------------------------------------------------

/**
 * Licence posture of one council member's weights. `non_commercial` and
 * `unlicensed` are the two states that make a build research-only — see
 * docs/RESEARCH.md §1 (RETFound-Green CNCRL, VisionFM CC BY-NC 4.0,
 * HRVRL weights unlicensed).
 */
export type LicenceClass =
  | "permissive"
  | "commercial"
  | "non_commercial"
  | "unlicensed"
  | "research"
  | "mock"
  | "unknown";

export interface ModelLicensing {
  model_id?: string | null;
  display_name: string;
  stub: boolean;
  /** `mock` whenever the member ran stubbed — no weights, so no licence applies. */
  licence_class: LicenceClass | string;
  licence_name?: string | null;
  commercial_use_permitted?: boolean | null;
  notes?: string | null;
}

/** Licence classes that forbid clinical/commercial deployment. */
const RESEARCH_ONLY_CLASSES: ReadonlySet<string> = new Set([
  "non_commercial",
  "unlicensed",
  "research",
]);

export function isResearchOnlyLicence(
  licenceClass: string | null | undefined
): boolean {
  return !!licenceClass && RESEARCH_ONLY_CLASSES.has(licenceClass);
}

export const LICENCE_COLORS: Record<string, string> = {
  permissive: "bg-emerald-50 text-emerald-700 border-emerald-200",
  commercial: "bg-emerald-50 text-emerald-700 border-emerald-200",
  non_commercial: "bg-amber-50 text-amber-800 border-amber-300",
  unlicensed: "bg-red-50 text-red-700 border-red-200",
  research: "bg-amber-50 text-amber-800 border-amber-300",
  mock: "bg-sky-50 text-sky-700 border-sky-200",
  unknown: "bg-gray-100 text-gray-600 border-gray-200",
};

export function licenceColor(licenceClass: string | null | undefined): string {
  return LICENCE_COLORS[licenceClass ?? "unknown"] ?? LICENCE_COLORS.unknown;
}

/**
 * How the current result should be presented to a viewer.
 * - `demo`   — at least one member is a stub: nothing here is a real read.
 * - `research` — real weights, but at least one is non-commercial/unlicensed.
 * - `cleared`  — real weights, all licences permit deployment.
 */
export type BuildMode = "demo" | "research" | "cleared";

export function buildModeFrom(
  stubMode: boolean | null | undefined,
  models: Pick<ModelResult, "stub">[] | null | undefined,
  licensing: ModelLicensing[] | null | undefined
): BuildMode {
  const anyStub =
    !!stubMode ||
    (models ?? []).some((m) => m.stub) ||
    (licensing ?? []).some((l) => l.stub);
  if (anyStub) return "demo";
  if ((licensing ?? []).some((l) => isResearchOnlyLicence(l.licence_class))) {
    return "research";
  }
  return "cleared";
}

// ---------------------------------------------------------------------------
// M4 — recalls (clinic follow-up worklist)
// ---------------------------------------------------------------------------

export type RecallStatus =
  | "due"
  | "overdue"
  | "contacted"
  | "booked"
  | "completed"
  | "cancelled";

export type RecallChannel = "whatsapp" | "sms" | "phone";

export const RECALL_CHANNELS: RecallChannel[] = ["whatsapp", "sms", "phone"];

export const RECALL_STATUS_COLORS: Record<string, string> = {
  due: "bg-sky-50 text-sky-700 border-sky-200",
  overdue: "bg-red-50 text-red-700 border-red-200",
  contacted: "bg-amber-50 text-amber-700 border-amber-200",
  booked: "bg-emerald-50 text-emerald-700 border-emerald-200",
  completed: "bg-teal-50 text-teal-700 border-teal-200",
  cancelled: "bg-gray-100 text-gray-500 border-gray-200",
};

export function recallStatusColor(status: string | null | undefined): string {
  return (
    RECALL_STATUS_COLORS[status ?? ""] ??
    "bg-gray-100 text-gray-600 border-gray-200"
  );
}

/**
 * A recall row in UI vocabulary. The server's `pending` becomes `due`, and
 * `overdue` is derived — always build one with `normalizeRecall` rather than
 * casting a raw API row, or a status chip can print an untranslated key.
 */
export interface Recall {
  id: string;
  patient_id?: string | null;
  patient_name: string;
  patient_phone?: string | null;
  analysis_id?: string | null;
  /** Canonical condition label that drove the interval. */
  finding?: string | null;
  due_date?: string | null;
  /** Server interval key, e.g. `2_weeks`, `3_months`. */
  interval?: string | null;
  /** Follow-up interval in months (0.5 = two weeks). */
  interval_months?: number | null;
  status: RecallStatus;
  channel?: RecallChannel | null;
  notes?: string | null;
  last_contacted_at?: string | null;
  urgency?: Urgency | null;
}

export interface RecallUpdate {
  status: RecallStatus;
  channel?: RecallChannel | null;
  notes?: string | null;
}

export interface RecallStats {
  due_this_week: number;
  overdue: number;
  contacted_this_month: number;
  booked_this_month: number;
  estimated_revenue_usd: number;
  /** The fee the revenue estimate is multiplied by (Settings → consult fee). */
  consult_fee_usd?: number | null;
}

export type RecallFilter =
  | "all"
  | "due_soon"
  | "overdue"
  | "contacted"
  | "booked";

export const RECALL_FILTERS: RecallFilter[] = [
  "all",
  "due_soon",
  "overdue",
  "contacted",
  "booked",
];

/**
 * Fallback follow-up intervals (months) by canonical label, used when the
 * backend has not attached a recall to an analysis yet.
 *
 * These MUST mirror `backend/app/services/recall.py` (documented in
 * docs/ARCHITECTURE.md §M4 Recalls) — the doctor sees this proposal before
 * sign-off and the server-scheduled recall after it, and the two showing
 * different intervals for the same finding reads as a broken product.
 * `0.5` is the two-week interval; render it as weeks, not "0.5 months".
 *
 * `normal` is the one case the client cannot reproduce exactly: the server
 * uses 12 months for a diabetic patient and 24 otherwise, and the analysis
 * payload carries no diabetic flag. We propose the shorter, safer 12.
 */
export const FOLLOW_UP_MONTHS: Record<ConditionLabel, number> = {
  normal: 12,
  dr_mild: 6,
  dr_moderate: 3,
  dr_severe: 0.5,
  dr_proliferative: 0.5,
  glaucoma_suspect: 1,
  amd: 1,
  media_opacity: 0.5,
  other: 1,
};

export function followUpMonths(label: string | null | undefined): number {
  return FOLLOW_UP_MONTHS[label as ConditionLabel] ?? 1;
}

/** Whole weeks for a sub-month interval, so "2 weeks" never prints as "0.5 months". */
export function intervalWeeks(months: number): number {
  return Math.max(1, Math.round(months * 4));
}

/**
 * Add a follow-up interval in months to an ISO date, returning an ISO string.
 * A fractional interval is added in days (0.5 → 14, matching the server's
 * two-week recall) because `Date.setMonth` truncates a fractional argument and
 * would otherwise leave the due date unchanged.
 */
export function addMonthsIso(
  iso: string | null | undefined,
  months: number
): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const whole = Math.trunc(months);
  const extraDays = Math.round((months - whole) * 28);
  if (whole !== 0) {
    const day = d.getDate();
    d.setMonth(d.getMonth() + whole);
    // Clamp end-of-month rollover (31 Jan + 1 month must not become 3 March).
    if (d.getDate() < day) d.setDate(0);
  }
  if (extraDays !== 0) d.setDate(d.getDate() + extraDays);
  return d.toISOString();
}

// ---------------------------------------------------------------------------
// Timeline (normalized shapes — see lib/normalize.ts)
// ---------------------------------------------------------------------------

export interface TimelineAnalysisSummary {
  id: string;
  status: AnalysisStatus;
  top_label: string | null;
  urgency: Urgency | null;
  verdict: Verdict | null;
  review_status: ReviewStatus | null;
  created_at: string | null;
}

export interface TimelineStudy {
  id: string;
  modality: string;
  eye: string;
  created_at: string | null;
  notes: string | null;
  image_count: number | null;
  analyses: TimelineAnalysisSummary[];
}

// ---------------------------------------------------------------------------
// Council personas (used for the "council of doctors" presentation)
// ---------------------------------------------------------------------------

export interface CouncilPersona {
  match: string;
  name: string;
  persona: string;
  avatarClass: string;
}

export const COUNCIL_PERSONAS: CouncilPersona[] = [
  {
    match: "retfound",
    name: "RETFound-Green",
    persona: "Retinal generalist",
    avatarClass: "bg-teal-100 text-teal-700",
  },
  {
    match: "visionfm",
    name: "VisionFM",
    persona: "Multimodal specialist",
    avatarClass: "bg-sky-100 text-sky-700",
  },
  {
    match: "hrvrl",
    name: "HRVRL",
    persona: "High-resolution analyst",
    avatarClass: "bg-violet-100 text-violet-700",
  },
];

const FALLBACK_AVATARS = [
  "bg-teal-100 text-teal-700",
  "bg-sky-100 text-sky-700",
  "bg-violet-100 text-violet-700",
  "bg-rose-100 text-rose-700",
];

export function councilPersona(
  modelId: string,
  displayName: string,
  index: number
): { persona: string; avatarClass: string; initials: string } {
  const key = `${modelId} ${displayName}`.toLowerCase().replace(/[^a-z]/g, "");
  const found = COUNCIL_PERSONAS.find((p) => key.includes(p.match));
  const words = (displayName || modelId).split(/[\s\-_]+/).filter(Boolean);
  const initials =
    words.length >= 2
      ? (words[0][0] + words[1][0]).toUpperCase()
      : (displayName || modelId).slice(0, 2).toUpperCase();
  return {
    persona: found?.persona ?? "Council member",
    avatarClass:
      found?.avatarClass ?? FALLBACK_AVATARS[index % FALLBACK_AVATARS.length],
    initials,
  };
}
