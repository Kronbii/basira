"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useFetch } from "@/lib/useFetch";
import { listFrom, rowFromAnalysis } from "@/lib/normalize";
import type { Query } from "@/lib/api";
import AnalysesTable from "@/components/AnalysesTable";
import Spinner from "@/components/Spinner";
import { TableSkeleton } from "@/components/Skeleton";

const STATUSES = ["queued", "running", "done", "failed"] as const;
const URGENCIES = ["routine", "soon", "urgent"] as const;

export default function AnalysesPage() {
  return (
    <Suspense
      fallback={
        <div className="flex justify-center py-16">
          <Spinner size={28} />
        </div>
      }
    >
      <AnalysesList />
    </Suspense>
  );
}

function AnalysesList() {
  const t = useT();
  const searchParams = useSearchParams();

  const [status, setStatus] = useState(searchParams.get("status") ?? "");
  const [urgency, setUrgency] = useState(searchParams.get("urgency") ?? "");
  const [pendingReview, setPendingReview] = useState(
    searchParams.get("review") === "pending"
  );

  const { data, loading, error } = useFetch<unknown>(() => {
    const query: Query = { limit: 100 };
    if (status) query.status = status;
    if (urgency) query.urgency = urgency;
    if (pendingReview) query.review = "pending";
    return api.get("/analyses", query);
  }, [status, urgency, pendingReview]);

  const rows = listFrom(data).map(rowFromAnalysis);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
        {t("analyses.title")}
      </h1>

      <div className="card flex flex-wrap items-end gap-4 p-4">
        <div>
          <label className="label" htmlFor="filter-status">
            {t("analyses.filter.status")}
          </label>
          <select
            id="filter-status"
            className="input w-40"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="">{t("analyses.all")}</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`status.${s}`)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="filter-urgency">
            {t("analyses.filter.urgency")}
          </label>
          <select
            id="filter-urgency"
            className="input w-40"
            value={urgency}
            onChange={(e) => setUrgency(e.target.value)}
          >
            <option value="">{t("analyses.all")}</option>
            {URGENCIES.map((u) => (
              <option key={u} value={u}>
                {t(`urgency.${u}`)}
              </option>
            ))}
          </select>
        </div>
        <label className="mb-2.5 flex items-center gap-2 text-sm text-gray-700">
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-gray-300 text-teal-600 focus:ring-teal-500"
            checked={pendingReview}
            onChange={(e) => setPendingReview(e.target.checked)}
          />
          {t("analyses.filter.pendingReview")}
        </label>
      </div>

      {loading ? (
        <TableSkeleton rows={8} />
      ) : error ? (
        <div className="card p-6 text-sm text-red-600">{error}</div>
      ) : (
        <AnalysesTable rows={rows} emptyTitle={t("analyses.empty")} />
      )}
    </div>
  );
}
