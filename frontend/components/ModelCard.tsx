"use client";

import { useState } from "react";
import clsx from "clsx";
import { Eye, EyeOff } from "lucide-react";
import { withToken } from "@/lib/api";
import { useLabelText, useT } from "@/lib/i18n";
import { fmtPercent } from "@/lib/format";
import {
  councilPersona,
  labelColor,
  type ModelLicensing,
  type ModelResult,
} from "@/lib/types";
import LicenceChip from "./LicenceChip";
import ProbBars from "./ProbBars";

/** One council member's opinion: avatar, top finding, probabilities, heatmap. */
export default function ModelCard({
  result,
  index,
  licensing,
}: {
  result: ModelResult;
  index: number;
  /** Licence posture of these weights — chipped when it restricts use. */
  licensing?: ModelLicensing | null;
}) {
  const t = useT();
  const labelText = useLabelText();
  const [showHeatmap, setShowHeatmap] = useState(false);
  const { persona, avatarClass, initials } = councilPersona(
    result.model_id,
    result.display_name,
    index
  );
  const topProb = result.probabilities?.[result.top_label];

  return (
    <div className="card flex flex-col p-5">
      <div className="flex items-start gap-3">
        <span
          className={clsx(
            "flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-sm font-bold",
            avatarClass
          )}
        >
          {initials}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="truncate text-sm font-semibold text-gray-900">
              {result.display_name}
            </p>
            {result.stub ? (
              <span className="shrink-0 rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-sky-600 ring-1 ring-sky-200">
                {t("common.demo")}
              </span>
            ) : (
              <LicenceChip
                licenceClass={licensing?.licence_class}
                licenceName={licensing?.licence_name}
              />
            )}
          </div>
          <p className="truncate text-xs text-gray-500">
            {persona} · v{result.version}
          </p>
        </div>
      </div>

      <div className="mt-4">
        <p className="text-xs font-medium uppercase tracking-wide text-gray-400">
          {t("analysis.topFinding")}
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <span
            className={clsx(
              "inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium",
              labelColor(result.top_label)
            )}
          >
            {labelText(result.top_label)}
          </span>
          {topProb !== undefined && (
            <span className="text-xs text-gray-500">
              {fmtPercent(topProb)} {t("analysis.confidence")}
            </span>
          )}
        </div>
      </div>

      <div className="mt-4 flex-1">
        <ProbBars probabilities={result.probabilities} />
      </div>

      <div className="mt-4 flex items-center justify-between border-t border-gray-100 pt-3">
        {result.heatmap_url ? (
          <button
            type="button"
            onClick={() => setShowHeatmap((v) => !v)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-teal-600 hover:text-teal-700"
          >
            {showHeatmap ? (
              <EyeOff className="h-3.5 w-3.5" />
            ) : (
              <Eye className="h-3.5 w-3.5" />
            )}
            {showHeatmap ? t("analysis.heatmap.hide") : t("analysis.heatmap.show")}
          </button>
        ) : (
          <span />
        )}
        {typeof result.latency_ms === "number" && (
          <span className="text-xs tabular-nums text-gray-400">
            {t("analysis.latency", { ms: result.latency_ms })}
          </span>
        )}
      </div>

      {showHeatmap && result.heatmap_url && (
        <div className="mt-3 overflow-hidden rounded-lg border border-gray-200 bg-gray-900">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={withToken(result.heatmap_url)}
            alt={`${result.display_name} attention heatmap`}
            className="w-full object-contain"
          />
        </div>
      )}
    </div>
  );
}
