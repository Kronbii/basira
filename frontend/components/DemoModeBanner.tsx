"use client";

import { useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { FlaskConical, Info, ShieldAlert } from "lucide-react";
import { useT } from "@/lib/i18n";
import {
  isResearchOnlyLicence,
  licenceColor,
  type BuildMode,
  type ModelLicensing,
} from "@/lib/types";

/**
 * The build-honesty banner.
 *
 * Two distinct states, deliberately different colours, because conflating them
 * is how a viewer mistakes a research build for a cleared product:
 *
 *  - `demo`     (sky)   — at least one council member is a deterministic stub.
 *                         Nothing on the page is a real model read.
 *  - `research` (amber) — real weights, but at least one carries a
 *                         non-commercial or unlicensed grant (docs/RESEARCH.md
 *                         §1). Not for clinical or commercial use.
 *
 * `cleared` renders nothing: a compliant build should not nag.
 */
export default function DemoModeBanner({
  mode = "demo",
  licensing,
  className,
}: {
  mode?: BuildMode;
  licensing?: ModelLicensing[] | null;
  className?: string;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const popRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (popRef.current && !popRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (mode === "cleared") return null;

  const members = licensing ?? [];
  const research = mode === "research";
  const Icon = research ? ShieldAlert : FlaskConical;

  return (
    <div
      role={research ? "alert" : "status"}
      className={clsx(
        "flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border px-4 py-2.5 text-sm",
        research
          ? "border-amber-300 bg-amber-50 text-amber-900"
          : "border-sky-200 bg-sky-50 text-sky-800",
        className
      )}
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <span className="font-semibold">
          {research ? t("build.research.title") : t("build.demo.title")}
        </span>
        {" — "}
        {research ? t("build.research.body") : t("build.demo.body")}
      </span>

      {members.length > 0 && (
        <div className="relative shrink-0" ref={popRef}>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            aria-haspopup="dialog"
            className={clsx(
              "inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium underline decoration-dotted underline-offset-2",
              research
                ? "text-amber-900 hover:bg-amber-100"
                : "text-sky-800 hover:bg-sky-100"
            )}
          >
            <Info className="h-3.5 w-3.5" />
            {t("build.licences")}
          </button>

          {open && (
            <div
              role="dialog"
              aria-label={t("build.licences")}
              className="card absolute end-0 top-full z-40 mt-1.5 w-80 max-w-[calc(100vw-2rem)] p-3 text-start text-gray-700"
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                {t("build.licences.heading")}
              </p>
              <ul className="mt-2 space-y-2">
                {members.map((m, i) => (
                  <li
                    key={`${m.model_id ?? m.display_name}-${i}`}
                    className="flex items-start justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-gray-900">
                        {m.display_name}
                      </p>
                      {m.licence_name && (
                        <p className="truncate text-xs text-gray-500">
                          {m.licence_name}
                        </p>
                      )}
                    </div>
                    <span
                      className={clsx(
                        "shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold",
                        m.stub
                          ? "border-sky-200 bg-sky-50 text-sky-700"
                          : licenceColor(m.licence_class)
                      )}
                    >
                      {m.stub
                        ? t("common.demo")
                        : t(`licence.${m.licence_class}`)}
                    </span>
                  </li>
                ))}
              </ul>
              {members.some(
                (m) => !m.stub && isResearchOnlyLicence(m.licence_class)
              ) && (
                <p className="mt-3 border-t border-gray-100 pt-2 text-xs leading-relaxed text-gray-500">
                  {t("build.licences.footnote")}
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
