export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "unknown";
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function basename(path: string | null | undefined): string {
  if (!path) return "unknown";
  const normalized = path.replace(/[\\/]+$/, "");
  return normalized.split(/[\\/]/).pop() || normalized;
}

export function formatParams(params: Record<string, unknown>): string {
  const entries = Object.entries(params);
  if (entries.length === 0) return "none";
  return entries.map(([key, value]) => {
    if (typeof value === "string") return `${key}: ${value.length > 90 ? `${value.slice(0, 87)}…` : value}`;
    if (typeof value === "number" || typeof value === "boolean") return `${key}: ${value}`;
    if (Array.isArray(value)) return `${key}: ${value.length} item${value.length === 1 ? "" : "s"}`;
    if (value && typeof value === "object") return `${key}: ${Object.keys(value as Record<string, unknown>).length} fields`;
    return `${key}: ${String(value)}`;
  }).join(" · ");
}
