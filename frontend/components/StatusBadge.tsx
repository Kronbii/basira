"use client";

import clsx from "clsx";
import { useT } from "@/lib/i18n";
import type { AnalysisStatus, ReviewStatus } from "@/lib/types";

const STATUS_COLORS: Record<AnalysisStatus, string> = {
  queued: "bg-gray-100 text-gray-600 border-gray-200",
  running: "bg-sky-50 text-sky-700 border-sky-200",
  done: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-red-50 text-red-700 border-red-200",
};

const REVIEW_COLORS: Record<ReviewStatus, string> = {
  pending: "bg-amber-50 text-amber-700 border-amber-200",
  confirmed: "bg-emerald-50 text-emerald-700 border-emerald-200",
  overridden: "bg-violet-50 text-violet-700 border-violet-200",
};

export function StatusBadge({
  status,
}: {
  status: AnalysisStatus | null | undefined;
}) {
  const t = useT();
  if (!status) return <span className="text-sm text-gray-400">—</span>;
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium",
        STATUS_COLORS[status]
      )}
    >
      {(status === "queued" || status === "running") && (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
      )}
      {t(`status.${status}`)}
    </span>
  );
}

export function ReviewBadge({
  status,
}: {
  status: ReviewStatus | null | undefined;
}) {
  const t = useT();
  if (!status) return <span className="text-sm text-gray-400">—</span>;
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        REVIEW_COLORS[status]
      )}
    >
      {t(`review.${status}`)}
    </span>
  );
}
