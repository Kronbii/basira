"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { ChevronRight, Eye, KeyRound } from "lucide-react";
import { api, ApiError, getToken, setSession } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { LoginResponse } from "@/lib/types";
import Spinner from "@/components/Spinner";

const DEMO_EMAIL = "demo@basira.health";
const DEMO_PASSWORD = "demo1234";

export default function LoginPage() {
  const t = useT();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (getToken()) router.replace("/dashboard");
  }, [router]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<LoginResponse>("/auth/login", {
        email: email.trim(),
        password,
      });
      setSession(res.access_token, res.user);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-gray-50 p-4">
      <div className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center gap-3 text-center">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-teal-600 text-white shadow-sm">
            <Eye className="h-7 w-7" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
              {t("login.title")}
            </h1>
            <p className="mt-1 text-sm text-gray-500">{t("login.subtitle")}</p>
          </div>
        </div>

        <form onSubmit={submit} className="card space-y-4 p-6">
          <div>
            <label className="label" htmlFor="login-email">
              {t("login.email")}
            </label>
            <input
              id="login-email"
              type="email"
              className="input"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="doctor@clinic.com"
            />
          </div>
          <div>
            <label className="label" htmlFor="login-password">
              {t("login.password")}
            </label>
            <input
              id="login-password"
              type="password"
              className="input"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          {error && (
            <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </p>
          )}

          <button type="submit" className="btn-primary w-full" disabled={busy}>
            {busy && <Spinner size={16} className="text-white" />}
            {busy ? t("login.signingin") : t("login.signin")}
          </button>
        </form>

        <div className="mt-4 rounded-xl border border-teal-100 bg-teal-50/60 p-4">
          <p className="flex items-center gap-2 text-sm font-medium text-teal-800">
            <KeyRound className="h-4 w-4" />
            {t("login.demo.title")}
          </p>
          <p className="mt-1 text-sm text-teal-700">
            {t("login.demo.hint", { email: DEMO_EMAIL, password: DEMO_PASSWORD })}
          </p>
          <button
            type="button"
            className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-teal-700 underline underline-offset-2 hover:text-teal-800"
            onClick={() => {
              setEmail(DEMO_EMAIL);
              setPassword(DEMO_PASSWORD);
            }}
          >
            {t("login.demo.fill")}
            <ChevronRight className="h-4 w-4 rtl:rotate-180" />
          </button>
        </div>
      </div>
    </main>
  );
}
