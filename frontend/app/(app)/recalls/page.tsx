"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import clsx from "clsx";
import {
  AlertTriangle,
  BellRing,
  CalendarCheck,
  CalendarClock,
  Check,
  ChevronRight,
  DollarSign,
  MessageCircle,
  Phone,
  PhoneCall,
  Send,
} from "lucide-react";
import { api, ApiError, getUser, type Query } from "@/lib/api";
import { useI18n, useLabelText } from "@/lib/i18n";
import { useFetch } from "@/lib/useFetch";
import { useRecallStats } from "@/lib/useRecallStats";
import { listFrom, normalizeRecall } from "@/lib/normalize";
import {
  daysUntil,
  fmtDate,
  fmtNumber,
  fmtRelativeDays,
  fmtUsd,
  waLink,
} from "@/lib/format";
import {
  intervalWeeks,
  RECALL_CHANNELS,
  RECALL_FILTERS,
  recallStatusColor,
  type Recall,
  type RecallChannel,
  type RecallFilter,
  type RecallStatus,
} from "@/lib/types";
import EmptyState from "@/components/EmptyState";
import StatCard from "@/components/StatCard";
import Spinner from "@/components/Spinner";
import { CardSkeleton, TableSkeleton } from "@/components/Skeleton";

/** How far ahead "due soon" looks. */
const DUE_SOON_DAYS = 14;

const CHANNEL_ICONS: Record<RecallChannel, typeof MessageCircle> = {
  whatsapp: MessageCircle,
  sms: Send,
  phone: PhoneCall,
};

function isoDate(offsetDays: number): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

/** Server-side filter params per tab (see GET /recalls contract). */
function queryFor(filter: RecallFilter): Query {
  switch (filter) {
    case "due_soon":
      return { status: "due", due_before: isoDate(DUE_SOON_DAYS) };
    case "overdue":
      return { overdue: true };
    case "contacted":
      return { status: "contacted" };
    case "booked":
      return { status: "booked" };
    default:
      return {};
  }
}

/**
 * The same predicate applied client-side. Belt and braces: a worklist that
 * silently shows the wrong cohort is worse than one that shows nothing, and
 * the clinic makes phone calls off these rows.
 */
function matchesFilter(r: Recall, filter: RecallFilter): boolean {
  const days = daysUntil(r.due_date);
  switch (filter) {
    case "due_soon":
      return r.status === "due" && days !== null && days >= 0 && days <= DUE_SOON_DAYS;
    case "overdue":
      return r.status === "overdue";
    case "contacted":
      return r.status === "contacted";
    case "booked":
      return r.status === "booked";
    default:
      return true;
  }
}

