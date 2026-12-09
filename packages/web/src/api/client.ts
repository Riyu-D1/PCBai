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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new ApiUnavailable();
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep statusText
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  listProjects: () => request<Project[]>("/projects"),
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
  getFabReview: (name: string) =>
    request<FabReviewFinding[]>(
      `/projects/${encodeURIComponent(name)}/fab-review`,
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
