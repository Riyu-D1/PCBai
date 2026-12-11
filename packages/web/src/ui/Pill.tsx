import type { HTMLAttributes } from "react";

type Tone = "neutral" | "success" | "warning" | "danger" | "info";

export function Pill({ tone = "neutral", className = "", ...props }: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return <span className={`ui-pill ui-pill--${tone} ${className}`.trim()} {...props} />;
}

export function statusTone(status: string | null | undefined): Tone {
  if (!status) return "neutral";
  if (status.includes("signed") || status.includes("pass") || status.includes("ready")) return "success";
  if (status.includes("blocked") || status.includes("error") || status.includes("fail")) return "danger";
  if (status.includes("stale") || status.includes("invalid")) return "warning";
  return "info";
}
