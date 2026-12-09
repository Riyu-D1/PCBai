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

const BASE = "/api";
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
  const body = await res.json();
  if (body && typeof body === "object" && body.ok === true && "data" in body) {
    return body.data as T;
  }
  return body as T;
}

export const api = {
  listProjects: () => request<Project[]>("/projects"),
  openProject: (path: string) =>
    request<Project>(`/projects/open?path=${encodeURIComponent(path)}`, {
      method: "POST",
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
  getGate: (name: string) =>
    request<GateReport>(`/projects/${encodeURIComponent(name)}/gate`),
  getFabReview: (name: string, notes: string) =>
    request<FabReviewFinding[]>(
      `/projects/${encodeURIComponent(name)}/fab-review?notes=${encodeURIComponent(notes)}`,
    ),
  getJournal: (name: string) =>
    request<JournalEntry[]>(`/projects/${encodeURIComponent(name)}/journal`),
  // Binary/asset URLs (schematic SVG, board render inputs) are consumed
  // directly by viewers; these helpers only build the URLs.
  schematicUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/schematic`,
  boardUrl: (name: string) =>
    `${BASE}/projects/${encodeURIComponent(name)}/board`,
};
