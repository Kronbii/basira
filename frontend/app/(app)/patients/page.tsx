"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Plus, Search, Users } from "lucide-react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useFetch } from "@/lib/useFetch";
import { fullName, listFrom } from "@/lib/normalize";
import { ageFromDob, fmtDate } from "@/lib/format";
import type { Patient } from "@/lib/types";
import PatientFormModal from "@/components/PatientFormModal";
import EmptyState from "@/components/EmptyState";
import { TableSkeleton } from "@/components/Skeleton";

export default function PatientsPage() {
  const { lang, t } = useI18n();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [modalOpen, setModalOpen] = useState(false);

  const { data, loading, error, reload } = useFetch<unknown>(
    () => api.get("/patients"),
    []
  );

  const patients = useMemo(() => {
    const all = listFrom(data) as Patient[];
    const query = q.trim().toLowerCase();
    if (!query) return all;
    return all.filter((p) =>
      [p.first_name, p.last_name, p.phone]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(query)
    );
  }, [data, q]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
          {t("patients.title")}
        </h1>
        <button
          type="button"
          className="btn-primary"
          onClick={() => setModalOpen(true)}
        >
          <Plus className="h-4 w-4" />
          {t("patients.new")}
        </button>
      </div>

      <div className="relative max-w-md">
        <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
        <input
          className="input ps-9"
          placeholder={t("patients.searchPlaceholder")}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label={t("common.search")}
        />
      </div>

      {loading ? (
        <TableSkeleton />
      ) : error ? (
        <div className="card p-6 text-sm text-red-600">{error}</div>
      ) : patients.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={Users}
            title={t("patients.empty")}
            action={
              <button
                type="button"
                className="btn-primary"
                onClick={() => setModalOpen(true)}
              >
                <Plus className="h-4 w-4" />
                {t("patients.new")}
              </button>
            }
          />
        </div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[600px] border-collapse">
            <thead>
              <tr className="border-b border-gray-200">
                <th className="th">{t("common.name")}</th>
                <th className="th">{t("patients.dob")}</th>
                <th className="th">{t("patients.sex")}</th>
                <th className="th">{t("common.phone")}</th>
                <th className="th">{t("patients.diabetic")}</th>
              </tr>
            </thead>
            <tbody>
              {patients.map((p) => {
                const age = ageFromDob(p.dob);
                return (
                  <tr
                    key={p.id}
                    className="group border-b border-gray-100 last:border-0 hover:bg-gray-50"
                  >
                    <td className="td">
                      <Link
                        href={`/patients/${p.id}`}
                        className="font-medium text-gray-900 group-hover:text-teal-700"
                      >
                        {fullName(p)}
                      </Link>
                      {age !== null && (
                        <span className="ms-2 text-xs text-gray-400">
                          {t("patients.age", { age })}
                        </span>
                      )}
                    </td>
                    <td className="td text-gray-500">{fmtDate(p.dob, lang)}</td>
                    <td className="td text-gray-500">
                      {p.sex
                        ? ["male", "female", "other"].includes(p.sex)
                          ? t(`patients.sex.${p.sex}`)
                          : p.sex
                        : "—"}
                    </td>
                    <td className="td text-gray-500" dir="ltr">
                      {p.phone ?? "—"}
                    </td>
                    <td className="td">
                      {p.diabetic ? (
                        <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-700">
                          {t("patients.diabetic")}
                        </span>
                      ) : (
                        <span className="text-gray-400">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <PatientFormModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={(patient) => {
          setModalOpen(false);
          reload();
          router.push(`/patients/${patient.id}`);
        }}
      />
    </div>
  );
}
