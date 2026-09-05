"use client";

import {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
} from "react";
import { useRouter, useSearchParams } from "next/navigation";
import clsx from "clsx";
import {
  Check,
  ImagePlus,
  Plus,
  ScanEye,
  Search,
  Trash2,
  User,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { fullName, listFrom } from "@/lib/normalize";
import { fmtBytes, fmtDate } from "@/lib/format";
import type { Eye, Modality, Patient, Study } from "@/lib/types";
import PatientFormModal from "@/components/PatientFormModal";
import Spinner from "@/components/Spinner";

const MAX_SIZE = 50 * 1024 * 1024;
const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/tiff"];
const ACCEPTED_EXT = /\.(jpe?g|png|tiff?)$/i;

interface Picked {
  file: File;
  previewUrl: string;
}

export default function ScreeningPage() {
  return (
    <Suspense
      fallback={
        <div className="flex justify-center py-16">
          <Spinner size={28} />
        </div>
      }
    >
      <ScreeningWizard />
    </Suspense>
  );
}

function ScreeningWizard() {
  const { lang, t } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const prefillId = searchParams.get("patient");

  const [step, setStep] = useState(1);
  const [patient, setPatient] = useState<Patient | null>(null);
  const [modality, setModality] = useState<Modality>("fundus");
  const [eye, setEye] = useState<Eye>("OU");
  const [notes, setNotes] = useState("");
  const [files, setFiles] = useState<Picked[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);

  // Step 1: patient search
  const [q, setQ] = useState("");
  const [candidates, setCandidates] = useState<Patient[]>([]);
  const [searching, setSearching] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);

  // Submission
  const [submitting, setSubmitting] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const filesRef = useRef<Picked[]>([]);
  filesRef.current = files;

  // Prefill patient from ?patient=<id>
  useEffect(() => {
    if (!prefillId) return;
    let cancelled = false;
    api
      .get<Patient>(`/patients/${prefillId}`)
      .then((p) => {
        if (!cancelled) {
          setPatient(p);
          setStep(2);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [prefillId]);

  // Debounced patient search
  useEffect(() => {
    let cancelled = false;
    setSearching(true);
    const handle = window.setTimeout(() => {
      api
        .get<unknown>("/patients", q.trim() ? { q: q.trim() } : undefined)
        .then((data) => {
          if (cancelled) return;
          const all = listFrom(data) as Patient[];
          const query = q.trim().toLowerCase();
          const filtered = query
            ? all.filter((p) =>
                [p.first_name, p.last_name, p.phone]
                  .filter(Boolean)
                  .join(" ")
                  .toLowerCase()
                  .includes(query)
              )
            : all;
          setCandidates(filtered.slice(0, 8));
          setSearching(false);
        })
        .catch(() => {
          if (!cancelled) {
            setCandidates([]);
            setSearching(false);
          }
        });
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [q]);

  // Revoke preview object URLs on unmount
  useEffect(() => {
    return () => {
      for (const f of filesRef.current) URL.revokeObjectURL(f.previewUrl);
    };
  }, []);

  const addFiles = useCallback(
    (incoming: FileList | File[]) => {
      setFileError(null);
      const next: Picked[] = [];
      for (const file of Array.from(incoming)) {
        const okType =
          ACCEPTED_TYPES.includes(file.type) || ACCEPTED_EXT.test(file.name);
        if (!okType) {
          setFileError(t("screening.badType", { name: file.name }));
          continue;
        }
        if (file.size > MAX_SIZE) {
          setFileError(t("screening.tooLarge", { name: file.name }));
          continue;
        }
        next.push({ file, previewUrl: URL.createObjectURL(file) });
      }
      if (next.length > 0) setFiles((prev) => [...prev, ...next]);
    },
    [t]
  );

  const removeFile = (index: number) => {
    setFiles((prev) => {
      const removed = prev[index];
      if (removed) URL.revokeObjectURL(removed.previewUrl);
      return prev.filter((_, i) => i !== index);
    });
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (e.dataTransfer.files.length > 0) addFiles(e.dataTransfer.files);
  };

  const canNext = useMemo(() => {
    if (step === 1) return patient !== null;
    if (step === 2) return files.length > 0;
    return true;
  }, [step, patient, files.length]);

  const submit = async () => {
    if (!patient || files.length === 0) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      setProgress(t("screening.creatingStudy"));
      const study = await api.post<Study & { study_id?: string }>("/studies", {
        patient_id: patient.id,
        modality,
        eye,
        notes: notes.trim() || undefined,
      });
      const studyId = study.id ?? study.study_id;

      for (let i = 0; i < files.length; i++) {
        setProgress(t("screening.uploading", { i: i + 1, n: files.length }));
        await api.upload(`/studies/${studyId}/images`, files[i].file);
      }

      setProgress(t("screening.requesting"));
      const res = await api.post<{ analysis_id: string }>(
        `/studies/${studyId}/analyze`
      );
      router.push(`/analyses/${res.analysis_id}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 402) {
        setSubmitError(t("screening.noCredits"));
      } else {
        setSubmitError(err instanceof ApiError ? err.detail : t("common.error"));
      }
      setSubmitting(false);
      setProgress(null);
    }
  };

  const steps = [
    t("screening.step1"),
    t("screening.step2"),
    t("screening.step3"),
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
        {t("screening.title")}
      </h1>

      {/* Step indicator */}
      <ol className="flex items-center gap-2">
        {steps.map((label, i) => {
          const num = i + 1;
          const state =
            num < step ? "done" : num === step ? "current" : "todo";
          return (
            <li key={label} className="flex flex-1 items-center gap-2">
              <span
                className={clsx(
                  "flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
                  state === "done" && "bg-teal-600 text-white",
                  state === "current" &&
                    "bg-teal-50 text-teal-700 ring-2 ring-teal-500",
                  state === "todo" && "bg-gray-100 text-gray-400"
                )}
              >
                {state === "done" ? <Check className="h-4 w-4" /> : num}
              </span>
              <span
                className={clsx(
                  "text-sm",
                  state === "current"
                    ? "font-medium text-gray-900"
                    : "text-gray-400"
                )}
              >
                {label}
              </span>
              {i < steps.length - 1 && (
                <span className="mx-1 h-px flex-1 bg-gray-200" />
              )}
            </li>
          );
        })}
      </ol>

      {/* Step 1 — patient */}
      {step === 1 && (
        <div className="card space-y-4 p-6">
          <div>
            <h2 className="text-base font-semibold text-gray-900">
              {t("screening.selectPatient")}
            </h2>
            <p className="text-sm text-gray-500">
              {t("screening.searchOrCreate")}
            </p>
          </div>

          {patient ? (
            <div className="flex items-center justify-between rounded-lg border border-teal-200 bg-teal-50 px-4 py-3">
              <div className="flex items-center gap-3">
                <User className="h-5 w-5 text-teal-600" />
                <div>
                  <p className="text-sm font-medium text-gray-900">
                    {fullName(patient)}
                  </p>
                  <p className="text-xs text-gray-500">
                    {fmtDate(patient.dob, lang)}
                  </p>
                </div>
              </div>
              <button
                type="button"
                className="text-sm font-medium text-teal-700 hover:underline"
                onClick={() => setPatient(null)}
              >
                {t("screening.change")}
              </button>
            </div>
          ) : (
            <>
              <div className="relative">
                <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
                <input
                  className="input ps-9"
                  placeholder={t("patients.searchPlaceholder")}
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </div>
              <div className="max-h-64 divide-y divide-gray-100 overflow-y-auto rounded-lg border border-gray-200">
                {searching ? (
                  <div className="flex justify-center p-4">
                    <Spinner size={18} />
                  </div>
                ) : candidates.length === 0 ? (
                  <p className="p-4 text-sm text-gray-400">
                    {t("patients.empty")}
                  </p>
                ) : (
                  candidates.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setPatient(p)}
                      className="flex w-full items-center justify-between px-4 py-2.5 text-start hover:bg-gray-50"
                    >
                      <span className="text-sm font-medium text-gray-800">
                        {fullName(p)}
                      </span>
                      <span className="text-xs text-gray-400">
                        {fmtDate(p.dob, lang)}
                      </span>
                    </button>
                  ))
                )}
              </div>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setModalOpen(true)}
              >
                <Plus className="h-4 w-4" />
                {t("patients.new")}
              </button>
            </>
          )}
        </div>
      )}

      {/* Step 2 — modality / eye / images */}
      {step === 2 && (
        <div className="card space-y-5 p-6">
          <div>
            <p className="label">{t("screening.modality")}</p>
            <div className="grid grid-cols-2 gap-3">
              {(["fundus", "oct"] as Modality[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setModality(m)}
                  className={clsx(
                    "rounded-lg border px-4 py-3 text-sm font-medium",
                    modality === m
                      ? "border-teal-500 bg-teal-50 text-teal-700"
                      : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
                  )}
                >
                  {t(`screening.modality.${m}`)}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p className="label">{t("screening.eye")}</p>
            <div className="grid grid-cols-3 gap-3">
              {(["OD", "OS", "OU"] as Eye[]).map((e) => (
                <button
                  key={e}
                  type="button"
                  onClick={() => setEye(e)}
                  className={clsx(
                    "rounded-lg border px-4 py-2.5 text-sm font-medium",
                    eye === e
                      ? "border-teal-500 bg-teal-50 text-teal-700"
                      : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
                  )}
                >
                  {t(`screening.eye.${e}`)}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p className="label">{t("screening.images")}</p>
            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={onDrop}
              className="flex flex-col items-center gap-2 rounded-xl border-2 border-dashed border-gray-300 bg-gray-50/60 px-6 py-8 text-center"
            >
              <ImagePlus className="h-8 w-8 text-gray-400" />
              <p className="text-sm text-gray-600">
                {t("screening.dropHint")}{" "}
                <label className="cursor-pointer font-medium text-teal-600 hover:text-teal-700">
                  {t("screening.browse")}
                  <input
                    type="file"
                    multiple
                    accept=".jpg,.jpeg,.png,.tif,.tiff,image/jpeg,image/png,image/tiff"
                    className="sr-only"
                    onChange={(e) => {
                      if (e.target.files) addFiles(e.target.files);
                      e.target.value = "";
                    }}
                  />
                </label>
              </p>
              <p className="text-xs text-gray-400">{t("screening.formats")}</p>
            </div>
            {fileError && (
              <p className="mt-2 text-sm text-red-600">{fileError}</p>
            )}

            {files.length > 0 && (
              <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
                {files.map((f, i) => (
                  <li
                    key={`${f.file.name}-${i}`}
                    className="group relative overflow-hidden rounded-lg border border-gray-200"
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={f.previewUrl}
                      alt={f.file.name}
                      className="h-28 w-full bg-gray-950 object-cover"
                    />
                    <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                      <span className="truncate text-xs text-gray-500">
                        {f.file.name}
                      </span>
                      <span className="shrink-0 text-[10px] text-gray-400">
                        {fmtBytes(f.file.size)}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeFile(i)}
                      className="absolute end-1.5 top-1.5 rounded-md bg-white/90 p-1 text-gray-500 shadow-sm hover:text-red-600"
                      aria-label={t("common.remove")}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <label className="label" htmlFor="study-notes">
              {t("common.notes")}{" "}
              <span className="font-normal text-gray-400">
                ({t("common.optional")})
              </span>
            </label>
            <textarea
              id="study-notes"
              className="input min-h-[60px]"
              placeholder={t("screening.notesPlaceholder")}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
        </div>
      )}

      {/* Step 3 — review & submit */}
      {step === 3 && patient && (
        <div className="card space-y-4 p-6">
          <h2 className="text-base font-semibold text-gray-900">
            {t("screening.review")}
          </h2>
          <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div className="rounded-lg bg-gray-50 p-3">
              <dt className="text-xs uppercase tracking-wide text-gray-400">
                {t("table.patient")}
              </dt>
              <dd className="mt-0.5 font-medium text-gray-900">
                {fullName(patient)}
              </dd>
            </div>
            <div className="rounded-lg bg-gray-50 p-3">
              <dt className="text-xs uppercase tracking-wide text-gray-400">
                {t("screening.modality")} / {t("screening.eye")}
              </dt>
              <dd className="mt-0.5 font-medium text-gray-900">
                {t(`screening.modality.${modality}`)} · {eye}
              </dd>
            </div>
          </dl>

          <div className="grid grid-cols-3 gap-3 sm:grid-cols-5">
            {files.map((f, i) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                key={`${f.file.name}-${i}`}
                src={f.previewUrl}
                alt={f.file.name}
                className="h-20 w-full rounded-lg border border-gray-200 bg-gray-950 object-cover"
              />
            ))}
          </div>

          {notes.trim() && (
            <p className="rounded-lg bg-gray-50 p-3 text-sm text-gray-600">
              {notes}
            </p>
          )}

          {submitError && (
            <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">
              {submitError}
            </p>
          )}
          {progress && (
            <p className="flex items-center gap-2 text-sm text-teal-700">
              <Spinner size={16} />
              {progress}
            </p>
          )}
        </div>
      )}

      {/* Wizard footer */}
      <div className="flex items-center justify-between">
        <button
          type="button"
          className="btn-secondary"
          disabled={step === 1 || submitting}
          onClick={() => setStep((s) => Math.max(1, s - 1))}
        >
          {t("common.back")}
        </button>
        {step < 3 ? (
          <button
            type="button"
            className="btn-primary"
            disabled={!canNext}
            onClick={() => {
              if (step === 2 && files.length === 0) {
                setFileError(t("screening.noImages"));
                return;
              }
              setStep((s) => Math.min(3, s + 1));
            }}
          >
            {t("common.next")}
          </button>
        ) : (
          <button
            type="button"
            className="btn-primary"
            disabled={submitting}
            onClick={submit}
          >
            {submitting ? (
              <Spinner size={16} className="text-white" />
            ) : (
              <ScanEye className="h-4 w-4" />
            )}
            {t("screening.start")}
          </button>
        )}
      </div>

      <PatientFormModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={(p) => {
          setModalOpen(false);
          setPatient(p);
        }}
      />
    </div>
  );
}
