"use client";

import { useState } from "react";
import clsx from "clsx";
import { ImageOff } from "lucide-react";
import { withToken } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { ModelResult } from "@/lib/types";
import EmptyState from "./EmptyState";

/**
 * Fundus/OCT viewer: base image with a per-model heatmap overlay stacked on
 * top, an opacity slider, and thumbnails when the study has several images.
 */
export default function ImageViewer({
  imageUrls,
  models,
}: {
  imageUrls: string[];
  models: ModelResult[];
}) {
  const t = useT();
  const [imageIdx, setImageIdx] = useState(0);
  const [overlayModel, setOverlayModel] = useState<string | null>(null);
  const [opacity, setOpacity] = useState(60);

  const withHeatmaps = models.filter((m) => m.heatmap_url);
  const overlay = withHeatmaps.find((m) => m.model_id === overlayModel);
  const baseUrl = imageUrls[imageIdx];

  if (imageUrls.length === 0) {
    return (
      <div className="card">
        <EmptyState icon={ImageOff} title={t("analysis.image")} />
      </div>
    );
  }

  return (
    <div className="card overflow-hidden">
      <div className="relative flex max-h-[480px] min-h-[280px] items-center justify-center bg-gray-950">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={withToken(baseUrl)}
          alt={t("analysis.image")}
          className="max-h-[480px] w-full object-contain"
        />
        {overlay?.heatmap_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={withToken(overlay.heatmap_url)}
            alt={`${overlay.display_name} heatmap overlay`}
            className="pointer-events-none absolute inset-0 h-full max-h-[480px] w-full object-contain"
            style={{ opacity: opacity / 100 }}
          />
        )}
      </div>

      <div className="space-y-3 p-4">
        {imageUrls.length > 1 && (
          <div className="flex gap-2 overflow-x-auto">
            {imageUrls.map((url, i) => (
              <button
                key={url}
                type="button"
                onClick={() => setImageIdx(i)}
                className={clsx(
                  "h-14 w-14 shrink-0 overflow-hidden rounded-lg border-2",
                  i === imageIdx ? "border-teal-500" : "border-transparent"
                )}
                aria-label={`${t("analysis.image")} ${i + 1}`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={withToken(url)}
                  alt=""
                  className="h-full w-full object-cover"
                />
              </button>
            ))}
          </div>
        )}

        {withHeatmaps.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-gray-500">
              {t("analysis.overlay")}:
            </span>
            <button
              type="button"
              onClick={() => setOverlayModel(null)}
              className={clsx(
                "rounded-full border px-3 py-1 text-xs font-medium",
                overlayModel === null
                  ? "border-teal-500 bg-teal-50 text-teal-700"
                  : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
              )}
            >
              {t("common.none")}
            </button>
            {withHeatmaps.map((m) => (
              <button
                key={m.model_id}
                type="button"
                onClick={() => setOverlayModel(m.model_id)}
                className={clsx(
                  "rounded-full border px-3 py-1 text-xs font-medium",
                  overlayModel === m.model_id
                    ? "border-teal-500 bg-teal-50 text-teal-700"
                    : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
                )}
              >
                {m.display_name}
              </button>
            ))}
          </div>
        )}

        {overlay && (
          <label className="flex items-center gap-3 text-xs text-gray-500">
            <span className="shrink-0 font-medium">{t("analysis.opacity")}</span>
            <input
              type="range"
              min={0}
              max={100}
              value={opacity}
              onChange={(e) => setOpacity(Number(e.target.value))}
              className="h-1.5 w-full max-w-xs cursor-pointer accent-teal-600"
            />
            <span className="w-9 shrink-0 tabular-nums">{opacity}%</span>
          </label>
        )}
      </div>
    </div>
  );
}
