import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import OrderGate from "./OrderGate";
import { ProjectContext } from "../App";
import type { GateReport } from "../api/types";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual("../api/client");
  return {
    ...actual,
    api: { getGate: vi.fn(), getGateStatus: vi.fn(), signGate: vi.fn(), getProject: vi.fn(), saveVisualCheck: vi.fn(), getSnapshotStatus: vi.fn(), refreshSnapshot: vi.fn(), runGate: vi.fn(), checkRelease: vi.fn(), pin1Url: vi.fn(() => "/pin1.svg"), artifactUrl: vi.fn(() => "/artifact") },
  };
});

import { api } from "../api/client";

function emptySummary() {
  return { errors: 0, warnings: 0, infos: 0, findings: [] };
}

const gateReport: GateReport = {
  project: "demo",
  generated_at: "2026-01-01T00:00:00Z",
  kicad_version: "10.0.8",
  erc: emptySummary(),
  drc: emptySummary(),
  parity: emptySummary(),
  dfm: [],
  orderability: [],
  orientation_checks: [],
  bom: [],
  unfitted: [],
  stock_ok: false,
  extended_part_count: 0,
  estimated_parts_cost: null,
  artifacts: { gerbers_zip: null, bom_csv: null, cpl_csv: null, manifest: null },
  blocking: [
    {
      id: "find-1",
      severity: "error",
      rule: "erc",
      message: "Pin not connected",
      location: { ref: "U1", net: null, x: null, y: null, layer: null },
      evidence: [],
      confidence: "high",
      fix_hint: "Connect the pin",
      source: "kicad_erc",
    },
  ],
  status: "blocked",
};

function renderScreen() {
  return render(
    <ProjectContext.Provider value="demo">
      <OrderGate />
    </ProjectContext.Provider>,
  );
}

afterEach(() => vi.clearAllMocks());

