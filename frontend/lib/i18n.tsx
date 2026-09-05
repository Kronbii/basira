"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import en from "@/locales/en.json";
import fr from "@/locales/fr.json";
import ar from "@/locales/ar.json";
import { labelDisplay, type Lang } from "./types";

const LANG_KEY = "basira_lang";

const DICTS: Record<Lang, Record<string, string>> = {
  en: en as Record<string, string>,
  fr: fr as Record<string, string>,
  ar: ar as Record<string, string>,
};

export const LANGS: { code: Lang; label: string }[] = [
  { code: "en", label: "English" },
  { code: "fr", label: "Français" },
  { code: "ar", label: "العربية" },
];

export type TFunc = (
  key: string,
  vars?: Record<string, string | number>
) => string;

interface I18nContextValue {
  lang: Lang;
  setLang: (lang: Lang) => void;
  t: TFunc;
}

const I18nContext = createContext<I18nContextValue>({
  lang: "en",
  setLang: () => undefined,
  t: (key) => key,
});

function interpolate(
  template: string,
  vars?: Record<string, string | number>
): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match
  );
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>("en");

  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(LANG_KEY);
      if (stored === "en" || stored === "fr" || stored === "ar") {
        setLangState(stored);
      }
    } catch {
      // storage unavailable — keep default
    }
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }, [lang]);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    try {
      window.localStorage.setItem(LANG_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const t = useCallback<TFunc>(
    (key, vars) => {
      const template = DICTS[lang][key] ?? DICTS.en[key] ?? key;
      return interpolate(template, vars);
    },
    [lang]
  );

  const value = useMemo(() => ({ lang, setLang, t }), [lang, setLang, t]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}

export function useT(): TFunc {
  return useContext(I18nContext).t;
}

/**
 * Canonical condition label → clinician-facing text in the active language.
 *
 * The finding is the most consequential string a clinic reads, so it must not
 * stay English on an Arabic or French screen. Falls back to the English display
 * name for any label the dictionaries don't carry (e.g. a new label shipped by
 * the ML service before the UI catches up) rather than printing a raw key.
 */
export function useLabelText(): (label: string | null | undefined) => string {
  const t = useT();
  return useCallback(
    (label: string | null | undefined) => {
      if (!label) return "—";
      const key = `label.${label}`;
      const translated = t(key);
      return translated === key ? labelDisplay(label) : translated;
    },
    [t]
  );
}
