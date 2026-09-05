"use client";

import { useMemo } from "react";
import Link from "next/link";
import {
  Activity,
  BellRing,
  CalendarDays,
  ChevronRight,
  ClipboardCheck,
  Coins,
  TriangleAlert,
} from "lucide-react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useFetch } from "@/lib/useFetch";
import { useBuildMode } from "@/lib/useBuildMode";
import { useRecallStats } from "@/lib/useRecallStats";
import { fmtNumber, fmtUsd } from "@/lib/format";
import type { DashboardStats, Urgency } from "@/lib/types";
import { URGENCY_DOT } from "@/lib/types";
import StatCard from "@/components/StatCard";
import AnalysesTable from "@/components/AnalysesTable";
import DemoModeBanner from "@/components/DemoModeBanner";
import { listFrom, rowFromRecent } from "@/lib/normalize";
import { CardSkeleton, Skeleton, TableSkeleton } from "@/components/Skeleton";

const URGENCIES: Urgency[] = ["routine", "soon", "urgent"];

export default function DashboardPage() {
  const { lang, t } = useI18n();
  const { data, loading, error } = useFetch<DashboardStats>(
    () => api.get<DashboardStats>("/dashboard/stats"),
    []
  );

  const rows = useMemo(
    () => listFrom(data?.recent).map(rowFromRecent),
    [data]
  );

  // The build notice is a property of the models, not of one analysis — but the
  // only endpoint that discloses licensing is GET /analyses/{id}, so read it off
  // the most recent completed analysis this clinic actually ran.
  const probeId = useMemo(
    () => rows.find((r) => r.status === "done" && r.id)?.id ?? null,
    [rows]
  );
  const build = useBuildMode(probeId);
  const { stats: recallStats } = useRecallStats();

  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-48" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => (
            <CardSkeleton key={i} rows={1} />
          ))}
        </div>
        <TableSkeleton />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="card p-6 text-sm text-red-600">
        {error ?? t("common.error")}
      </div>
    );
  }

  const overdue = recallStats?.overdue ?? 0;

  return (
    <div className="space-y-6">
      <DemoModeBanner mode={build.mode} licensing={build.licensing} />

      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
          {t("dashboard.title")}
        </h1>
        <p className="mt-1 text-sm text-gray-500">{t("dashboard.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard
          label={t("dashboard.screeningsToday")}
          value={data.screenings_today ?? 0}
          icon={Activity}
          tone="accent"
        />
        <StatCard
          label={t("dashboard.screeningsMonth")}
          value={data.screenings_month ?? 0}
          icon={CalendarDays}
        />
        <StatCard
          label={t("dashboard.referableMonth")}
          value={data.referable_month ?? 0}
          icon={TriangleAlert}
          tone="warn"
        />
        <StatCard
          label={t("dashboard.pendingReviews")}
          value={data.pending_reviews ?? 0}
          icon={ClipboardCheck}
        />
        <StatCard
          label={t("dashboard.credits")}
          value={data.credits_remaining ?? 0}
          icon={Coins}
          tone="accent"
        />
      </div>

      <div className="card flex flex-wrap items-center gap-x-6 gap-y-2 p-4">
        <span className="text-sm font-medium text-gray-500">
          {t("dashboard.urgencyBreakdown")}
        </span>
        {URGENCIES.map((u) => (
          <span key={u} className="inline-flex items-center gap-2 text-sm">
            <span className={`h-2.5 w-2.5 rounded-full ${URGENCY_DOT[u]}`} />
            <span className="text-gray-600">{t(`urgency.${u}`)}</span>
            <span className="font-semibold tabular-nums text-gray-900">
              {data.urgency_breakdown?.[u] ?? 0}
            </span>
          </span>
        ))}
      </div>

      {/* Follow-up worklist teaser — recalls are recurring clinic revenue. */}
      {recallStats && (overdue > 0 || (recallStats.due_this_week ?? 0) > 0) && (
        <Link
          href="/recalls"
          className="card flex flex-wrap items-center gap-x-6 gap-y-2 p-4 transition-colors hover:border-teal-300 hover:bg-teal-50/40"
        >
          <span className="flex items-center gap-2 text-sm font-medium text-gray-700">
            <BellRing className="h-4 w-4 text-teal-600" />
            {t("dashboard.recalls")}
          </span>
          {overdue > 0 && (
            <span className="inline-flex items-center gap-1.5 text-sm text-red-700">
              <TriangleAlert className="h-3.5 w-3.5" />
              {t("dashboard.recallsOverdue", { n: fmtNumber(overdue, lang) })}
            </span>
          )}
          <span className="text-sm text-gray-600">
            {t("dashboard.recallsDue", {
              n: fmtNumber(recallStats.due_this_week ?? 0, lang),
            })}
          </span>
          <span className="text-sm font-medium tabular-nums text-teal-700 ms-auto">
            {t("dashboard.recallsRevenue", {
              amount: fmtUsd(recallStats.estimated_revenue_usd ?? 0, lang),
            })}
          </span>
        </Link>
      )}

      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-gray-900">
            {t("dashboard.recent")}
          </h2>
          <Link
            href="/analyses"
            className="inline-flex items-center gap-1 text-sm font-medium text-teal-600 hover:text-teal-700"
          >
            {t("dashboard.viewAll")}
            <ChevronRight className="h-4 w-4 rtl:rotate-180" />
          </Link>
        </div>
        <AnalysesTable rows={rows} emptyTitle={t("dashboard.noRecent")} />
      </div>
    </div>
  );
}
