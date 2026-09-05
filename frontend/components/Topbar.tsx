"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Building2, ChevronDown, Globe, LogOut } from "lucide-react";
import clsx from "clsx";
import { clearSession, getUser } from "@/lib/api";
import { LANGS, useI18n } from "@/lib/i18n";
import type { SessionUser } from "@/lib/types";

export default function Topbar() {
  const { lang, setLang, t } = useI18n();
  const router = useRouter();
  const [user, setUser] = useState<SessionUser | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [langOpen, setLangOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const langRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setUser(getUser());
  }, []);

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
      if (langRef.current && !langRef.current.contains(e.target as Node)) {
        setLangOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  const logout = () => {
    clearSession();
    router.push("/login");
  };

  const initials = user?.name
    ? user.name
        .split(/\s+/)
        .slice(0, 2)
        .map((w) => w[0])
        .join("")
        .toUpperCase()
    : "?";

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-4 border-b border-gray-200 bg-white px-4 lg:px-8">
      <div className="flex min-w-0 items-center gap-2 text-sm text-gray-600">
        <Building2 className="h-4 w-4 shrink-0 text-gray-400" />
        <span className="truncate font-medium">
          {user?.clinic?.name ?? t("app.name")}
        </span>
      </div>

      <div className="flex items-center gap-2">
        {/* Language switcher */}
        <div className="relative" ref={langRef}>
          <button
            type="button"
            onClick={() => setLangOpen((v) => !v)}
            className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-gray-600 hover:bg-gray-50"
            aria-haspopup="menu"
            aria-expanded={langOpen}
          >
            <Globe className="h-4 w-4" />
            <span className="uppercase">{lang}</span>
            <ChevronDown className="h-3.5 w-3.5" />
          </button>
          {langOpen && (
            <div className="card absolute end-0 top-full z-30 mt-1 w-36 p-1">
              {LANGS.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  onClick={() => {
                    setLang(l.code);
                    setLangOpen(false);
                  }}
                  className={clsx(
                    "block w-full rounded-md px-3 py-1.5 text-start text-sm",
                    l.code === lang
                      ? "bg-teal-50 font-medium text-teal-700"
                      : "text-gray-700 hover:bg-gray-50"
                  )}
                >
                  {l.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* User menu */}
        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((v) => !v)}
            className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-gray-50"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-teal-100 text-xs font-semibold text-teal-700">
              {initials}
            </span>
            <span className="hidden text-sm font-medium text-gray-700 sm:block">
              {user?.name ?? ""}
            </span>
            <ChevronDown className="h-3.5 w-3.5 text-gray-400" />
          </button>
          {menuOpen && (
            <div className="card absolute end-0 top-full z-30 mt-1 w-52 p-1">
              <div className="border-b border-gray-100 px-3 py-2">
                <p className="truncate text-sm font-medium text-gray-900">
                  {user?.name}
                </p>
                <p className="truncate text-xs text-gray-500">{user?.email}</p>
                {user?.role && (
                  <p className="mt-0.5 text-xs capitalize text-teal-600">
                    {t(`settings.role.${user.role}`)}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={logout}
                className="mt-1 flex w-full items-center gap-2 rounded-md px-3 py-2 text-start text-sm text-gray-700 hover:bg-gray-50"
              >
                <LogOut className="h-4 w-4" />
                {t("nav.logout")}
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
