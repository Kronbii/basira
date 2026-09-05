"use client";

import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { Patient } from "@/lib/types";
import Modal from "./Modal";
import Spinner from "./Spinner";

/** "New patient" modal — used by the patients page and the screening wizard. */
export default function PatientFormModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (patient: Patient) => void;
}) {
  const t = useT();
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dob, setDob] = useState("");
  const [sex, setSex] = useState("female");
  const [phone, setPhone] = useState("");
  const [diabetic, setDiabetic] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setFirstName("");
    setLastName("");
    setDob("");
    setSex("female");
    setPhone("");
    setDiabetic(false);
    setError(null);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const patient = await api.post<Patient>("/patients", {
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        dob: dob || null,
        sex,
        phone: phone.trim() || null,
        diabetic,
      });
      reset();
      onCreated(patient);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={t("patients.new")}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label" htmlFor="pf-first">
              {t("patients.firstName")}
            </label>
            <input
              id="pf-first"
              className="input"
              required
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="pf-last">
              {t("patients.lastName")}
            </label>
            <input
              id="pf-last"
              className="input"
              required
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label" htmlFor="pf-dob">
              {t("patients.dob")}
            </label>
            <input
              id="pf-dob"
              type="date"
              className="input"
              value={dob}
              onChange={(e) => setDob(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="pf-sex">
              {t("patients.sex")}
            </label>
            <select
              id="pf-sex"
              className="input"
              value={sex}
              onChange={(e) => setSex(e.target.value)}
            >
              <option value="female">{t("patients.sex.female")}</option>
              <option value="male">{t("patients.sex.male")}</option>
              <option value="other">{t("patients.sex.other")}</option>
            </select>
          </div>
        </div>

        <div>
          <label className="label" htmlFor="pf-phone">
            {t("common.phone")}{" "}
            <span className="font-normal text-gray-400">
              ({t("common.optional")})
            </span>
          </label>
          <input
            id="pf-phone"
            type="tel"
            className="input"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
          />
        </div>

        <label className="flex items-center gap-2 text-sm text-gray-700">
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-gray-300 text-teal-600 focus:ring-teal-500"
            checked={diabetic}
            onChange={(e) => setDiabetic(e.target.checked)}
          />
          {t("patients.diabetic")}
        </label>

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
            {busy ? t("patients.creating") : t("patients.create")}
          </button>
        </div>
      </form>
    </Modal>
  );
}
