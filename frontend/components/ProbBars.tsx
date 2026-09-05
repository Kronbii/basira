"use client";

import { useState } from "react";
import clsx from "clsx";
import { useLabelText, useT } from "@/lib/i18n";
import { fmtPercent } from "@/lib/format";

/**
 * Horizontal probability bars, sorted descending. Shows the top `limit`
 * labels with a toggle to reveal the rest.
 */
export default function ProbBars({
  probabilities,
  limit = 4,
}: {
  probabilities: Record<string, number>;
  limit?: number;
}) {
  const t = useT();
  const labelText = useLabelText();
  const [expanded, setExpanded] = useState(false);

  const entries = Object.entries(probabilities ?? {}).sort(
    (a, b) => b[1] - a[1]
  );
  const visible = expanded ? entries : entries.slice(0, limit);

  return (
    <div className="space-y-2">
      {visible.map(([label, prob], i) => {
        const pct = Math.min(100, Math.max(0, prob <= 1 ? prob * 100 : prob));
        return (
          <div key={label}>
            <div className="mb-0.5 flex items-baseline justify-between gap-2 text-xs">
              <span
                className={clsx(
                  "truncate",
                  i === 0 ? "font-medium text-gray-800" : "text-gray-500"
                )}
              >
                {labelText(label)}
              </span>
              <span className="shrink-0 tabular-nums text-gray-500">
                {fmtPercent(prob)}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-gray-100">
              <div
                className={clsx(
                  "h-full rounded-full transition-all duration-500",
                  i === 0 ? "bg-teal-500" : "bg-gray-300"
                )}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        );
      })}
      {entries.length > limit && (
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="text-xs font-medium text-teal-600 hover:text-teal-700"
        >
          {expanded ? t("analysis.showLess") : t("analysis.showAll")}
        </button>
      )}
    </div>
  );
}