export default function RecallsPage() {
  const { lang, t } = useI18n();
  const [filter, setFilter] = useState<RecallFilter>("all");

  const {
    stats,
    loading: statsLoading,
    error: statsError,
    reload: reloadStats,
  } = useRecallStats();

  const { data, loading, error, reload } = useFetch<unknown>(
    () => api.get<unknown>("/recalls", queryFor(filter)),
    [filter]
  );

  const [rows, setRows] = useState<Recall[]>([]);
  const [rowError, setRowError] = useState<string | null>(null);

  useEffect(() => {
    setRows(listFrom(data).map(normalizeRecall));
  }, [data]);

  const visible = useMemo(
    () => rows.filter((r) => matchesFilter(r, filter)),
    [rows, filter]
  );

  /** Optimistic PATCH /recalls/{id}: paint the row, then reconcile. */
  const update = async (
    recall: Recall,
    status: RecallStatus,
    channel?: RecallChannel
  ) => {
    const before = recall;
    setRowError(null);
    setRows((prev) =>
      prev.map((r) =>
        r.id === recall.id
          ? {
              ...r,
              status,
              channel: channel ?? r.channel,
              last_contacted_at:
                status === "contacted"
                  ? new Date().toISOString()
                  : r.last_contacted_at,
            }
          : r
      )
    );
    try {
      await api.patch(`/recalls/${recall.id}`, {
        status,
        ...(channel ? { channel } : {}),
      });
      reloadStats();
    } catch (err) {
      // Roll back to exactly what the server last told us.
      setRows((prev) => prev.map((r) => (r.id === before.id ? before : r)));
      setRowError(err instanceof ApiError ? err.detail : t("common.error"));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
            {t("recalls.title")}
          </h1>
          <p className="mt-1 text-sm text-gray-500">{t("recalls.subtitle")}</p>
        </div>
      </div>

      {/* Stats — recovered revenue is the owner's ROI number, so it leads. */}
      {statsLoading ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <CardSkeleton rows={2} />
          <CardSkeleton rows={2} />
          <CardSkeleton rows={2} />
        </div>
      ) : stats ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <RevenueHero
            amount={stats.estimated_revenue_usd ?? 0}
            booked={stats.booked_this_month ?? 0}
          />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:col-span-2">
            <StatCard
              label={t("recalls.stats.dueThisWeek")}
              value={fmtNumber(stats.due_this_week ?? 0, lang)}
              icon={CalendarClock}
              tone="accent"
            />
            <StatCard
              label={t("recalls.stats.overdue")}
              value={fmtNumber(stats.overdue ?? 0, lang)}
              icon={AlertTriangle}
              tone="warn"
            />
            <StatCard
              label={t("recalls.stats.contactedThisMonth")}
              value={fmtNumber(stats.contacted_this_month ?? 0, lang)}
              icon={PhoneCall}
            />
            <StatCard
              label={t("recalls.stats.bookedThisMonth")}
              value={fmtNumber(stats.booked_this_month ?? 0, lang)}
              icon={CalendarCheck}
              tone="accent"
            />
          </div>
        </div>
      ) : (
        statsError && (
          <div className="card p-4 text-sm text-gray-500">
            {t("recalls.statsUnavailable")}
          </div>
        )
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2">
        {RECALL_FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            onClick={() => setFilter(f)}
            aria-pressed={filter === f}
            className={clsx(
              "rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors",
              filter === f
                ? "border-teal-500 bg-teal-50 text-teal-700"
                : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
            )}
          >
            {t(`recalls.filter.${f}`)}
          </button>
        ))}
      </div>

      {rowError && (
        <p role="alert" className="text-sm text-red-600">
          {rowError}
        </p>
      )}

      {/* Worklist */}
      {loading ? (
        <TableSkeleton />
      ) : error ? (
        <div className="card p-6 text-sm text-red-600">
          {error}
          <button
            type="button"
            className="btn-secondary mt-3 block"
            onClick={reload}
          >
            {t("common.retry")}
          </button>
        </div>
      ) : visible.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={BellRing}
            title={t("recalls.empty")}
            hint={t("recalls.emptyHint")}
          />
        </div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[840px] border-collapse">
            <thead>
              <tr className="border-b border-gray-200">
                <th className="th">{t("table.patient")}</th>
                <th className="th">{t("table.finding")}</th>
                <th className="th">{t("recalls.due")}</th>
                <th className="th">{t("recalls.interval")}</th>
                <th className="th">{t("common.status")}</th>
                <th className="th text-end">{t("recalls.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <RecallRow key={r.id} recall={r} onUpdate={update} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

/** The ROI number the clinic owner buys the product for. */
function RevenueHero({
  amount,
  booked,
}: {
  amount: number;
  booked: number;
}) {
  const { lang, t } = useI18n();
  return (
    <div className="card relative overflow-hidden bg-gradient-to-br from-teal-600 to-teal-700 p-6 text-white">
      <div className="flex items-center gap-2 text-teal-50">
        <DollarSign className="h-4 w-4" />
        <p className="text-sm font-medium">{t("recalls.stats.revenue")}</p>
      </div>
      <p className="mt-3 text-4xl font-semibold tracking-tight tabular-nums">
        {fmtUsd(amount, lang)}
      </p>
      <p className="mt-2 text-sm leading-relaxed text-teal-50">
        {t("recalls.stats.revenueHint", {
          n: fmtNumber(booked, lang),
        })}
      </p>
      <Link
        href="/settings"
        className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-teal-100 underline decoration-teal-300 underline-offset-2 hover:text-white"
      >
        {t("recalls.stats.revenueBasis")}
        <ChevronRight className="h-3 w-3 rtl:rotate-180" />
      </Link>
    </div>
  );
}

// ---------------------------------------------------------------------------

function RecallRow({
  recall,
  onUpdate,
}: {
  recall: Recall;
  onUpdate: (
    recall: Recall,
    status: RecallStatus,
    channel?: RecallChannel
  ) => Promise<void>;
}) {
  const { lang, t } = useI18n();
  const labelText = useLabelText();
  const [menuOpen, setMenuOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  const run = async (status: RecallStatus, channel?: RecallChannel) => {
    setBusy(true);
    setMenuOpen(false);
    try {
      await onUpdate(recall, status, channel);
    } finally {
      setBusy(false);
    }
  };

  const clinicName = getUser()?.clinic?.name ?? t("app.name");
  const waHref = waLink(
    recall.patient_phone,
    t("recalls.waMessage", {
      patient: recall.patient_name,
      clinic: clinicName,
      date: fmtDate(recall.due_date, lang),
    })
  );

  /** WhatsApp shortcut: open the chat and log the contact in one gesture. */
  const sendWhatsApp = () => {
    if (!waHref) return;
    window.open(waHref, "_blank", "noopener");
    if (recall.status === "due" || recall.status === "overdue") {
      void run("contacted", "whatsapp");
    }
  };

  const days = daysUntil(recall.due_date);
  const overdue = recall.status === "overdue";
  const ChannelIcon = recall.channel ? CHANNEL_ICONS[recall.channel] : null;
  const settled = recall.status === "booked" || recall.status === "completed";

  return (
    <tr
      className={clsx(
        "border-b border-gray-100 last:border-0",
        overdue && "bg-red-50/40"
      )}
    >
      <td className="td font-medium text-gray-900">
        {recall.patient_id ? (
          <Link
            href={`/patients/${recall.patient_id}`}
            className="hover:text-teal-700 hover:underline"
          >
            {recall.patient_name}
          </Link>
        ) : (
          recall.patient_name
        )}
        {recall.patient_phone && (
          <span
            dir="ltr"
            className="mt-0.5 flex items-center gap-1 text-xs font-normal text-gray-400"
          >
            <Phone className="h-3 w-3" />
            {recall.patient_phone}
          </span>
        )}
      </td>

      <td className="td text-gray-600">
        {recall.analysis_id ? (
          <Link
            href={`/analyses/${recall.analysis_id}`}
            className="hover:text-teal-700 hover:underline"
          >
            {labelText(recall.finding)}
          </Link>
        ) : (
          labelText(recall.finding)
        )}
      </td>

      <td className="td whitespace-nowrap">
        <span className={clsx(overdue ? "font-medium text-red-700" : "text-gray-700")}>
          {fmtDate(recall.due_date, lang)}
        </span>
        {days !== null && (
          <span className="mt-0.5 block text-xs text-gray-400">
            {fmtRelativeDays(recall.due_date, lang)}
          </span>
        )}
      </td>

      <td className="td whitespace-nowrap text-gray-600">
        {!recall.interval_months
          ? "—"
          : recall.interval_months < 1
            ? t("followup.weeks", {
                n: fmtNumber(intervalWeeks(recall.interval_months), lang),
              })
            : t("followup.months", {
                n: fmtNumber(recall.interval_months, lang),
              })}
      </td>

      <td className="td">
        <span className="flex flex-wrap items-center gap-1.5">
          <span
            className={clsx(
              "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium",
              recallStatusColor(recall.status)
            )}
          >
            {overdue && <AlertTriangle className="h-3 w-3" />}
            {t(`recalls.status.${recall.status}`)}
          </span>
          {ChannelIcon && (
            <span
              className="inline-flex items-center gap-1 text-xs text-gray-400"
              title={t(`recalls.channel.${recall.channel}`)}
            >
              <ChannelIcon className="h-3 w-3 rtl:-scale-x-100" />
              {t(`recalls.channel.${recall.channel}`)}
            </span>
          )}
        </span>
      </td>

      <td className="td">
        <div className="flex items-center justify-end gap-1.5">
          {busy && <Spinner size={14} />}

          {waHref && (
            <button
              type="button"
              onClick={sendWhatsApp}
              disabled={busy}
              title={t("recalls.waShortcut")}
              aria-label={t("recalls.waShortcut")}
              className="rounded-md p-1.5 text-[#25D366] hover:bg-emerald-50 disabled:opacity-50"
            >
              <MessageCircle className="h-4 w-4" />
            </button>
          )}

          {!settled && (
            <div className="relative" ref={menuRef}>
              <button
                type="button"
                onClick={() => setMenuOpen((v) => !v)}
                disabled={busy}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                className="btn-secondary px-2.5 py-1.5 text-xs"
              >
                <PhoneCall className="h-3.5 w-3.5" />
                {t("recalls.markContacted")}
              </button>
              {menuOpen && (
                <div
                  role="menu"
                  className="card absolute end-0 top-full z-30 mt-1 w-44 p-1"
                >
                  <p className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">
                    {t("recalls.channel")}
                  </p>
                  {RECALL_CHANNELS.map((c) => {
                    const Icon = CHANNEL_ICONS[c];
                    return (
                      <button
                        key={c}
                        type="button"
                        role="menuitem"
                        onClick={() => void run("contacted", c)}
                        className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-start text-sm text-gray-700 hover:bg-gray-50"
                      >
                        <Icon className="h-4 w-4 text-gray-400 rtl:-scale-x-100" />
                        {t(`recalls.channel.${c}`)}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {recall.status !== "booked" && recall.status !== "completed" && (
            <button
              type="button"
              onClick={() => void run("booked")}
              disabled={busy}
              className="btn-primary px-2.5 py-1.5 text-xs"
            >
              <Check className="h-3.5 w-3.5" />
              {t("recalls.markBooked")}
            </button>
          )}
        </div>
      </td>
    </tr>
  );
}
