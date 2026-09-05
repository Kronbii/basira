"use client";

import Link from "next/link";
import { Activity } from "lucide-react";
import { useI18n, useLabelText } from "@/lib/i18n";
import { fmtDateTime } from "@/lib/format";
import type { AnalysisRow } from "@/lib/types";
import UrgencyBadge from "./UrgencyBadge";
import VerdictBadge from "./VerdictBadge";
import { ReviewBadge, StatusBadge } from "./StatusBadge";
import EmptyState from "./EmptyState";

/** Shared analyses table used by the dashboard and the analyses list. */
export default function AnalysesTable({
  rows,
  emptyTitle,
  emptyHint,
}: {
  rows: AnalysisRow[];
  emptyTitle: string;
  emptyHint?: string;
}) {
  const { lang, t } = useI18n();
  const labelText = useLabelText();

  if (rows.length === 0) {
    return (
      <div className="card">
        <EmptyState icon={Activity} title={emptyTitle} hint={emptyHint} />
      </div>
    );
  }

  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-[720px] border-collapse">
        <thead>
          <tr className="border-b border-gray-200">
            <th className="th">{t("table.patient")}</th>
            <th className="th">{t("table.time")}</th>
            <th className="th">{t("table.status")}</th>
            <th className="th">{t("table.finding")}</th>
            <th className="th">{t("table.verdict")}</th>
            <th className="th">{t("table.urgency")}</th>
            <th className="th">{t("table.review")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className="group border-b border-gray-100 last:border-0 hover:bg-gray-50"
            >
              <td className="td">
                <Link
                  href={`/analyses/${row.id}`}
                  className="font-medium text-gray-900 group-hover:text-teal-700"
                >
                  {row.patientName}
                </Link>
                {(row.modality || row.eye) && (
                  <span className="ms-2 text-xs uppercase text-gray-400">
                    {[row.modality, row.eye].filter(Boolean).join(" · ")}
                  </span>
                )}
              </td>
              <td className="td whitespace-nowrap text-gray-500">
                {fmtDateTime(row.createdAt, lang)}
              </td>
              <td className="td">
                <StatusBadge status={row.status} />
              </td>
              <td className="td">
                {row.topLabel ? (
                  labelText(row.topLabel)
                ) : (
                  <span className="text-gray-400">—</span>
                )}
              </td>
              <td className="td">
                <VerdictBadge verdict={row.verdict} />
              </td>
              <td className="td">
                <UrgencyBadge urgency={row.urgency} />
              </td>
              <td className="td">
                <ReviewBadge status={row.reviewStatus} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
