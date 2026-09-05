"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  CalendarDays,
  FolderOpen,
  Phone,
  ScanEye,
  User,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useI18n, useLabelText } from "@/lib/i18n";
import { useFetch } from "@/lib/useFetch";
import { fullName, normalizeTimeline } from "@/lib/normalize";
import { ageFromDob, fmtDate, fmtDateTime } from "@/lib/format";
import type { Patient } from "@/lib/types";
import UrgencyBadge from "@/components/UrgencyBadge";
import { ReviewBadge, StatusBadge } from "@/components/StatusBadge";
import EmptyState from "@/components/EmptyState";
import Spinner from "@/components/Spinner";
import { CardSkeleton } from "@/components/Skeleton";

export default function PatientDetailPage() {
  const { lang, t } = useI18n();
  const labelText = useLabelText();
  const params = useParams<{ id: string }>();
  const patientId = params?.id ?? "";

  const {
    data: patient,
    loading: loadingPatient,
    error: patientError,
  } = useFetch<Patient>(
    () => api.get<Patient>(`/patients/${patientId}`),
    [patientId]
  );

  const { data: timelineData, loading: loadingTimeline } = useFetch<unknown>(
    () => api.get(`/patients/${patientId}/timeline`),
    [patientId]
  );

  const [notes, setNotes] = useState("");
  const [notesDirty, setNotesDirty] = useState(false);
  const [savingNotes, setSavingNotes] = useState(false);
  const [notesError, setNotesError] = useState<string | null>(null);
  const [notesSaved, setNotesSaved] = useState(false);

  useEffect(() => {
    if (patient && !notesDirty) setNotes(patient.notes ?? "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patient]);

  const saveNotes = async () => {
    if (!patient) return;
    setSavingNotes(true);
    setNotesError(null);
    setNotesSaved(false);
    try {
      await api.put(`/patients/${patient.id}`, {
        first_name: patient.first_name,
        last_name: patient.last_name,
        dob: patient.dob ?? null,
        sex: patient.sex ?? null,
        phone: patient.phone ?? null,
        diabetic: patient.diabetic ?? false,
        notes,
      });
      setNotesDirty(false);
      setNotesSaved(true);
    } catch (err) {
      setNotesError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setSavingNotes(false);
    }
  };

  if (loadingPatient) {
    return (
      <div className="space-y-6">
        <CardSkeleton rows={4} />
        <CardSkeleton rows={4} />
      </div>
    );
  }

  if (patientError || !patient) {
    return (
      <div className="card p-6 text-sm text-red-600">
        {patientError ?? t("common.error")}
      </div>
    );
  }

  const age = ageFromDob(patient.dob);
  const studies = normalizeTimeline(timelineData);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="flex h-12 w-12 items-center justify-center rounded-full bg-teal-100 text-teal-700">
            <User className="h-6 w-6" />
          </span>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
              {fullName(patient)}
            </h1>
            <p className="text-sm text-gray-500">
              {[
                age !== null ? t("patients.age", { age }) : null,
                patient.sex &&
                ["male", "female", "other"].includes(patient.sex)
                  ? t(`patients.sex.${patient.sex}`)
                  : patient.sex,
                patient.diabetic ? t("patients.diabetic") : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        </div>
        <Link
          href={`/screening?patient=${encodeURIComponent(patient.id)}`}
          className="btn-primary"
        >
          <ScanEye className="h-4 w-4" />
          {t("patient.newScreening")}
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Demographics + notes */}
        <div className="space-y-6 lg:col-span-1">
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-gray-900">
              {t("patient.demographics")}
            </h2>
            <dl className="mt-3 space-y-2.5 text-sm">
              <div className="flex items-center gap-2 text-gray-600">
                <CalendarDays className="h-4 w-4 shrink-0 text-gray-400" />
                <dt className="text-gray-500">{t("patients.dob")}:</dt>
                <dd>{fmtDate(patient.dob, lang)}</dd>
              </div>
              <div className="flex items-center gap-2 text-gray-600">
                <Phone className="h-4 w-4 shrink-0 text-gray-400" />
                <dt className="text-gray-500">{t("common.phone")}:</dt>
                <dd dir="ltr">{patient.phone ?? "—"}</dd>
              </div>
            </dl>
          </div>

          <div className="card p-5">
            <h2 className="text-sm font-semibold text-gray-900">
              {t("common.notes")}
            </h2>
            <textarea
              className="input mt-3 min-h-[110px]"
              placeholder={t("patient.notesPlaceholder")}
              value={notes}
              onChange={(e) => {
                setNotes(e.target.value);
                setNotesDirty(true);
                setNotesSaved(false);
              }}
            />
            {notesError && (
              <p className="mt-2 text-sm text-red-600">{notesError}</p>
            )}
            <div className="mt-3 flex items-center gap-3">
              <button
                type="button"
                className="btn-secondary"
                onClick={saveNotes}
                disabled={savingNotes || !notesDirty}
              >
                {savingNotes && <Spinner size={14} />}
                {savingNotes ? t("common.saving") : t("common.save")}
              </button>
              {notesSaved && (
                <span className="text-sm text-emerald-600">
                  {t("common.saved")}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Timeline */}
        <div className="lg:col-span-2">
          <h2 className="mb-3 text-lg font-semibold text-gray-900">
            {t("patient.timeline")}
          </h2>
          {loadingTimeline ? (
            <CardSkeleton rows={4} />
          ) : studies.length === 0 ? (
            <div className="card">
              <EmptyState
                icon={FolderOpen}
                title={t("patient.noStudies")}
                action={
                  <Link
                    href={`/screening?patient=${encodeURIComponent(patient.id)}`}
                    className="btn-primary"
                  >
                    <ScanEye className="h-4 w-4" />
                    {t("patient.newScreening")}
                  </Link>
                }
              />
            </div>
          ) : (
            <ol className="space-y-4">
              {studies.map((study, idx) => (
                <li key={study.id || `study-${idx}`} className="card p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-sm font-medium text-gray-900">
                      <span className="rounded-md bg-gray-100 px-2 py-0.5 text-xs font-semibold uppercase text-gray-600">
                        {study.modality}
                      </span>
                      <span className="rounded-md bg-gray-100 px-2 py-0.5 text-xs font-semibold text-gray-600">
                        {study.eye}
                      </span>
                      {study.image_count !== null && (
                        <span className="text-xs text-gray-400">
                          {t("patient.images", { n: study.image_count })}
                        </span>
                      )}
                    </div>
                    <span className="text-xs text-gray-400">
                      {fmtDateTime(study.created_at, lang)}
                    </span>
                  </div>

                  {study.notes && (
                    <p className="mt-2 text-sm text-gray-500">{study.notes}</p>
                  )}

                  {study.analyses.length > 0 && (
                    <ul className="mt-3 divide-y divide-gray-100 border-t border-gray-100">
                      {study.analyses.map((a) => (
                        <li key={a.id}>
                          <Link
                            href={`/analyses/${a.id}`}
                            className="flex flex-wrap items-center gap-3 py-2.5 hover:bg-gray-50"
                          >
                            <StatusBadge status={a.status} />
                            <span className="text-sm font-medium text-gray-800">
                              {a.top_label ? labelText(a.top_label) : "—"}
                            </span>
                            <UrgencyBadge urgency={a.urgency} />
                            <ReviewBadge status={a.review_status} />
                            <span className="ms-auto text-xs text-gray-400">
                              {fmtDateTime(a.created_at, lang)}
                            </span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}
