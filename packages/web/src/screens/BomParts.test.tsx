import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import BomParts from "./BomParts";
import type { BomLine } from "../api/types";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual("../api/client");
  return {
    ...actual,
    api: {
      getBom: vi.fn(),
      getAlternatives: vi.fn(),
      applyCommands: vi.fn(),
    },
  };

});

import { api } from "../api/client";

const fittedLine: BomLine = {
  designators: ["R1", "R2"],
  value: "10k",
  footprint: "R_0603",
  lcsc: "C25804",
  qty: 2,
  part: {
    lcsc: "C25804",
    mpn: "RC0603FR-0710KL",
    manufacturer: "Yageo",
    description: "10k resistor",
    package: "0603",
    category: "Resistors",
    library_type: "Basic",
    stock: 1000000,
    price_tiers: [{ qty: 1, usd: 0.0012 }],
    datasheet_url: null,
    pin_count: 2,
    source: { provider: "fixture", fetched_at: "2026-01-01T00:00:00Z", url: null, snapshot_date: null, fixture: true },
  },
  fit: {
    status: "fitted",
    package_match: true,
    pin_count_match: true,
    rotation_correction_deg: 0,
    offset_mm: null,
    notes: [],
    evidence: [],
  },
};

function renderScreen() {
  return render(
    <MemoryRouter initialEntries={["/project/demo/bom"]}>
      <Routes>
        <Route path="/project/:name/bom" element={<BomPartsWrapper />} />
      </Routes>
    </MemoryRouter>,
  );
}

import { ProjectContext } from "../App";
function BomPartsWrapper() {
  return (
    <ProjectContext.Provider value="demo">
      <BomParts />
    </ProjectContext.Provider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("BomParts screen", () => {
  it("renders BOM rows with real data", async () => {
    vi.mocked(api.getBom).mockResolvedValue([fittedLine]);
    renderScreen();
    await waitFor(() => expect(screen.getByText("R1, R2")).toBeInTheDocument());
    expect(screen.getByText("C25804")).toBeInTheDocument();
    expect(screen.getByText("fitted")).toBeInTheDocument();
    expect(screen.getByText("1000000")).toBeInTheDocument();
    expect(screen.getByText(/fixture provenance/)).toBeInTheDocument();
  });


  it("labels snapshot prices with the snapshot date", async () => {
    const snapshotLine: BomLine = {
      ...fittedLine,
      part: {
        ...fittedLine.part!,
        source: { provider: "snapshot-sqlite", fetched_at: "2026-12-10T06:31:26Z", url: null, snapshot_date: "2026-12-10", fixture: false },
      },
    };
    vi.mocked(api.getBom).mockResolvedValue([snapshotLine]);
    renderScreen();
    await waitFor(() => expect(screen.getByText("R1, R2")).toBeInTheDocument());
    expect(screen.getByText(/snapshot-sqlite · snapshot 2026-12-10/)).toBeInTheDocument();
  });

  it("shows an empty state when there is no BOM", async () => {
    vi.mocked(api.getBom).mockResolvedValue([]);
    renderScreen();
    await waitFor(() =>
      expect(screen.getByTestId("empty-state")).toBeInTheDocument(),
    );
    expect(screen.getByText(/No BOM yet/)).toBeInTheDocument();
  });

  it("opens alternatives and approves a swap through commands", async () => {
    vi.mocked(api.getBom).mockResolvedValue([fittedLine]);
    const alternativePart = { ...fittedLine.part!, lcsc: "C12345" };
    vi.mocked(api.getAlternatives).mockResolvedValue([
      { part: fittedLine.part!, fit: fittedLine.fit, approval: "proposed_only" },
      { part: alternativePart, fit: fittedLine.fit, approval: "proposed_only" },
    ]);
    vi.mocked(api.applyCommands).mockResolvedValue({ applied: 2, entries: [] });
    renderScreen();
    await waitFor(() => expect(screen.getByText("Alternatives")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Alternatives"));
    await waitFor(() => expect(screen.getByTestId("alternatives-drawer")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Approve swap"));
    await waitFor(() => expect(api.applyCommands).toHaveBeenCalledWith(
      "demo",
      [
        { type: "assign_lcsc", params: { ref: "R1", lcsc: "C12345" } },
        { type: "assign_lcsc", params: { ref: "R2", lcsc: "C12345" } },
      ],
      "human",
    ));
  });

});
