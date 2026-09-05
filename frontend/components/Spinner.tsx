import { Loader2 } from "lucide-react";
import clsx from "clsx";

export default function Spinner({
  className,
  size = 20,
}: {
  className?: string;
  size?: number;
}) {
  return (
    <Loader2
      className={clsx("animate-spin text-teal-600", className)}
      size={size}
      aria-label="Loading"
    />
  );
}
