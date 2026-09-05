"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import clsx from "clsx";
import {
  ArrowLeft,
  CircleCheck,
  CircleX,
  Flag,
  ImageIcon,
  RefreshCw,
  Stethoscope,
  TriangleAlert,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useI18n, useLabelText } from "@/lib/i18n";
import { fullName } from "@/lib/normalize";
import { fmtDateTime, fmtPercent } from "@/lib/format";
import {
  buildModeFrom,
  COUNCIL_PERSONAS,
  type Analysis,
  type ModelLicensing,
} from "@/lib/types";
import AgreementMeter from "@/components/AgreementMeter";
import DemoModeBanner from "@/components/DemoModeBanner";
import FollowUpBlock from "@/components/FollowUpBlock";
import ImageViewer from "@/components/ImageViewer";
import ModelCard from "@/components/ModelCard";
import ReportActions from "@/components/ReportActions";
import ReviewPanel from "@/components/ReviewPanel";
import Spinner from "@/components/Spinner";
import VerdictBadge from "@/components/VerdictBadge";
import { CardSkeleton } from "@/components/Skeleton";

const POLL_MS = 2000;

export default function AnalysisDetailPage() {
  const { lang, t } = useI18n();
  const labelText = useLabelText();
  const router = useRouter();
  const params = useParams<{ id: string }>();
  const analysisId = params?.id ?? "";

  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mySeq = ++seq.current;
    try {
      const data = await api.get<Analysis>(`/analyses/${analysisId}`);
      if (mySeq === seq.current) {
        setAnalysis(data);
        setError(null);
      }
    } catch (err) {
      if (mySeq === seq.current) {
        setError(err instanceof ApiError ? err.detail : t("common.error"));
      }
    }
  }, [analysisId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const inProgress =
    analysis?.status === "queued" || analysis?.status === "running";

  useEffect(() => {
    if (!inProgress) return;
    const handle = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(handle);
  }, [inProgress, load]);

  const retry = async () => {
    if (!analysis) return;
    setRetrying(true);
    try {
      const res = await api.post<{ analysis_id: string }>(
        `/studies/${analysis.study_id}/analyze`
      );
      if (res.analysis_id && res.analysis_id !== analysis.id) {
        router.replace(`/analyses/${res.analysis_id}`);
      } else {
        await load();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setRetrying(false);
    }
  };

  if (error && !analysis) {
    return (
      <div className="card p-6 text-sm text-red-600">
        {error}
        <button type="button" className="btn-secondary mt-3 block" onClick={load}>
          {t("common.retry")}
        </button>
      </div>
    );
  }

  if (!analysis) {
    return (
      <div className="space-y-6">
        <CardSkeleton rows={2} />
        <CardSkeleton rows={5} />
      </div>
    );
  }

  const consensus = analysis.consensus;
  const models = analysis.models ?? [];
  const quality = analysis.quality;
  const abstained = consensus?.verdict === "abstain";

  const licensing = analysis.models_licensing ?? null;
  const buildMode = buildModeFrom(analysis.stub_mode, models, licensing);
  /** Licence row for one council member, matched on model_id then name. */
  const licenceFor = (modelId: string, displayName: string): ModelLicensing | null =>
    licensing?.find(
      (l) => l.model_id === modelId || l.display_name === displayName
    ) ?? null;

  const bannerTone = abstained
    ? "border-gray-200 bg-gray-50"
    : consensus?.urgency === "urgent"
      ? "border-red-200 bg-red-50"
      : consensus?.urgency === "soon"
        ? "border-amber-200 bg-amber-50"
        : "border-emerald-200 bg-emerald-50";

  return (
    <div className="space-y-6">
      <DemoModeBanner mode={buildMode} licensing={licensing} />

      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
            {t("analysis.title")} — {fullName(analysis.patient)}
          </h1>
          <p className="mt-1 text-sm text-gray-500">
            {[
              analysis.modality?.toUpperCase(),
              analysis.eye,
              fmtDateTime(analysis.created_at, lang),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {analysis.patient && (
            <Link
              href={`/patients/${analysis.patient.id}`}
              className="btn-secondary"
            >
              <ArrowLeft className="h-4 w-4 rtl:rotate-180" />
              {t("analysis.backToPatient")}
            </Link>
          )}
        </div>
      </div>

      {/* In progress — council in session */}
      {inProgress && (
        <div className="card flex flex-col items-center gap-6 px-6 py-14 text-center">
          <div className="flex items-center gap-6">
            {COUNCIL_PERSONAS.map((p, i) => (
              <div key={p.match} className="flex flex-col items-center gap-2">
                <span
                  className={clsx(
                    "flex h-16 w-16 animate-pulse items-center justify-center rounded-full text-lg font-bold",
                    p.avatarClass
                  )}
                  style={{ animationDelay: `${i * 300}ms` }}
                >
                  {p.name
                    .split(/[\s\-_]+/)
                    .slice(0, 2)
                    .map((w) => w[0])
                    .join("")
                    .toUpperCase()}
                </span>
                <span className="text-xs font-medium text-gray-600">
                  {p.name}
                </span>
                <span className="text-[10px] text-gray-400">{p.persona}</span>
              </div>
            ))}
          </div>
          <div>
            <p className="flex items-center justify-center gap-2 text-lg font-semibold text-gray-900">
              <Stethoscope className="h-5 w-5 text-teal-600" />
              {t("analysis.council")}
            </p>
            <p className="mt-1 text-sm text-gray-500">
              {t("analysis.councilHint")}
            </p>
          </div>
          <Spinner size={22} />
        </div>
      )}

      {/* Failed */}
      {analysis.status === "failed" && (
        <div className="card flex flex-col items-center gap-4 px-6 py-12 text-center">
          <span className="flex h-14 w-14 items-center justify-center rounded-full bg-red-50 text-red-500">
            <CircleX className="h-7 w-7" />
          </span>
          <div>
            <p className="text-lg font-semibold text-gray-900">
              {t("analysis.failed")}
            </p>
            {analysis.error && (
              <p className="mt-1 max-w-md text-sm text-gray-500">
                {analysis.error}
              </p>
            )}
          </div>
          <button
            type="button"
            className="btn-primary"
            onClick={retry}
            disabled={retrying}
          >
            {retrying ? (
              <Spinner size={16} className="text-white" />
            ) : (
              <RefreshCw className="h-4 w-4" />
            )}
            {t("analysis.retry")}
          </button>
        </div>
      )}

      {/* Done */}
      {analysis.status === "done" && (
        <>
          {/* Verdict banner */}
          {consensus && (
            <div
              className={clsx(
                "card flex flex-wrap items-center gap-6 border p-6",
                bannerTone
              )}
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-3">
                  <h2 className="text-xl font-semibold tracking-tight text-gray-900">
                    {labelText(consensus.top_label)}
                  </h2>
                  <VerdictBadge verdict={consensus.verdict} large />
                  <span
                    className={clsx(
                      "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-medium",
                      consensus.referable
                        ? "border-red-200 bg-white text-red-700"
                        : "border-emerald-200 bg-white text-emerald-700"
                    )}
                  >
                    <Flag className="h-3.5 w-3.5" />
                    {consensus.referable
                      ? t("analysis.referable")
                      : t("analysis.notReferable")}
                  </span>
                </div>
                {abstained && (
                  <p className="mt-2 text-sm text-gray-600">
                    {t("analysis.abstained")}
                  </p>
                )}
                {consensus.recommendation && (
                  <p className="mt-3 text-sm text-gray-700">
                    <span className="font-medium">
                      {t("analysis.recommendation")}:
                    </span>{" "}
                    {consensus.recommendation}
                  </p>
                )}
              </div>
              <AgreementMeter score={consensus.agreement_score} />
            </div>
          )}

          {/* Quality panel */}
          {quality && (
            <div
              className={clsx(
                "card flex flex-wrap items-center gap-x-8 gap-y-3 p-5",
                !quality.gradeable && "border-amber-300 bg-amber-50"
              )}
            >
              <div className="flex items-center gap-2">
                {quality.gradeable ? (
                  <CircleCheck className="h-5 w-5 text-emerald-500" />
                ) : (
                  <TriangleAlert className="h-5 w-5 text-amber-500" />
                )}
                <span className="text-sm font-semibold text-gray-900">
                  {t("analysis.quality")}:
                </span>
                <span className="text-sm text-gray-600">
                  {quality.gradeable
                    ? t("analysis.quality.gradeable")
                    : t("analysis.quality.ungradeable")}
                </span>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-sm text-gray-500">
                  {t("analysis.quality.score")}
                </span>
                <div className="h-2 w-32 overflow-hidden rounded-full bg-gray-200">
                  <div
                    className={clsx(
                      "h-full rounded-full",
                      quality.gradeable ? "bg-emerald-500" : "bg-amber-500"
                    )}
                    style={{
                      width: fmtPercent(quality.score),
                    }}
                  />
                </div>
                <span className="text-sm font-medium tabular-nums text-gray-700">
                  {fmtPercent(quality.score)}
                </span>
              </div>
              {quality.issues && quality.issues.length > 0 ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm text-gray-500">
                    {t("analysis.quality.issues")}:
                  </span>
                  {quality.issues.map((issue) => (
                    <span
                      key={issue}
                      className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs text-amber-700"
                    >
                      {issue}
                    </span>
                  ))}
                </div>
              ) : (
                <span className="text-sm text-gray-400">
                  {t("analysis.quality.ok")}
                </span>
              )}
            </div>
          )}

          {/* Follow-up recall — the interval this finding earns */}
          <FollowUpBlock analysis={analysis} />

          {/* Image viewer + review/report side by side */}
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <div className="xl:col-span-2">
              {analysis.image_urls?.length > 0 ? (
                <ImageViewer imageUrls={analysis.image_urls} models={models} />
              ) : (
                <div className="card flex items-center justify-center p-12 text-gray-400">
                  <ImageIcon className="me-2 h-5 w-5" />
                  {t("analysis.image")} —
                </div>
              )}
            </div>
            <div className="space-y-6">
              <ReviewPanel analysis={analysis} onUpdated={() => void load()} />
              <ReportActions analysis={analysis} />
            </div>
          </div>

          {/* Council members */}
          {models.length > 0 && (
            <div className="space-y-3">
              <h2 className="text-lg font-semibold text-gray-900">
                {t("analysis.models")}
              </h2>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                {models.map((m, i) => (
                  <ModelCard
                    key={m.model_id}
                    result={m}
                    index={i}
                    licensing={licenceFor(m.model_id, m.display_name)}
                  />
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
