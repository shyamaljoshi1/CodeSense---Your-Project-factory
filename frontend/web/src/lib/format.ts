import type { Citation, StatusOut } from "../api/types";

/** Same label the backend uses (Citation.label in schemas.py). */
export function citeLabel(c: Citation): string {
  if (c.modality === "image") return `img:${c.image_ref || c.path}`;
  if (c.page) return `${c.path}#p${c.page}`;
  if (c.start_line) return `${c.path}:L${c.start_line}-L${c.end_line}`;
  return c.path;
}

export const READY = new Set(["ready", "ready_partial"]);
export const RUNNING = new Set(["queued", "running"]);
export const isReady = (r?: StatusOut | null) => !!r && READY.has(r.status);

export function projectName(r: StatusOut): string {
  return r.name || r.source_ref.replace(/\/+$/, "").split("/").pop() || r.repo_id.slice(0, 8);
}

export function statusChip(status: string): { cls: string; label: string } {
  switch (status) {
    case "ready": return { cls: "ok", label: "Ready" };
    case "ready_partial": return { cls: "warn", label: "Ready, partial" };
    case "failed": return { cls: "bad", label: "Failed" };
    case "running": return { cls: "info", label: "Running" };
    default: return { cls: "", label: "Queued" };
  }
}

export const MODALITY_CHIP: Record<string, string> = {
  code: "info", doc: "olive", image: "pink", pdf: "coral", config: "", openapi: "aqua", sql: "slate", log: "warn",
  test_report: "warn",
};

export const SEVERITY_CHIP: Record<string, string> = { high: "bad", medium: "warn", low: "info", info: "" };
export const STATUS_CHIP: Record<string, { cls: string; label: string }> = {
  mapped: { cls: "teal", label: "Mapped" },
  confirmed: { cls: "ok", label: "Confirmed" },
  not_found: { cls: "bad", label: "Not found in code" },
  undocumented: { cls: "warn", label: "Undocumented" },
  unmapped: { cls: "", label: "Unmapped" },
};

export function shortSha(sha?: string | null): string {
  return sha ? sha.slice(0, 7) : "";
}

export function timeAgo(iso: string): string {
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 172800) return "yesterday";
  return new Date(t).toLocaleDateString();
}

export function fmtInt(n: number): string {
  return n.toLocaleString("en-US");
}
