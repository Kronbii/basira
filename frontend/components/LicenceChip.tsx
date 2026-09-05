"use client";

import clsx from "clsx";
import { useT } from "@/lib/i18n";
import { isResearchOnlyLicence, licenceColor } from "@/lib/types";

/**
 * Per-council-member licence chip. Rendered only where it changes what the
 * reader may do with the opinion — i.e. for research-only weights.
 */
export default function LicenceChip({
  licenceClass,
  licenceName,
  always = false,
  className,
}: {
  licenceClass: string | null | undefined;
  licenceName?: string | null;
  always?: boolean;
  className?: string;
}) {
  const t = useT();
  if (!licenceClass) return null;
  if (!always && !isResearchOnlyLicence(licenceClass)) return null;

  return (
    <span
      title={licenceName ?? undefined}
      className={clsx(
        "shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold",
        licenceColor(licenceClass),
        className
      )}
    >
      {t(`licence.${licenceClass}`)}
    </span>
  );
}
