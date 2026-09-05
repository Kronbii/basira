"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
} from "react";
import clsx from "clsx";
import {
  Building2,
  Coins,
  FileText,
  Globe,
  ImageIcon,
  Plus,
  ShieldCheck,
  Trash2,
  Upload,
  UserPlus,
  Users,
} from "lucide-react";
import { api, ApiError, getUser, withToken } from "@/lib/api";
import { LANGS, useI18n } from "@/lib/i18n";
import { useFetch } from "@/lib/useFetch";
import { listFrom } from "@/lib/normalize";
import { fmtBytes, fmtDateTime, fmtUsd } from "@/lib/format";
import type {
  ClinicProfile,
  ClinicUpdate,
  ClinicUser,
  Ledger,
  Role,
  SessionUser,
} from "@/lib/types";
import Modal from "@/components/Modal";
import Spinner from "@/components/Spinner";
import EmptyState from "@/components/EmptyState";
import { CardSkeleton } from "@/components/Skeleton";

export default function SettingsPage() {
  const { t } = useI18n();
  const [me, setMe] = useState<SessionUser | null>(null);

  useEffect(() => {
    setMe(getUser());
  }, []);

  const isOwner = me?.role === "owner";

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
        {t("settings.title")}
      </h1>

      <ClinicSection />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <LanguageSection />
        <BillingSection />
      </div>

      <UsersSection isOwner={isOwner} />
    </div>
  );
}

// ---------------------------------------------------------------------------

const MAX_LOGO_BYTES = 2 * 1024 * 1024;
const LOGO_TYPES = ["image/png", "image/jpeg"];

/** The logo URL out of whatever shape POST /clinics/me/logo returns. */
function logoUrlFrom(res: unknown): string | null {
  if (typeof res === "string") return res || null;
  if (res && typeof res === "object") {
    const r = res as Record<string, unknown>;
    for (const key of ["logo_url", "url", "path"]) {
      if (typeof r[key] === "string" && r[key]) return r[key] as string;
    }
  }
  return null;
}

/**
 * Clinic profile + report branding + Law 81/2018 consent text, with a live
 * preview of the report header so the doctor sees what the patient will get
 * before spending a credit on a PDF.
 */
