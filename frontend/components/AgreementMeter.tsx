"use client";

import { useT } from "@/lib/i18n";

/**
 * SVG ring showing the council agreement score (0–100%).
 * Accepts either a 0..1 fraction or an already-scaled percentage.
 */
export default function AgreementMeter({
  score,
  size = 84,
}: {
  score: number | null | undefined;
  size?: number;
}) {
  const t = useT();
  const raw = score ?? 0;
  const pct = Math.min(100, Math.max(0, raw <= 1 ? raw * 100 : raw));
  const stroke = Math.max(6, Math.round(size / 11));
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const dash = (pct / 100) * circumference;

  const color =
    pct >= 80 ? "text-emerald-500" : pct >= 55 ? "text-amber-500" : "text-red-500";

  return (
    <div
      className="flex flex-col items-center gap-1"
      role="img"
      aria-label={`${t("analysis.agreement")}: ${Math.round(pct)}%`}
    >
      <div className="relative" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={stroke}
            className="stroke-gray-200"
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${dash} ${circumference - dash}`}
            className={`stroke-current ${color} transition-all duration-700`}
          />
        </svg>
        <span className="absolute inset-0 flex items-center justify-center text-base font-semibold text-gray-900">
          {Math.round(pct)}%
        </span>
      </div>
      <span className="text-xs font-medium text-gray-500">
        {t("analysis.agreement")}
      </span>
    </div>
  );
}
