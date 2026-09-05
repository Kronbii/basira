"use client";

import Link from "next/link";
import clsx from "clsx";
import { BellRing, CalendarClock } from "lucide-react";
import { useI18n, useLabelText } from "@/lib/i18n";
import { fmtDate, fmtNumber, fmtRelativeDays, daysUntil } from "@/lib/format";
import { normalizeRecall } from "@/lib/normalize";
import {
  addMonthsIso,
  followUpMonths,
  intervalWeeks,
  recallStatusColor,
  type Analysis,
} from "@/lib/types";

/**
 * Follow-up recommendation: the interval the finding earns, and the date it
 * falls due. Uses the server-side recall when one exists; otherwise shows the
 * interval the recall engine would assign, marked as a proposal so nobody
 * assumes the patient is already on the worklist.
 */
export default function FollowUpBlock({ analysis }: { analysis: Analysis }) {
  const { lang, t } = useI18n();
  const labelText = useLabelText();

  // The embedded recall arrives in server vocabulary (`pending`, no derived
  // `overdue`); normalize it or the status chip prints an untranslated key.
  const recall = analysis.recall ? normalizeRecall(analysis.recall) : null;
  // A doctor override is the clinical truth; fall back to the consensus.
  const label =
    (analysis.review?.status === "overridden" ? analysis.review.label : null) ??
    recall?.finding ??
    analysis.consensus?.top_label ??
    null;

  if (!label) return null;

  const months = recall?.interval_months ?? followUpMonths(label);
  const dueDate =
    recall?.due_date ??
    addMonthsIso(analysis.completed_at ?? analysis.created_at, months);
  const days = daysUntil(dueDate);
  const overdue = days !== null && days < 0;
  const scheduled = recall !== null;

  return (
    <div
      className={clsx(
        "card flex flex-wrap items-center gap-x-8 gap-y-4 p-5",
        overdue && "border-red-200 bg-red-50"
      )}
    >
      <div className="flex items-center gap-3">
        <span
          className={clsx(
            "flex h-10 w-10 shrink-0 items-center justify-center rounded-lg",
            overdue ? "bg-red-100 text-red-600" : "bg-teal-50 text-teal-600"
          )}
        >
          <CalendarClock className="h-5 w-5" />
        </span>
        <div>
          <p className="text-sm font-semibold text-gray-900">
            {t("followup.title")}
          </p>
          <p className="text-xs text-gray-500">
            {scheduled ? t("followup.scheduled") : t("followup.proposed")}
          </p>
        </div>
      </div>

      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-gray-400">
          {t("followup.basis")}
        </p>
        <p className="mt-0.5 text-sm text-gray-700">{labelText(label)}</p>
      </div>

      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-gray-400">
          {t("followup.interval")}
        </p>
        <p className="mt-0.5 text-sm font-medium text-gray-900">
          {months < 1
            ? t("followup.weeks", {
                n: fmtNumber(intervalWeeks(months), lang),
              })
            : t("followup.months", { n: fmtNumber(months, lang) })}
        </p>
      </div>

      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-gray-400">
          {t("followup.due")}
        </p>
        <p
          className={clsx(
            "mt-0.5 text-sm font-medium",
            overdue ? "text-red-700" : "text-gray-900"
          )}
        >
          {fmtDate(dueDate, lang)}
          <span className="ms-2 text-xs font-normal text-gray-500">
            {fmtRelativeDays(dueDate, lang)}
          </span>
        </p>
      </div>

      {recall && (
        <span
          className={clsx(
            "rounded-full border px-2.5 py-0.5 text-xs font-medium",
            recallStatusColor(recall.status)
          )}
        >
          {t(`recalls.status.${recall.status}`)}
        </span>
      )}

      <Link href="/recalls" className="btn-secondary ms-auto">
        <BellRing className="h-4 w-4" />
        {t("followup.openRecalls")}
      </Link>
    </div>
  );
}
