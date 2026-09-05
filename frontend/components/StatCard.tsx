import type { LucideIcon } from "lucide-react";
import clsx from "clsx";

export default function StatCard({
  label,
  value,
  icon: Icon,
  tone = "default",
}: {
  label: string;
  value: string | number;
  icon: LucideIcon;
  tone?: "default" | "accent" | "warn";
}) {
  return (
    <div className="card flex items-center gap-4 p-5">
      <div
        className={clsx(
          "flex h-11 w-11 shrink-0 items-center justify-center rounded-lg",
          tone === "accent" && "bg-teal-50 text-teal-600",
          tone === "warn" && "bg-amber-50 text-amber-600",
          tone === "default" && "bg-gray-100 text-gray-500"
        )}
      >
        <Icon className="h-5 w-5" />
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm text-gray-500">{label}</p>
        <p className="text-2xl font-semibold tracking-tight text-gray-900">
          {value}
        </p>
      </div>
    </div>
  );
}
