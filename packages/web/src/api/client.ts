// Typed API client for the PCBai FastAPI server.
//
// Local-first: the client talks only to a locally running API server
// (proxied at /api in dev). No accounts, no cloud endpoints.

import type {
  BomLine,
  DesignGraph,
  FabReviewFinding,
  GateReport,
  JournalEntry,
  SnapshotStatus,
  SettingsStatus,
  EnvironmentStatus,
  Project,
  ValidationReport,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

export class ApiUnavailable extends Error {
  constructor() {
    super("API server unreachable");
    this.name = "ApiUnavailable";
  }
}

type DesktopBridge = {
  isDesktop?: boolean;
  apiBase?: string;
  token?: string;
  openProjectDialog?: () => Promise<string | null>;
  getPathForFile?: (file: File) => string;
  onOpenProjectFile?: (callback: (path: string) => void) => () => void;
  onWorkspace?: (callback: (workspace: string) => void) => () => void;
  getLlmSettings?: () => Promise<{ baseUrl: string; model: string; configured: boolean; encryptionAvailable: boolean }>;
  setLlmSettings?: (settings: { baseUrl: string; model: string }) => Promise<{ saved: boolean; restartRequired?: boolean }>;
  setLlmSecret?: (secret: string) => Promise<{ configured: boolean }>;
  clearLlmSecret?: () => Promise<{ configured: boolean }>;
  revealPath?: (path: string) => Promise<void>;
};

declare global {
  interface Window {
    pcbaiDesktop?: DesktopBridge;
  }
}

export function desktopBridge(): DesktopBridge | undefined {
  return window.pcbaiDesktop?.isDesktop ? window.pcbaiDesktop : undefined;
}

const desktop = desktopBridge();
if (desktop?.token) {
  window.localStorage.setItem("pcbai-api-token", desktop.token);
}

const sameOriginApp = window.location.pathname === "/app" || window.location.pathname.startsWith("/app/");
const BASE = desktop?.apiBase ?? (sameOriginApp ? "" : "/api");
const TOKEN_KEY = "pcbai-api-token";

export function storedToken(): string | null {
  return window.localStorage.getItem(TOKEN_KEY);
}

export async function login(token: string): Promise<void> {
  const res = await fetch(`${BASE}/auth/session`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  if (!res.ok) throw new ApiError(res.status, "Invalid API token");
  window.localStorage.setItem(TOKEN_KEY, token);
}

export async function hasSession(token: string | null = storedToken()): Promise<boolean> {
  if (!token) return false;
  try {
    const res = await fetch(`${BASE}/auth/session`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.ok;
  } catch {
    return false;
  }
}

export function logout(): void {
  window.localStorage.removeItem(TOKEN_KEY);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method?.toUpperCase() ?? "GET";
  const mutation = method !== "GET";
  if (mutation) {
    window.dispatchEvent(new CustomEvent("pcbai:local-mutation", { detail: { path, method, phase: "start", at: Date.now() } }));
  }
  let res: Response;
  try {
    const token = storedToken();
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { ...headers, ...(init?.headers as Record<string, string> | undefined) },
    });
  } catch {
    throw new ApiUnavailable();
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") detail = body.detail;
      if (body?.error && typeof body.error.message === "string") detail = body.error.message;
    } catch {
      // keep statusText
    }
    throw new ApiError(res.status, detail);
  }
  if (mutation) {
    window.dispatchEvent(new CustomEvent("pcbai:local-mutation", { detail: { path, method, phase: "success", at: Date.now() } }));
  }
  const body = await res.json();
  if (body && typeof body === "object" && body.ok === true && "data" in body) {
    return body.data as T;
  }
  return body as T;
}

