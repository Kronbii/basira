"use client";

import clsx from "clsx";
import { useT } from "@/lib/i18n";
import { URGENCY_COLORS, URGENCY_DOT, type Urgency } from "@/lib/types";

export default function UrgencyBadge({
  urgency,
  className,
}: {
  urgency: Urgency | null | undefined;
  className?: string;
}) {
  const t = useT();
  if (!urgency) return <span className="text-sm text-gray-400">—</span>;
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium",
        URGENCY_COLORS[urgency],
        className
      )}
    >
      <span
        className={clsx("h-1.5 w-1.5 rounded-full", URGENCY_DOT[urgency])}
        aria-hidden="true"
      />
      {t(`urgency.${urgency}`)}
    </span>
  );
}
