"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import clsx from "clsx";
import {
  Check,
  Copy,
  ExternalLink,
  FileText,
  Link2,
  MessageCircle,
  Trash2,
} from "lucide-react";
import { api, ApiError, withToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { listFrom, normalizeShare } from "@/lib/normalize";
import { fmtDate, fmtNumber, fmtRelativeDays, daysUntil } from "@/lib/format";
import {
  REPORT_KINDS,
  REPORT_LANGS,
  shareId,
  type Analysis,
  type Lang,
  type ReportKind,
  type ReportResponse,
  type ShareLink,
  type WhatsAppLink,
} from "@/lib/types";
import Modal from "@/components/Modal";
import Spinner from "@/components/Spinner";

const EXPIRY_CHOICES = [7, 14, 30];
const DEFAULT_EXPIRY_DAYS = 14;

/**
 * The single "Report" control: language x audience, then generate → open PDF,
 * copy a tokenized share link, or send it to the patient on WhatsApp.
 *
 * WhatsApp is the clinical channel in Lebanon (docs/RESEARCH.md §4), so the
 * doctor sees the exact outgoing message — link and expiry included — before
 * anything leaves the clinic.
 */
export default function ReportActions({ analysis }: { analysis: Analysis }) {
  const { lang: uiLang, t } = useI18n();

  const [lang, setLang] = useState<Lang>(uiLang);
  const [kind, setKind] = useState<ReportKind>("clinical");
  const [expiryDays, setExpiryDays] = useState(DEFAULT_EXPIRY_DAYS);

  const [report, setReport] = useState<ReportResponse | null>(null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [shares, setShares] = useState<ShareLink[]>([]);
  const [sharing, setSharing] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const [copyFallback, setCopyFallback] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<string | null>(null);

  const [waBusy, setWaBusy] = useState(false);
  const [wa, setWa] = useState<WhatsAppLink | null>(null);

  const copyTimer = useRef<number | null>(null);

  // Follow the UI language until the doctor picks a report language explicitly.
  const touchedLang = useRef(false);
  useEffect(() => {
    if (!touchedLang.current) setLang(uiLang);
  }, [uiLang]);

  useEffect(
    () => () => {
      if (copyTimer.current) window.clearTimeout(copyTimer.current);
    },
    []
  );

  // ---------------------------------------------------------------------
  // Existing share links. There is no contract listing endpoint yet, so try
  // the natural one and fall back to whatever the analysis payload carries —
  // either way the panel renders.
  // ---------------------------------------------------------------------
  const loadShares = useCallback(async () => {
    const embedded = listFrom(analysis.shares)
      .map(normalizeShare)
      .filter((s): s is ShareLink => s !== null);
    try {
      const data = await api.get<unknown>(`/analyses/${analysis.id}/shares`);
      const fetched = listFrom(data)
        .map(normalizeShare)
        .filter((s): s is ShareLink => s !== null);
      setShares(fetched.length > 0 ? fetched : embedded);
    } catch {
      // Endpoint absent or backend down — keep embedded/local links only.
      setShares((prev) => (prev.length > 0 ? prev : embedded));
    }
  }, [analysis.id, analysis.shares]);

  useEffect(() => {
    void loadShares();
  }, [loadShares]);

  const activeShares = useMemo(
    () => shares.filter((s) => !s.revoked),
    [shares]
  );

  // ---------------------------------------------------------------------
  // Actions
  // ---------------------------------------------------------------------

  const generate = async (): Promise<ReportResponse | null> => {
    setGenerating(true);
    setError(null);
    try {
      const res = await api.post<ReportResponse>(
        `/analyses/${analysis.id}/report`,
        { lang, kind }
      );
      setReport(res);
      return res;
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
      return null;
    } finally {
      setGenerating(false);
    }
  };

  const openPdf = () => {
    if (!report?.url) return;
    window.open(withToken(report.url), "_blank", "noopener");
  };

  const copyText = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
      setCopyFallback(null);
      if (copyTimer.current) window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopied(null), 2500);
    } catch {
      // Clipboard blocked (insecure origin / permissions) — show it to copy by hand.
      setCopyFallback(text);
    }
  };

  const createShare = async () => {
    if (!report) return;
    setSharing(true);
    setError(null);
    try {
      const res = await api.post<ShareLink>(
        `/reports/${report.report_id}/share`,
        { expires_in_days: expiryDays }
      );
      const link = normalizeShare({
        ...res,
        report_id: res.report_id ?? report.report_id,
        lang: res.lang ?? lang,
        kind: res.kind ?? kind,
      });
      if (link) {
        setShares((prev) => [link, ...prev]);
        await copyText(link.share_url);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setSharing(false);
    }
  };

  const revoke = async (share: ShareLink) => {
    const sid = shareId(share);
    const reportId = share.report_id ?? report?.report_id;
    if (!sid || !reportId) return;
    setRevoking(sid);
    setError(null);
    // Optimistic: the link is dead to the clinic the moment they click.
    setShares((prev) =>
      prev.map((s) => (shareId(s) === sid ? { ...s, revoked: true } : s))
    );
    try {
      await api.del(`/reports/${reportId}/share/${sid}`);
      setShares((prev) => prev.filter((s) => shareId(s) !== sid));
    } catch (err) {
      setShares((prev) =>
        prev.map((s) => (shareId(s) === sid ? { ...s, revoked: false } : s))
      );
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setRevoking(null);
    }
  };

  const openWhatsApp = async () => {
    setWaBusy(true);
    setError(null);
    try {
      const res = await api.get<WhatsAppLink>(
        `/analyses/${analysis.id}/whatsapp`,
        { lang, kind }
      );
      setWa(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setWaBusy(false);
    }
  };

  const confirmWhatsApp = () => {
    if (!wa?.wa_url) return;
    window.open(wa.wa_url, "_blank", "noopener");
    setWa(null);
    void loadShares();
  };

  const pickLang = (next: Lang) => {
    touchedLang.current = true;
    if (next !== lang) setReport(null);
    setLang(next);
  };

  const pickKind = (next: ReportKind) => {
    if (next !== kind) setReport(null);
    setKind(next);
  };

  const busy = generating || sharing || waBusy;

  return (
    <div className="card p-5">
      <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
        <FileText className="h-4 w-4 text-teal-600" />
        {t("report.title")}
      </h2>
      <p className="mt-1 text-sm text-gray-500">{t("report.hint")}</p>

      {/* Language */}
      <div className="mt-4">
        <p className="label">{t("report.language")}</p>
        <div className="flex flex-wrap gap-2">
          {REPORT_LANGS.map((code) => (
            <button
              key={code}
              type="button"
              onClick={() => pickLang(code)}
              aria-pressed={lang === code}
              className={clsx(
                "rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors",
                lang === code
                  ? "border-teal-500 bg-teal-50 text-teal-700"
                  : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
              )}
            >
              {t(`report.lang.${code}`)}
            </button>
          ))}
        </div>
      </div>

      {/* Audience */}
      <div className="mt-4">
        <p className="label">{t("report.audience")}</p>
        <div className="flex flex-wrap gap-2">
          {REPORT_KINDS.map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => pickKind(k)}
              aria-pressed={kind === k}
              className={clsx(
                "flex-1 rounded-lg border px-3 py-2 text-start transition-colors",
                kind === k
                  ? "border-teal-500 bg-teal-50"
                  : "border-gray-200 bg-white hover:bg-gray-50"
              )}
            >
              <span
                className={clsx(
                  "block text-sm font-medium",
                  kind === k ? "text-teal-700" : "text-gray-700"
                )}
              >
                {t(`report.kind.${k}`)}
              </span>
              <span className="mt-0.5 block text-xs text-gray-500">
                {t(`report.kind.${k}.hint`)}
              </span>
            </button>
          ))}
        </div>
      </div>

      {/* Generate / actions */}
      <div className="mt-4 space-y-2">
        {!report ? (
          <button
            type="button"
            className="btn-primary w-full"
            onClick={() => void generate()}
            disabled={busy}
          >
            {generating ? (
              <Spinner size={16} className="text-white" />
            ) : (
              <FileText className="h-4 w-4" />
            )}
            {generating ? t("report.generating") : t("report.generate")}
          </button>
        ) : (
          <>
            <p className="flex items-center gap-1.5 text-xs font-medium text-emerald-600">
              <Check className="h-3.5 w-3.5" />
              {t("report.ready", {
                lang: t(`report.lang.${lang}`),
                kind: t(`report.kind.${kind}`),
              })}
            </p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary" onClick={openPdf}>
                <ExternalLink className="h-4 w-4 rtl:-scale-x-100" />
                {t("report.openPdf")}
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void createShare()}
                disabled={busy}
              >
                {sharing ? (
                  <Spinner size={16} />
                ) : copied ? (
                  <Check className="h-4 w-4 text-emerald-600" />
                ) : (
                  <Copy className="h-4 w-4" />
                )}
                {copied ? t("report.copied") : t("report.copyLink")}
              </button>
              <button
                type="button"
                className="btn inline-flex flex-1 justify-center border-transparent bg-[#25D366] font-semibold text-white hover:bg-[#1eb356]"
                onClick={() => void openWhatsApp()}
                disabled={busy}
              >
                {waBusy ? (
                  <Spinner size={16} className="text-white" />
                ) : (
                  <MessageCircle className="h-4 w-4" />
                )}
                {t("report.whatsapp")}
              </button>
            </div>
            <label className="flex items-center gap-2 pt-1 text-xs text-gray-500">
              {t("report.linkExpiry")}
              <select
                className="rounded-md border border-gray-300 bg-white px-2 py-1 text-xs text-gray-700"
                value={expiryDays}
                onChange={(e) => setExpiryDays(Number(e.target.value))}
              >
                {EXPIRY_CHOICES.map((d) => (
                  <option key={d} value={d}>
                    {t("report.days", { n: fmtNumber(d, uiLang) })}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
      </div>

      {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

      {copyFallback && (
        <div className="mt-3 rounded-lg border border-gray-200 bg-gray-50 p-2">
          <p className="text-xs text-gray-500">{t("report.copyManual")}</p>
          <input
            readOnly
            className="input mt-1 text-xs"
            value={copyFallback}
            onFocus={(e) => e.currentTarget.select()}
          />
        </div>
      )}

      {/* Existing share links */}
      {activeShares.length > 0 && (
        <div className="mt-5 border-t border-gray-100 pt-4">
          <h3 className="flex items-center gap-2 text-sm font-medium text-gray-700">
            <Link2 className="h-3.5 w-3.5 text-gray-400" />
            {t("report.activeLinks")}
          </h3>
          <ul className="mt-2 space-y-2">
            {activeShares.map((s, i) => {
              const sid = shareId(s) ?? String(i);
              const days = daysUntil(s.expires_at);
              const expired = days !== null && days < 0;
              return (
                <li
                  key={sid}
                  className="rounded-lg border border-gray-200 bg-gray-50 p-2.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p
                        dir="ltr"
                        className="truncate text-xs font-medium text-gray-700"
                      >
                        {s.share_url}
                      </p>
                      <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-500">
                        {(s.lang || s.kind) && (
                          <span className="rounded-full border border-gray-200 bg-white px-1.5 py-0.5">
                            {[
                              s.lang ? t(`report.lang.${s.lang}`) : null,
                              s.kind ? t(`report.kind.${s.kind}`) : null,
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        )}
                        <span className={clsx(expired && "text-red-600")}>
                          {s.expires_at
                            ? expired
                              ? t("report.expired")
                              : t("report.expiresOn", {
                                  date: fmtDate(s.expires_at, uiLang),
                                  relative: fmtRelativeDays(
                                    s.expires_at,
                                    uiLang
                                  ),
                                })
                            : t("report.noExpiry")}
                        </span>
                        <span>
                          {t("report.views", {
                            n: fmtNumber(s.view_count ?? 0, uiLang),
                          })}
                        </span>
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        onClick={() => void copyText(s.share_url)}
                        className="rounded-md p-1.5 text-gray-400 hover:bg-white hover:text-gray-700"
                        aria-label={t("report.copyLink")}
                        title={t("report.copyLink")}
                      >
                        {copied === s.share_url ? (
                          <Check className="h-4 w-4 text-emerald-600" />
                        ) : (
                          <Copy className="h-4 w-4" />
                        )}
                      </button>
                      {shareId(s) && (
                        <button
                          type="button"
                          onClick={() => void revoke(s)}
                          disabled={revoking === sid}
                          className="rounded-md p-1.5 text-gray-400 hover:bg-white hover:text-red-600 disabled:opacity-50"
                          aria-label={t("report.revoke")}
                          title={t("report.revoke")}
                        >
                          {revoking === sid ? (
                            <Spinner size={16} />
                          ) : (
                            <Trash2 className="h-4 w-4" />
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {/* WhatsApp preview — exactly what the patient will receive */}
      <Modal
        open={wa !== null}
        onClose={() => setWa(null)}
        title={t("report.wa.title")}
      >
        <div className="space-y-3">
          <p className="text-sm text-gray-500">{t("report.wa.hint")}</p>
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
            <p
              dir="auto"
              className="whitespace-pre-wrap text-sm leading-relaxed text-gray-800"
            >
              {wa?.message_preview}
            </p>
          </div>
          {wa?.share_url && (
            <div>
              <p className="label mb-1">{t("report.wa.link")}</p>
              <input
                readOnly
                dir="ltr"
                className="input text-xs"
                value={wa.share_url}
                onFocus={(e) => e.currentTarget.select()}
              />
            </div>
          )}
          <p className="text-xs text-gray-500">
            {wa?.expires_at
              ? t("report.wa.expiry", {
                  date: fmtDate(wa.expires_at, uiLang),
                  relative: fmtRelativeDays(wa.expires_at, uiLang),
                })
              : t("report.wa.expiryDays", {
                  n: fmtNumber(expiryDays, uiLang),
                })}
          </p>
          <p className="text-xs text-gray-400">{t("report.wa.consent")}</p>
          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setWa(null)}
            >
              {t("common.cancel")}
            </button>
            <button
              type="button"
              className="btn border-transparent bg-[#25D366] font-semibold text-white hover:bg-[#1eb356]"
              onClick={confirmWhatsApp}
            >
              <MessageCircle className="h-4 w-4" />
              {t("report.wa.send")}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
