"use client";

import { useEffect, useState } from "react";
import clsx from "clsx";
import { CheckCircle2, ClipboardCheck, PenLine } from "lucide-react";
import { api, ApiError, getUser } from "@/lib/api";
import { useI18n, useLabelText } from "@/lib/i18n";
import { fmtDateTime } from "@/lib/format";
import {
  CONDITION_LABELS,
  labelColor,
  type Analysis,
  type Role,
} from "@/lib/types";
import { ReviewBadge } from "./StatusBadge";
import Spinner from "./Spinner";

/** Doctor review: confirm the consensus or override it with a corrected label. */
export default function ReviewPanel({
  analysis,
  onUpdated,
}: {
  analysis: Analysis;
  onUpdated: () => void;
}) {
  const { lang, t } = useI18n();
  const labelText = useLabelText();
  const [role, setRole] = useState<Role | null>(null);
  const [mode, setMode] = useState<"idle" | "override">("idle");
  const [label, setLabel] = useState<string>(
    analysis.consensus?.top_label ?? "normal"
  );
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState<"confirm" | "override" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRole(getUser()?.role ?? null);
  }, []);

  const review = analysis.review;
  const canReview = role === "doctor" || role === "owner";

  const submit = async (action: "confirm" | "override") => {
    setBusy(action);
    setError(null);
    try {
      const body: Record<string, unknown> = { action };
      if (action === "override") {
        body.label = label;
        if (notes.trim()) body.notes = notes.trim();
      } else if (notes.trim()) {
        body.notes = notes.trim();
      }
      await api.post(`/analyses/${analysis.id}/review`, body);
      setMode("idle");
      setNotes("");
      onUpdated();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="card p-5">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-gray-900">
          <ClipboardCheck className="h-4 w-4 text-teal-600" />
          {t("review.title")}
        </h2>
        <ReviewBadge status={review?.status ?? "pending"} />
      </div>

      {/* Completed review */}
      {review && review.status !== "pending" ? (
        <div className="mt-4 space-y-2 text-sm">
          {review.status === "overridden" && review.label && (
            <p className="flex flex-wrap items-center gap-2 text-gray-700">
              <span className="text-gray-500">{t("review.overrideLabel")}:</span>
              <span
                className={clsx(
                  "inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium",
                  labelColor(review.label)
                )}
              >
                {labelText(review.label)}
              </span>
            </p>
          )}
          {review.notes && (
            <p className="rounded-lg bg-gray-50 px-3 py-2 text-gray-600">
              {review.notes}
            </p>
          )}
          <p className="flex items-center gap-1.5 text-xs text-gray-400">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {review.reviewer ? t("review.by", { name: review.reviewer }) : ""}
            {review.reviewed_at ? ` · ${fmtDateTime(review.reviewed_at, lang)}` : ""}
          </p>
        </div>
      ) : !canReview ? (
        <p className="mt-4 text-sm text-gray-500">{t("review.readonly")}</p>
      ) : (
        <div className="mt-4 space-y-3">
          {mode === "idle" ? (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="btn-primary"
                disabled={busy !== null || analysis.status !== "done"}
                onClick={() => submit("confirm")}
              >
                {busy === "confirm" ? (
                  <Spinner size={16} className="text-white" />
                ) : (
                  <CheckCircle2 className="h-4 w-4" />
                )}
                {t("review.confirm")}
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={busy !== null}
                onClick={() => setMode("override")}
              >
                <PenLine className="h-4 w-4" />
                {t("review.override")}
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              <div>
                <label className="label" htmlFor="override-label">
                  {t("review.overrideLabel")}
                </label>
                <select
                  id="override-label"
                  className="input"
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                >
                  {CONDITION_LABELS.map((l) => (
                    <option key={l} value={l}>
                      {labelText(l)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="override-notes">
                  {t("review.notes")}{" "}
                  <span className="font-normal text-gray-400">
                    ({t("common.optional")})
                  </span>
                </label>
                <textarea
                  id="override-notes"
                  className="input min-h-[70px]"
                  placeholder={t("review.notesPlaceholder")}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy !== null}
                  onClick={() => submit("override")}
                >
                  {busy === "override" && (
                    <Spinner size={16} className="text-white" />
                  )}
                  {t("review.submitOverride")}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={busy !== null}
                  onClick={() => setMode("idle")}
                >
                  {t("common.cancel")}
                </button>
              </div>
            </div>
          )}
          {error && <p className="text-sm text-red-600">{error}</p>}
        </div>
      )}
    </div>
  );
}