export const api = {
  listProjects: () => request<Project[]>("/projects"),
  getEnvironment: () => request<EnvironmentStatus>("/environment"),
  openProject: (path: string) =>
    request<Project>(`/projects/open?path=${encodeURIComponent(path)}`, {
      method: "POST",
    }),
  initFromSpec: (path: string, spec: string, intent: string) =>
    request<Project & { generation?: { ok?: boolean; unrouted_nets?: string[] } }>(`/projects/init-spec`, {
      method: "POST",
      body: JSON.stringify({ path, spec, intent }),
    }),
  getSpecStarters: () =>
    request<Array<{ id: string; title: string; description: string; spec: string; blocks: string[] }>>("/spec/starters"),
  getSpecBlocks: () =>
    request<Array<{ type: string; description: string; ports: string[]; params: Record<string, unknown>; parts: Array<Record<string, unknown>>; layout_hints: unknown[]; warnings: string[] }>>("/spec/blocks"),
  getSpecPrompt: (intent: string) =>
    request<{ prompt: string; llm_enabled: boolean }>("/spec/prompt", {
      method: "POST",
      body: JSON.stringify({ intent }),
    }),
  validateSpec: (spec: string) =>
    request<{ valid: boolean; errors: string[]; summary: { board?: string; blocks: number; connections: number; rails: number } | null }>("/spec/validate", {
      method: "POST",
      body: JSON.stringify({ spec }),
    }),
  draftSpec: (intent: string) =>
    request<{ spec: string; model: string; base_url: string }>("/spec/draft", {
      method: "POST",
      body: JSON.stringify({ intent }),
    }),
  getProject: (name: string) =>
    request<Project>(`/projects/${encodeURIComponent(name)}`),
  getGraph: (name: string) =>
    request<DesignGraph>(`/projects/${encodeURIComponent(name)}/graph`),
  getBom: (name: string) =>
    request<BomLine[]>(`/projects/${encodeURIComponent(name)}/bom`),
  getValidation: (name: string) =>
    request<ValidationReport>(
      `/projects/${encodeURIComponent(name)}/validation`,
    ),
  runErc: (name: string) =>
    request<{ report: string; exit_code: number; stderr: string }>(
      `/projects/${encodeURIComponent(name)}/erc`,
      { method: "POST", body: "{}" },
    ),
  runDrc: (name: string) =>
    request<{ report: string; exit_code: number; stderr: string }>(
      `/projects/${encodeURIComponent(name)}/drc`,
      { method: "POST", body: "{}" },
    ),
  getGate: (name: string) =>
    request<GateReport>(`/projects/${encodeURIComponent(name)}/gate`),
  runGate: (name: string, boards = 5, margin = 0.2) =>
    request<GateReport>(`/projects/${encodeURIComponent(name)}/gate/run`, {
      method: "POST",
      body: JSON.stringify({ boards, margin }),
    }),
  checkRelease: (name: string) =>
    request<{ ok: boolean; path: string; errors: string[]; zip_check: { errors: string[]; layers: string[]; drill_files: string[] } }>(
      `/projects/${encodeURIComponent(name)}/release/check`,
      { method: "POST", body: "{}" },
    ),
  getSnapshotStatus: () => request<SnapshotStatus>("/parts/snapshot"),
  getSettingsStatus: () => request<SettingsStatus>("/settings/status"),
  refreshSnapshot: () =>
    request<{ snapshot: string; row_count: number; published_at: string | null }>("/parts/snapshot/refresh", {
      method: "POST",
      body: "{}",
    }),
  getFabReview: (name: string, notes: string) =>
    request<FabReviewFinding[]>(
      `/projects/${encodeURIComponent(name)}/fab-review?notes=${encodeURIComponent(notes)}`,
    ),
  getFabReviewDraft: (name: string, notes: string) =>
    request<{ draft_reply_md: string; findings: FabReviewFinding[] }>(
      `/projects/${encodeURIComponent(name)}/fab-review/draft?notes=${encodeURIComponent(notes)}`,
    ),
  getJournal: (name: string) =>
    request<JournalEntry[]>(`/projects/${encodeURIComponent(name)}/journal`),
  getPlan: (name: string) =>
    request<{ path: string; markdown: string | null }>(
      `/projects/${encodeURIComponent(name)}/plan`,
    ),
  getAgents: (name: string) =>
    request<{
      plan_path: string | null;
      plan_markdown: string | null;
      journal: JournalEntry[];
      journal_entry_count?: number;
      actors: Array<{ actor: string; count: number; commands: Record<string, number>; latest_at: string | null }>;
      pending_questions: string[];
      brief: string;
      display_brief?: string;
    }>(`/projects/${encodeURIComponent(name)}/agents`),
  applyCommands: (
    name: string,
    commands: Array<{ type: string; params: Record<string, unknown> }>,
    actor = "human",
  ) =>
    request<{ applied: number; entries: JournalEntry[]; results?: Array<Record<string, unknown> | null> }>(
      `/projects/${encodeURIComponent(name)}/commands`,
      { method: "POST", body: JSON.stringify({ commands, actor }) },
    ),
  undo: (name: string, n = 1) =>
    request<{ entries: JournalEntry[] }>(
      `/projects/${encodeURIComponent(name)}/undo`,
      { method: "POST", body: JSON.stringify({ n, actor: "human" }) },
    ),
  getGateStatus: (name: string) =>
    request<{
      status: string;
      signed_off: boolean;
      invalidated_by: string | null;
      report?: string;
    }>(`/projects/${encodeURIComponent(name)}/gate/status`),
  signGate: (name: string, signer: string) =>
    request<GateReport>(`/projects/${encodeURIComponent(name)}/gate/sign`, {
      method: "POST",
      body: JSON.stringify({ actor: "human", name: signer }),
    }),
  saveVisualCheck: (name: string, ref: string, status: string) =>
    request<{ ref: string; status: string; at: string; method: string }>(
      `/projects/${encodeURIComponent(name)}/visual-checks`,
      { method: "POST", body: JSON.stringify({ ref, status }) },
    ),
  getLibraryComponents: (name: string) =>
    request<Array<{
      lib_id: string;
      value: string;
      footprint: string;
      prefix: string;
      lcsc: string | null;
      mpn: string | null;
      datasheet: string | null;
      dnp: boolean;
      placement: string;
      source_blocks: string[];
    }>>(`/projects/${encodeURIComponent(name)}/library/components`),
  addLcscComponent: (name: string, payload: { ref: string; lcsc: string; value?: string; x?: number; y?: number }) =>
    request<{ ref: string; lcsc: string; lib_id: string; footprint: string; imported: boolean; note: string; router?: { ok?: unknown; unrouted_nets?: unknown } }>(
      `/projects/${encodeURIComponent(name)}/components/add-lcsc`,
      { method: "POST", body: JSON.stringify(payload) },
    ),
  searchParts: (name: string, query: string, packageName?: string) =>
    request<import("./types").Part[]>(
      `/projects/${encodeURIComponent(name)}/parts/search?q=${encodeURIComponent(query)}${packageName ? `&package=${encodeURIComponent(packageName)}` : ""}`,
    ),
  getAlternatives: (name: string, lineIndex: number) =>
    request<Array<{ part: import("./types").Part; fit: import("./types").FitResult; approval: string }>>(
      `/projects/${encodeURIComponent(name)}/bom/${lineIndex}/alternatives`,
    ),
  get3dFootprintModels: (name: string) => request<import("./types").FootprintModelReport[]>(`/projects/${encodeURIComponent(name)}/3d-model/footprints`),
  export3dModel: (name: string) =>
    request<{ artifact: string; exists: boolean }>(
      `/projects/${encodeURIComponent(name)}/3d-model/export`,
      { method: "POST", body: "{}" },
    ),
  artifactUrl: (name: string, kind: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/artifacts/${encodeURIComponent(kind)}`,
  pin1Url: (name: string, ref: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/pin1/${encodeURIComponent(ref)}.svg`,
  modelUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/3d-model`,
  eventsUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/events`,
  // Binary/asset URLs (schematic SVG, board render inputs) are consumed
  // directly by viewers; these helpers only build the URLs.
  schematicUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/schematic`,
  schematicFilesUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/schematic/files`,
  boardUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/board`,
};

export async function fetchAuthorized(url: string): Promise<Response> {
  const token = storedToken();
  const res = await fetch(url, {
    cache: "no-store",
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!res.ok) throw new ApiError(res.status, `asset request failed (${res.status})`);
  return res;
}

export async function watchProject(
  name: string,
  onChange: () => void,
  signal: AbortSignal,
): Promise<void> {
  const token = storedToken();
  const res = await fetch(api.eventsUrl(name), {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    signal,
  });
  if (!res.ok || !res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (!signal.aborted) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const message = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      if (message.split("\n").some((line) => line === "event: project-change")) {
        onChange();
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}
