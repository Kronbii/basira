"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import clsx from "clsx";
import {
  Activity,
  BellRing,
  Eye,
  LayoutDashboard,
  ScanEye,
  Settings,
  Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useI18n, useT } from "@/lib/i18n";
import { fmtNumber } from "@/lib/format";
import { useRecallStats } from "@/lib/useRecallStats";

interface NavItem {
  href: string;
  key: string;
  icon: LucideIcon;
  /** Renders the overdue-recall count when the badge is non-zero. */
  badge?: "recalls";
}

export const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard", key: "nav.dashboard", icon: LayoutDashboard },
  { href: "/patients", key: "nav.patients", icon: Users },
  { href: "/screening", key: "nav.screening", icon: ScanEye },
  { href: "/analyses", key: "nav.analyses", icon: Activity },
  { href: "/recalls", key: "nav.recalls", icon: BellRing, badge: "recalls" },
  { href: "/settings", key: "nav.settings", icon: Settings },
];

function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * Overdue recalls — money the clinic has already earned and not yet collected,
 * so it is worth a permanent count in the nav. Silent when the endpoint is
 * unavailable (`useRecallStats` degrades to null) rather than showing a zero
 * that might be mistaken for "nothing overdue".
 */
function OverdueBadge({ compact = false }: { compact?: boolean }) {
  const { lang, t } = useI18n();
  const { stats } = useRecallStats();
  const overdue = stats?.overdue ?? 0;
  if (overdue <= 0) return null;

  return (
    <span
      aria-label={t("nav.recalls.overdueBadge", {
        n: fmtNumber(overdue, lang),
      })}
      className={clsx(
        "inline-flex items-center justify-center rounded-full bg-red-100 font-semibold tabular-nums text-red-700",
        compact
          ? "ms-1 min-w-[1.15rem] px-1.5 py-0.5 text-[10px]"
          : "ms-auto min-w-[1.5rem] px-2 py-0.5 text-xs"
      )}
    >
      {fmtNumber(overdue, lang)}
    </span>
  );
}

export default function Sidebar() {
  const t = useT();
  const pathname = usePathname();

  return (
    <aside className="fixed inset-y-0 start-0 z-30 hidden w-64 flex-col border-e border-gray-200 bg-white lg:flex">
      <div className="flex items-center gap-3 px-6 py-5">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-teal-600 text-white">
          <Eye className="h-5 w-5" />
        </div>
        <div>
          <p className="text-lg font-semibold leading-tight text-gray-900">
            {t("app.name")}
          </p>
          <p className="text-xs text-gray-500">{t("app.tagline")}</p>
        </div>
      </div>

      <nav className="mt-2 flex-1 space-y-1 px-3">
        {NAV_ITEMS.map(({ href, key, icon: Icon, badge }) => {
          const active = isActive(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              className={clsx(
                "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                active
                  ? "bg-teal-50 text-teal-700"
                  : "text-gray-600 hover:bg-gray-50 hover:text-gray-900"
              )}
              aria-current={active ? "page" : undefined}
            >
              <Icon className="h-5 w-5 shrink-0" />
              {t(key)}
              {badge === "recalls" && <OverdueBadge />}
            </Link>
          );
        })}
      </nav>

      <p className="border-t border-gray-100 px-6 py-4 text-xs leading-relaxed text-gray-400">
        {t("app.disclaimer")}
      </p>
    </aside>
  );
}

/** Compact horizontal nav shown under the topbar on small screens. */
export function MobileNav() {
  const t = useT();
  const pathname = usePathname();

  return (
    <nav className="flex gap-1 overflow-x-auto border-b border-gray-200 bg-white px-3 py-2 lg:hidden">
      {NAV_ITEMS.map(({ href, key, icon: Icon, badge }) => {
        const active = isActive(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            className={clsx(
              "flex shrink-0 items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium",
              active
                ? "bg-teal-50 text-teal-700"
                : "text-gray-600 hover:bg-gray-50"
            )}
          >
            <Icon className="h-4 w-4" />
            {t(key)}
            {badge === "recalls" && <OverdueBadge compact />}
          </Link>
        );
      })}
    </nav>
  );
}
