"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api";
import type { RecallStats } from "./types";

const TTL_MS = 30_000;

/**
 * Shared /recalls/stats fetch. The sidebar badge, the mobile nav and the
 * recalls page all want the same numbers on the same render — a short-lived
 * shared promise keeps that to one request instead of three.
 */
let cache: { at: number; promise: Promise<RecallStats> } | null = null;

export function invalidateRecallStats(): void {
  cache = null;
}

function fetchStats(): Promise<RecallStats> {
  const now = Date.now();
  if (cache && now - cache.at < TTL_MS) return cache.promise;
  const promise = api.get<RecallStats>("/recalls/stats");
  cache = { at: now, promise };
  // A failed fetch must not be cached, or a transient outage sticks.
  promise.catch(() => {
    if (cache?.promise === promise) cache = null;
  });
  return promise;
}

export interface RecallStatsState {
  stats: RecallStats | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

export function useRecallStats(): RecallStatsState {
  const [stats, setStats] = useState<RecallStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => {
    invalidateRecallStats();
    setTick((n) => n + 1);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchStats()
      .then((data) => {
        if (cancelled) return;
        setStats(data);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        // Recalls may not be deployed yet — degrade to "no badge, no numbers".
        setStats(null);
        setError(err instanceof ApiError ? err.detail : "Unavailable");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  return { stats, loading, error, reload };
}
