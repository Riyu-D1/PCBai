import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import OrderGate from "./OrderGate";
import { ProjectContext } from "../App";
import type { GateReport } from "../api/types";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual("../api/client");
  return {
    ...actual,
    api: { getGate: vi.fn(), getGateStatus: vi.fn(), signGate: vi.fn(), getProject: vi.fn(), saveVisualCheck: vi.fn() },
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
    renderScreen();
    await waitFor(() =>
      expect(screen.getByTestId("gate-status")).toHaveTextContent("blocked"),
    );
    expect(screen.getByText("Pin not connected")).toBeInTheDocument();
    expect(screen.getByText("Connect the pin")).toBeInTheDocument();
    expect(screen.getByTestId("signoff-button")).toBeDisabled();
  });
});
