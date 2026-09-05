"use client";

import { useEffect, useState } from "react";
import { api } from "./api";
import { buildModeFrom, type Analysis, type BuildMode, type ModelLicensing } from "./types";

export interface BuildModeState {
  mode: BuildMode;
  licensing: ModelLicensing[] | null;
}

const UNKNOWN: BuildModeState = { mode: "cleared", licensing: null };

/**
 * Which kind of build produced the results a viewer is looking at.
 *
 * There is no platform-level licensing endpoint in the contract, so this reads
 * the state off one completed analysis (`GET /analyses/{id}` carries
 * `stub_mode` and `models_licensing`). Callers pass the newest done analysis
 * id they already know about; with none, or on any failure, the hook reports
 * `cleared` so nothing is *claimed* — the banner simply doesn't render.
 */
export function useBuildMode(analysisId: string | null | undefined): BuildModeState {
  const [state, setState] = useState<BuildModeState>(UNKNOWN);

  useEffect(() => {
    if (!analysisId) {
      setState(UNKNOWN);
      return;
    }
    let cancelled = false;
    api
      .get<Analysis>(`/analyses/${analysisId}`)
      .then((a) => {
        if (cancelled) return;
        setState({
          mode: buildModeFrom(a.stub_mode, a.models, a.models_licensing),
          licensing: a.models_licensing ?? null,
        });
      })
      .catch(() => {
        if (!cancelled) setState(UNKNOWN);
      });
    return () => {
      cancelled = true;
    };
  }, [analysisId]);

  return state;
}
