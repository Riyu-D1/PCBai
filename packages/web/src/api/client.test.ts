import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, ApiUnavailable, fetchAuthorized } from "./client";

const mockFetch = vi.fn();
vi.stubGlobal("fetch", mockFetch);

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => mockFetch.mockReset());

describe("api client", () => {
  it("calls the projects endpoint with the /api prefix", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse([]));
    const result = await api.listProjects();
    expect(result).toEqual([]);
    expect(mockFetch).toHaveBeenCalledWith(
      "/api/projects",
      expect.objectContaining({
        headers: { "Content-Type": "application/json" },
      }),
    );
  });

  it("url-encodes project names", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({}));
    await api.getProject("my board/v2");
    expect(mockFetch.mock.calls[0][0]).toBe(
      "/api/projects/my%20board%2Fv2",
    );
  });


  it("unwraps the API data envelope", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ ok: true, data: [{ name: "demo" }] }),
    );
    await expect(api.listProjects()).resolves.toEqual([{ name: "demo" }]);
  });

  it("extracts envelope error messages", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ ok: false, error: { message: "unknown project" } }, 404),
    );
    await expect(api.listProjects()).rejects.toMatchObject({
      message: "unknown project",
    });
  });

  it("throws ApiError with server detail on non-ok responses", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ detail: "project not found" }, 404),
    );
    await expect(api.getProject("x")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "project not found",
    });
    expect(ApiError.prototype).toBeInstanceOf(Error);
  });

  it("throws ApiUnavailable when fetch itself fails", async () => {
    mockFetch.mockRejectedValueOnce(new TypeError("network down"));
    await expect(api.listProjects()).rejects.toBeInstanceOf(ApiUnavailable);
  });


  it("marks successful mutation requests as locally originated", async () => {
    const listener = vi.fn();
    window.addEventListener("pcbai:local-mutation", listener);
    mockFetch.mockResolvedValueOnce(jsonResponse({ ok: true, data: { name: "demo" } }));

    await api.openProject("/tmp/demo");

    expect(listener).toHaveBeenCalled();
    window.removeEventListener("pcbai:local-mutation", listener);
  });

  it("does not mark read requests as locally originated mutations", async () => {
    const listener = vi.fn();
    window.addEventListener("pcbai:local-mutation", listener);
    mockFetch.mockResolvedValueOnce(jsonResponse({ ok: true, data: [] }));

    await api.listProjects();

    expect(listener).not.toHaveBeenCalled();
    window.removeEventListener("pcbai:local-mutation", listener);
  });

  it("checks sessions with the bearer token", async () => {
    window.localStorage.setItem("pcbai-api-token", "saved-token");
    mockFetch.mockResolvedValueOnce(jsonResponse({ ok: true, data: { authenticated: true } }));
    const { hasSession } = await import("./client");
    await expect(hasSession()).resolves.toBe(true);
    expect(mockFetch).toHaveBeenCalledWith(
      "/api/auth/session",
      expect.objectContaining({
        headers: { Authorization: "Bearer saved-token" },
      }),
    );
    window.localStorage.removeItem("pcbai-api-token");
  });


  it("fetches protected artifacts with the bearer token", async () => {
    window.localStorage.setItem("pcbai-api-token", "saved-token");
    mockFetch.mockResolvedValueOnce(new Response("artifact", { status: 200 }));
    await fetchAuthorized(api.artifactUrl("demo", "bom_csv"));
    expect(mockFetch).toHaveBeenCalledWith(
      "/api/projects/demo/artifacts/bom_csv",
      expect.objectContaining({
        cache: "no-store",
        headers: { Authorization: "Bearer saved-token" },
      }),
    );
    window.localStorage.removeItem("pcbai-api-token");
  });

  it("builds asset urls", () => {
    expect(api.schematicUrl("demo")).toBe("/api/projects/demo/schematic");
    expect(api.boardUrl("demo")).toBe("/api/projects/demo/board");
  });
});
