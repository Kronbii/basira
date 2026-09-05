import type { Lang } from "./types";

/**
 * BCP-47 tags per UI language.
 *
 * Arabic is pinned to Latin digits (`-u-nu-latn`): ICU defaults `ar-LB` to
 * Arabic-Indic numerals (١٢٣), but Lebanese clinics, lab slips and invoices
 * all use Western digits — and mixing numbering systems inside an RTL report
 * is exactly how a dose or a date gets misread.
 */
const LOCALES: Record<Lang, string> = {
  en: "en-GB",
  fr: "fr-FR",
  ar: "ar-LB-u-nu-latn",
};

export function localeFor(lang: Lang = "en"): string {
  return LOCALES[lang] ?? LOCALES.en;
}

/** True when the active language lays out right-to-left. */
export function isRtl(lang: Lang = "en"): boolean {
  return lang === "ar";
}

// ---------------------------------------------------------------------------
// Dates
// ---------------------------------------------------------------------------

function parse(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** Intl formatters throw on an unsupported locale extension — never propagate. */
function safeFormat(
  d: Date,
  lang: Lang,
  opts: Intl.DateTimeFormatOptions
): string {
  try {
    return new Intl.DateTimeFormat(localeFor(lang), opts).format(d);
  } catch {
    try {
      return new Intl.DateTimeFormat(undefined, opts).format(d);
    } catch {
      return d.toISOString().slice(0, 10);
    }
  }
}

export function fmtDate(iso: string | null | undefined, lang: Lang = "en"): string {
  const d = parse(iso);
  if (!d) return iso ? iso : "—";
  return safeFormat(d, lang, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function fmtDateTime(
  iso: string | null | undefined,
  lang: Lang = "en"
): string {
  const d = parse(iso);
  if (!d) return iso ? iso : "—";
  return safeFormat(d, lang, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Whole days from today to `iso` (negative = in the past). */
export function daysUntil(iso: string | null | undefined): number | null {
  const d = parse(iso);
  if (!d) return null;
  const startOfDay = (x: Date) =>
    new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = startOfDay(d) - startOfDay(new Date());
  return Math.round(diff / 86_400_000);
}

/**
 * "in 12 days" / "12 days ago", localized. Falls back to the absolute date
 * where Intl.RelativeTimeFormat is unavailable.
 */
export function fmtRelativeDays(
  iso: string | null | undefined,
  lang: Lang = "en"
): string {
  const days = daysUntil(iso);
  if (days === null) return "—";
  try {
    const rtf = new Intl.RelativeTimeFormat(localeFor(lang), {
      numeric: "auto",
    });
    if (Math.abs(days) >= 60) {
      return rtf.format(Math.round(days / 30), "month");
    }
    return rtf.format(days, "day");
  } catch {
    return fmtDate(iso, lang);
  }
}

// ---------------------------------------------------------------------------
// Numbers
// ---------------------------------------------------------------------------

export function fmtNumber(
  value: number | null | undefined,
  lang: Lang = "en",
  opts: Intl.NumberFormatOptions = {}
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  try {
    return new Intl.NumberFormat(localeFor(lang), opts).format(value);
  } catch {
    return String(value);
  }
}

/** USD — Lebanon's clinic economy is dollarized (docs/RESEARCH.md §4). */
export function fmtUsd(
  value: number | null | undefined,
  lang: Lang = "en",
  { cents = false }: { cents?: boolean } = {}
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  try {
    return new Intl.NumberFormat(localeFor(lang), {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: cents ? 2 : 0,
      maximumFractionDigits: cents ? 2 : 0,
    }).format(value);
  } catch {
    return `$${value.toFixed(cents ? 2 : 0)}`;
  }
}

export function fmtPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  // Accept either a 0..1 fraction or an already-scaled percentage.
  const pct = value <= 1 ? value * 100 : value;
  return `${Math.round(Math.min(100, Math.max(0, pct)))}%`;
}

/** Locale-aware percentage for display text (keeps fmtPercent for CSS widths). */
export function fmtPercentLocalized(
  value: number | null | undefined,
  lang: Lang = "en"
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const fraction = value <= 1 ? value : value / 100;
  return fmtNumber(Math.min(1, Math.max(0, fraction)), lang, {
    style: "percent",
    maximumFractionDigits: 0,
  });
}

export function ageFromDob(dob: string | null | undefined): number | null {
  const d = parse(dob);
  if (!d) return null;
  const now = new Date();
  let age = now.getFullYear() - d.getFullYear();
  const m = now.getMonth() - d.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < d.getDate())) age -= 1;
  return age >= 0 && age < 130 ? age : null;
}

export function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Digits-only phone, usable in a wa.me deep link. */
export function waPhone(phone: string | null | undefined): string | null {
  if (!phone) return null;
  const digits = phone.replace(/[^\d]/g, "").replace(/^00/, "");
  return digits.length >= 8 ? digits : null;
}

/** Build a wa.me deep link with a prefilled message. */
export function waLink(
  phone: string | null | undefined,
  message: string
): string | null {
  const digits = waPhone(phone);
  if (!digits) return null;
  return `https://wa.me/${digits}?text=${encodeURIComponent(message)}`;
}