function ClinicSection() {
  const { lang, t } = useI18n();
  const { data, loading, error } = useFetch<ClinicProfile>(
    () => api.get<ClinicProfile>("/clinics/me"),
    []
  );

  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [phone, setPhone] = useState("");
  const [footer, setFooter] = useState("");
  const [logoUrl, setLogoUrl] = useState<string | null>(null);
  const [licenseNumber, setLicenseNumber] = useState("");
  const [signatureName, setSignatureName] = useState("");
  const [consultFee, setConsultFee] = useState("");
  const [consentText, setConsentText] = useState("");

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!data) return;
    setName(data.name ?? "");
    setAddress(data.address ?? "");
    setPhone(data.phone ?? "");
    setFooter(data.report_footer ?? "");
    setLogoUrl(data.logo_url ?? null);
    setLicenseNumber(data.license_number ?? "");
    setSignatureName(data.doctor_signature_name ?? "");
    setConsultFee(
      data.consult_fee_usd === null || data.consult_fee_usd === undefined
        ? ""
        : String(data.consult_fee_usd)
    );
    setConsentText(data.consent_text ?? "");
  }, [data]);

  const body = useCallback(
    (overrides: Partial<ClinicUpdate> = {}): ClinicUpdate => {
      const fee = consultFee.trim() === "" ? null : Number(consultFee);
      return {
        name: name.trim(),
        address: address.trim() || null,
        phone: phone.trim() || null,
        report_footer: footer.trim() || null,
        license_number: licenseNumber.trim() || null,
        doctor_signature_name: signatureName.trim() || null,
        consult_fee_usd:
          fee === null || Number.isNaN(fee) || fee < 0 ? null : fee,
        consent_text: consentText.trim() || null,
        ...overrides,
      };
    },
    [
      name,
      address,
      phone,
      footer,
      licenseNumber,
      signatureName,
      consultFee,
      consentText,
    ]
  );

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSaveError(null);
    setSaved(false);
    try {
      await api.put("/clinics/me", body());
      setSaved(true);
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setSaving(false);
    }
  };

  /**
   * The logo is a stored file, so it has its own endpoint —
   * `DELETE /clinics/me/logo` removes the bytes as well as the reference
   * (`PUT /clinics/me` cannot clear it). The server is still the authority on
   * whether it took: if the response comes back carrying a logo we put it back
   * and say so, because an empty slot here while reports keep printing the old
   * mark is worse than an honest error.
   */
  const removeLogo = async () => {
    const previous = logoUrl;
    setSaveError(null);
    setLogoUrl(null);
    try {
      const res = await api.del<ClinicProfile>("/clinics/me/logo");
      const kept = res?.logo_url ?? null;
      if (kept) {
        setLogoUrl(kept);
        setSaveError(t("settings.logoRemoveFailed"));
      }
    } catch (err) {
      setLogoUrl(previous);
      setSaveError(err instanceof ApiError ? err.detail : t("common.error"));
    }
  };

  if (loading) return <CardSkeleton rows={6} />;

  const feeNumber = consultFee.trim() === "" ? null : Number(consultFee);

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
      <form onSubmit={submit} className="card space-y-5 p-6 xl:col-span-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
          <Building2 className="h-4 w-4 text-teal-600" />
          {t("settings.clinic")}
        </h2>
        {error && <p className="text-sm text-red-600">{error}</p>}

        <LogoUploader
          logoUrl={logoUrl}
          onUploaded={setLogoUrl}
          onRemove={() => void removeLogo()}
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label className="label" htmlFor="clinic-name">
              {t("settings.clinicName")}
            </label>
            <input
              id="clinic-name"
              className="input"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="sm:col-span-2">
            <label className="label" htmlFor="clinic-address">
              {t("settings.address")}
            </label>
            <input
              id="clinic-address"
              className="input"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="clinic-phone">
              {t("common.phone")}
            </label>
            <input
              id="clinic-phone"
              type="tel"
              dir="ltr"
              className="input"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="clinic-license">
              {t("settings.licenseNumber")}
            </label>
            <input
              id="clinic-license"
              className="input"
              value={licenseNumber}
              onChange={(e) => setLicenseNumber(e.target.value)}
            />
            <p className="mt-1 text-xs text-gray-400">
              {t("settings.licenseNumberHint")}
            </p>
          </div>
          <div>
            <label className="label" htmlFor="clinic-signature">
              {t("settings.signatureName")}
            </label>
            <input
              id="clinic-signature"
              className="input"
              value={signatureName}
              onChange={(e) => setSignatureName(e.target.value)}
            />
            <p className="mt-1 text-xs text-gray-400">
              {t("settings.signatureNameHint")}
            </p>
          </div>
          <div>
            <label className="label" htmlFor="clinic-fee">
              {t("settings.consultFee")}
            </label>
            <input
              id="clinic-fee"
              type="number"
              min={0}
              step="1"
              inputMode="decimal"
              dir="ltr"
              className="input"
              value={consultFee}
              onChange={(e) => setConsultFee(e.target.value)}
            />
            <p className="mt-1 text-xs text-gray-400">
              {t("settings.consultFeeHint")}
            </p>
          </div>
        </div>

        <div>
          <label className="label" htmlFor="clinic-footer">
            {t("settings.reportFooter")}
          </label>
          <textarea
            id="clinic-footer"
            className="input min-h-[70px]"
            value={footer}
            onChange={(e) => setFooter(e.target.value)}
          />
          <p className="mt-1 text-xs text-gray-400">
            {t("settings.reportFooterHint")}
          </p>
        </div>

        <div>
          <label className="label" htmlFor="clinic-consent">
            {t("settings.consentText")}
          </label>
          <textarea
            id="clinic-consent"
            className="input min-h-[110px]"
            value={consentText}
            onChange={(e) => setConsentText(e.target.value)}
          />
          <div className="mt-2 flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 p-3">
            <ShieldCheck
              className="mt-0.5 h-4 w-4 shrink-0 text-sky-600"
              aria-hidden="true"
            />
            <div className="text-xs leading-relaxed text-sky-900">
              <p className="font-semibold">{t("settings.consentLawTitle")}</p>
              <p className="mt-0.5">{t("settings.consentLawHint")}</p>
            </div>
          </div>
        </div>

        {saveError && <p className="text-sm text-red-600">{saveError}</p>}
        <div className="flex items-center gap-3">
          <button type="submit" className="btn-primary" disabled={saving}>
            {saving && <Spinner size={16} className="text-white" />}
            {saving ? t("common.saving") : t("common.save")}
          </button>
          {saved && (
            <span className="text-sm text-emerald-600">{t("common.saved")}</span>
          )}
        </div>
      </form>

      <ReportHeaderPreview
        name={name}
        address={address}
        phone={phone}
        logoUrl={logoUrl}
        licenseNumber={licenseNumber}
        signatureName={signatureName}
        footer={footer}
        fee={
          feeNumber === null || Number.isNaN(feeNumber) ? null : feeNumber
        }
        lang={lang}
      />
    </div>
  );
}