describe("OrderGate screen", () => {
  it("renders gate status and blocking findings", async () => {
    vi.mocked(api.getGate).mockResolvedValue(gateReport);
    vi.mocked(api.getGateStatus).mockResolvedValue({ status: "blocked", signed_off: false, invalidated_by: null });
    vi.mocked(api.getProject).mockResolvedValue({ path: "demo", name: "demo", kicad_version: 10, sch_path: "", pcb_path: "", pro_path: "", pcbai_yaml: {} });
    vi.mocked(api.getSnapshotStatus).mockResolvedValue({ configured: true, path: "/snapshot.db", snapshot_date: "2026-12-10", published_at: null, fetched_at: null, row_count: 1, sha256: null, size_bytes: null, url: null, age_days: 0, stale: false, refresh_command: "pcbai parts update --force" });
    renderScreen();
    await waitFor(() =>
      expect(screen.getByTestId("gate-status")).toHaveTextContent("blocked"),
    );
    expect(screen.getByText("Pin not connected")).toBeInTheDocument();
    expect(screen.getByText("Connect the pin")).toBeInTheDocument();
    expect(screen.getByTestId("signoff-button")).toBeDisabled();
  });


  it("shows visual cards only for community or missing rotation corrections", async () => {
    const line = (designators: string[], value: string, footprint: string) => ({
      designators,
      value,
      footprint,
      lcsc: "C1",
      qty: 1,
      part: null,
      fit: { status: "fitted" as const, package_match: true, pin_count_match: null, rotation_correction_deg: null, offset_mm: null, notes: [], evidence: [] },
    });
    vi.mocked(api.getGate).mockResolvedValue({
      ...gateReport,
      blocking: [],
      status: "ready_for_signoff",
      bom: [
        line(["U1"], "AMS1117-3.3", "pcbai:SOT-223-3_TabPin2"),
        line(["D1"], "LED_red", "pcbai:LED_0603_1608Metric"),
      ],
      orientation_checks: [
        {
          designators: ["U1"],
          footprint: "SOT-223-3_TabPin2",
          correction_degrees: 180,
          correction_status: "verified",
          source: "human",
          verified_by: "Riyu",
          verified_at: "2026-12-10T00:00:00Z",
          visual_check_required: false,
        },
        {
          designators: ["D1"],
          footprint: "LED_0603_1608Metric",
          correction_degrees: null,
          correction_status: "none",
          source: "",
          verified_by: "",
          verified_at: "",
          visual_check_required: true,
        },
      ],
    });
    vi.mocked(api.getGateStatus).mockResolvedValue({ status: "ready_for_signoff", signed_off: false, invalidated_by: null });
    vi.mocked(api.getProject).mockResolvedValue({ path: "demo", name: "demo", kicad_version: 10, sch_path: "", pcb_path: "", pro_path: "", pcbai_yaml: {} });
    vi.mocked(api.getSnapshotStatus).mockResolvedValue({ configured: true, path: "/snapshot.db", snapshot_date: "2026-12-10", published_at: null, fetched_at: null, row_count: 1, sha256: null, size_bytes: null, url: null, age_days: 0, stale: false, refresh_command: "pcbai parts update --force" });

    renderScreen();

    await waitFor(() => expect(screen.getAllByTestId("pin1-card")).toHaveLength(1));
    expect(screen.getAllByText(/D1/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/U1/)).not.toBeInTheDocument();
  });


  it("shows and triggers one-click stale snapshot refresh", async () => {
    vi.mocked(api.getGate).mockResolvedValue({ ...gateReport, blocking: [], status: "ready_for_signoff" });
    vi.mocked(api.getGateStatus).mockResolvedValue({ status: "ready_for_signoff", signed_off: false, invalidated_by: null });
    vi.mocked(api.getProject).mockResolvedValue({ path: "demo", name: "demo", kicad_version: 10, sch_path: "", pcb_path: "", pro_path: "", pcbai_yaml: {} });
    vi.mocked(api.getSnapshotStatus).mockResolvedValue({ configured: true, path: "/snapshot.db", snapshot_date: "2026-11-01", published_at: null, fetched_at: null, row_count: 10, sha256: null, size_bytes: null, url: null, age_days: 39, stale: true, refresh_command: "pcbai parts update --force" });
    vi.mocked(api.refreshSnapshot).mockResolvedValue({ snapshot: "/snapshot.db", row_count: 10, published_at: null });

    renderScreen();

    const button = await screen.findByRole("button", { name: "Refresh parts snapshot" });
    expect(screen.getByTestId("snapshot-refresh-card")).toHaveTextContent("2026-11-01");
    fireEvent.click(button);
    await waitFor(() => expect(api.refreshSnapshot).toHaveBeenCalledTimes(1));
  });

  it("clears a prior release verdict when the gate is rerun", async () => {
    const readyGate = {
      ...gateReport,
      blocking: [],
      status: "ready_for_signoff" as const,
      artifacts: { gerbers_zip: "/demo.zip", bom_csv: "/bom.csv", cpl_csv: "/cpl.csv", manifest: "/manifest.json" },
    };
    vi.mocked(api.getGate).mockResolvedValue(readyGate);
    vi.mocked(api.getGateStatus).mockResolvedValue({ status: "ready_for_signoff", signed_off: false, invalidated_by: null });
    vi.mocked(api.getProject).mockResolvedValue({ path: "demo", name: "demo", kicad_version: 10, sch_path: "", pcb_path: "", pro_path: "", pcbai_yaml: {} });
    vi.mocked(api.getSnapshotStatus).mockResolvedValue({ configured: true, path: "/snapshot.db", snapshot_date: "2026-12-10", published_at: null, fetched_at: null, row_count: 1, sha256: null, size_bytes: null, url: null, age_days: 0, stale: false, refresh_command: "pcbai parts update --force" });
    vi.mocked(api.checkRelease).mockResolvedValue({ ok: true, path: "/release", errors: [], zip_check: { errors: [], layers: [], drill_files: [] } });
    vi.mocked(api.runGate).mockImplementation(() => new Promise(() => {}));

    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: "Check release package" }));
    await screen.findByText(/ready for JLCPCB upload/);
    fireEvent.click(screen.getByRole("button", { name: "Run gate / build artifacts" }));
    await waitFor(() => expect(screen.queryByTestId("release-check-result")).not.toBeInTheDocument());
  });

});
