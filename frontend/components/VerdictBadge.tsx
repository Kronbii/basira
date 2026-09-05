"use client";

import clsx from "clsx";
import { Ban, Check, CheckCheck, TriangleAlert } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useT } from "@/lib/i18n";
import { VERDICT_COLORS, type Verdict } from "@/lib/types";

const ICONS: Record<Verdict, LucideIcon> = {
  unanimous: CheckCheck,
  majority: Check,
  split: TriangleAlert,
  abstain: Ban,
};

export default function VerdictBadge({
  verdict,
  className,
  large = false,
}: {
  verdict: Verdict | null | undefined;
  className?: string;
  large?: boolean;
}) {
  const t = useT();
  if (!verdict) return <span className="text-sm text-gray-400">—</span>;
  const Icon = ICONS[verdict];
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full border font-medium",
        large
          ? "px-3 py-1 text-sm uppercase tracking-wide"
          : "px-2.5 py-0.5 text-xs",
        VERDICT_COLORS[verdict],
        className
      )}
    >
      <Icon className={large ? "h-4 w-4" : "h-3.5 w-3.5"} aria-hidden="true" />
      {t(`verdict.${verdict}`)}
    </span>
  );
}