// ---------------------------------------------------------------------------

/** Drag-and-drop clinic logo: png/jpg, 2 MB cap, replace or remove. */
function LogoUploader({
  logoUrl,
  onUploaded,
  onRemove,
}: {
  logoUrl: string | null;
  onUploaded: (url: string | null) => void;
  onRemove: () => void;
}) {
  const { t } = useI18n();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const upload = async (file: File) => {
    setError(null);
    if (!LOGO_TYPES.includes(file.type)) {
      setError(t("settings.logoBadType"));
      return;
    }
    if (file.size > MAX_LOGO_BYTES) {
      setError(
        t("settings.logoTooLarge", {
          size: fmtBytes(file.size),
          max: fmtBytes(MAX_LOGO_BYTES),
        })
      );
      return;
    }
    setBusy(true);
    try {
      const res = await api.upload<unknown>("/clinics/me/logo", file);
      const url = logoUrlFrom(res);
      if (!url) throw new ApiError(0, t("common.error"));
      onUploaded(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void upload(file);
  };

  return (
    <div>
      <p className="label">{t("settings.logo")}</p>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={clsx(
          "flex flex-wrap items-center gap-4 rounded-lg border-2 border-dashed p-4 transition-colors",
          dragging
            ? "border-teal-400 bg-teal-50"
            : "border-gray-300 bg-gray-50"
        )}
      >
        <div className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-gray-200 bg-white">
          {logoUrl ? (
            /* eslint-disable-next-line @next/next/no-img-element */
            <img
              src={withToken(logoUrl)}
              alt={t("settings.logoPreviewAlt")}
              className="h-full w-full object-contain"
            />
          ) : (
            <ImageIcon className="h-6 w-6 text-gray-300" aria-hidden="true" />
          )}
        </div>

        <div className="min-w-0 flex-1">
          <p className="text-sm text-gray-600">{t("settings.logoDropHint")}</p>
          <p className="mt-0.5 text-xs text-gray-400">
            {t("settings.logoFormats")}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <input
            ref={inputRef}
            type="file"
            accept="image/png,image/jpeg"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void upload(file);
            }}
          />
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={() => inputRef.current?.click()}
          >
            {busy ? <Spinner size={16} /> : <Upload className="h-4 w-4" />}
            {logoUrl ? t("settings.logoReplace") : t("settings.logoUpload")}
          </button>
          {logoUrl && (
            <button
              type="button"
              className="btn-secondary text-red-600 hover:bg-red-50"
              disabled={busy}
              onClick={onRemove}
              aria-label={t("settings.logoRemove")}
              title={t("settings.logoRemove")}
            >
              <Trash2 className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-600">
          {error}
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

/** What the top of every branded PDF will look like, live as you type. */
function ReportHeaderPreview({
  name,
  address,
  phone,
  logoUrl,
  licenseNumber,
  signatureName,
  footer,
  fee,
  lang,
}: {
  name: string;
  address: string;
  phone: string;
  logoUrl: string | null;
  licenseNumber: string;
  signatureName: string;
  footer: string;
  fee: number | null;
  lang: "en" | "fr" | "ar";
}) {
  const { t } = useI18n();

  return (
    <div className="card h-fit p-5 xl:sticky xl:top-24">
      <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
        <FileText className="h-4 w-4 text-teal-600" />
        {t("settings.preview")}
      </h2>
      <p className="mt-1 text-xs text-gray-500">{t("settings.previewHint")}</p>

      <div className="mt-4 rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
        <div className="flex items-start gap-3 border-b border-gray-200 pb-3">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded border border-gray-100 bg-gray-50">
            {logoUrl ? (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={withToken(logoUrl)}
                alt={t("settings.logoPreviewAlt")}
                className="h-full w-full object-contain"
              />
            ) : (
              <Building2 className="h-5 w-5 text-gray-300" aria-hidden="true" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-gray-900">
              {name || t("settings.clinicName")}
            </p>
            {address && (
              <p className="truncate text-[11px] text-gray-500">{address}</p>
            )}
            {phone && (
              <p dir="ltr" className="truncate text-[11px] text-gray-500">
                {phone}
              </p>
            )}
            {licenseNumber && (
              <p className="truncate text-[11px] text-gray-500">
                {t("settings.licenseNumber")}: {licenseNumber}
              </p>
            )}
          </div>
        </div>

        <p className="mt-3 text-xs font-semibold uppercase tracking-wide text-teal-700">
          {t("report.previewHeading")}
        </p>
        <div className="mt-2 space-y-1.5">
          <div className="h-2 w-3/4 rounded bg-gray-100" />
          <div className="h-2 w-full rounded bg-gray-100" />
          <div className="h-2 w-2/3 rounded bg-gray-100" />
        </div>

        <div className="mt-4 border-t border-gray-200 pt-2">
          <p className="text-[11px] text-gray-600">
            {signatureName || t("settings.signaturePlaceholder")}
          </p>
          <p className="text-[10px] text-gray-400">
            {t("settings.signatureLine")}
          </p>
        </div>

        {fee !== null && (
          <p className="mt-2 text-[11px] text-gray-500">
            {t("settings.feeLine", { amount: fmtUsd(fee, lang) })}
          </p>
        )}

        <p className="mt-3 border-t border-gray-100 pt-2 text-[10px] leading-relaxed text-gray-400">
          {footer || t("settings.footerPlaceholder")}
        </p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------

function LanguageSection() {
  const { lang, setLang, t } = useI18n();

  return (
    <div className="card p-6">
      <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
        <Globe className="h-4 w-4 text-teal-600" />
        {t("settings.language")}
      </h2>
      <p className="mt-1 text-sm text-gray-500">{t("settings.languageHint")}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        {LANGS.map((l) => (
          <button
            key={l.code}
            type="button"
            onClick={() => setLang(l.code)}
            className={clsx(
              "rounded-lg border px-4 py-2 text-sm font-medium",
              lang === l.code
                ? "border-teal-500 bg-teal-50 text-teal-700"
                : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
            )}
          >
            {l.label}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------

function BillingSection() {
  const { lang, t } = useI18n();
  const { data, loading, error } = useFetch<Ledger>(
    () => api.get<Ledger>("/billing/ledger"),
    []
  );

  if (loading) return <CardSkeleton rows={4} />;

  const entries = listFrom(data?.entries ?? data);

  return (
    <div className="card p-6">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
          <Coins className="h-4 w-4 text-teal-600" />
          {t("settings.billing")}
        </h2>
        <div className="text-end">
          <p className="text-xs text-gray-400">{t("settings.balance")}</p>
          <p className="text-2xl font-semibold tabular-nums text-gray-900">
            {data?.balance ?? "—"}
          </p>
        </div>
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}

      <h3 className="mt-4 text-sm font-medium text-gray-500">
        {t("settings.ledger")}
      </h3>
      {entries.length === 0 ? (
        <p className="mt-2 text-sm text-gray-400">
          {t("settings.ledger.empty")}
        </p>
      ) : (
        <div className="mt-2 max-h-64 overflow-y-auto">
          <table className="w-full border-collapse">
            <thead>
              <tr className="border-b border-gray-200">
                <th className="th px-2">{t("settings.ledger.delta")}</th>
                <th className="th px-2">{t("settings.ledger.reason")}</th>
                <th className="th px-2">{t("settings.ledger.actor")}</th>
                <th className="th px-2">{t("common.date")}</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry, i) => (
                <tr
                  key={`${entry.created_at}-${i}`}
                  className="border-b border-gray-100 last:border-0"
                >
                  <td
                    className={clsx(
                      "td px-2 font-medium tabular-nums",
                      entry.delta > 0 ? "text-emerald-600" : "text-red-600"
                    )}
                  >
                    {entry.delta > 0 ? `+${entry.delta}` : entry.delta}
                  </td>
                  <td className="td px-2 text-gray-600">{entry.reason}</td>
                  <td className="td px-2 text-gray-500">
                    {entry.actor ?? "—"}
                  </td>
                  <td className="td whitespace-nowrap px-2 text-gray-400">
                    {fmtDateTime(entry.created_at, lang)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

function UsersSection({ isOwner }: { isOwner: boolean }) {
  const { t } = useI18n();
  const [modalOpen, setModalOpen] = useState(false);

  const { data, loading, error, reload } = useFetch<unknown>(
    () => (isOwner ? api.get("/users") : Promise.resolve([])),
    [isOwner]
  );

  const users = listFrom(data) as ClinicUser[];

  if (!isOwner) {
    return (
      <div className="card p-6">
        <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
          <Users className="h-4 w-4 text-teal-600" />
          {t("settings.users")}
        </h2>
        <p className="mt-2 text-sm text-gray-500">{t("settings.usersHint")}</p>
      </div>
    );
  }

  return (
    <div className="card p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
          <Users className="h-4 w-4 text-teal-600" />
          {t("settings.users")}
        </h2>
        <button
          type="button"
          className="btn-primary"
          onClick={() => setModalOpen(true)}
        >
          <Plus className="h-4 w-4" />
          {t("settings.addUser")}
        </button>
      </div>

      {loading ? (
        <div className="mt-4 flex justify-center p-4">
          <Spinner />
        </div>
      ) : error ? (
        <p className="mt-4 text-sm text-red-600">{error}</p>
      ) : users.length === 0 ? (
        <EmptyState icon={UserPlus} title={t("settings.users")} />
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[480px] border-collapse">
            <thead>
              <tr className="border-b border-gray-200">
                <th className="th">{t("common.name")}</th>
                <th className="th">{t("common.email")}</th>
                <th className="th">{t("settings.role")}</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr
                  key={u.id}
                  className="border-b border-gray-100 last:border-0"
                >
                  <td className="td font-medium text-gray-900">{u.name}</td>
                  <td className="td text-gray-500">{u.email}</td>
                  <td className="td">
                    <span className="inline-flex rounded-full border border-gray-200 bg-gray-50 px-2.5 py-0.5 text-xs font-medium text-gray-600">
                      {t(`settings.role.${u.role}`)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <AddUserModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={() => {
          setModalOpen(false);
          reload();
        }}
      />
    </div>
  );
}

function AddUserModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const { t } = useI18n();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("technician");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/users", {
        name: name.trim(),
        email: email.trim(),
        password,
        role,
      });
      setName("");
      setEmail("");
      setPassword("");
      setRole("technician");
      onCreated();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={t("settings.addUser")}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label" htmlFor="user-name">
            {t("common.name")}
          </label>
          <input
            id="user-name"
            className="input"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="user-email">
            {t("common.email")}
          </label>
          <input
            id="user-email"
            type="email"
            className="input"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="user-password">
            {t("settings.password")}
          </label>
          <input
            id="user-password"
            type="password"
            className="input"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="user-role">
            {t("settings.role")}
          </label>
          <select
            id="user-role"
            className="input"
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            <option value="technician">{t("settings.role.technician")}</option>
            <option value="doctor">{t("settings.role.doctor")}</option>
            <option value="owner">{t("settings.role.owner")}</option>
          </select>
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            className="btn-secondary"
            onClick={onClose}
            disabled={busy}
          >
            {t("common.cancel")}
          </button>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy && <Spinner size={16} className="text-white" />}
            {t("common.add")}
          </button>
        </div>
      </form>
    </Modal>
  );
}
