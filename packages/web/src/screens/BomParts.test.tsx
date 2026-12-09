import { render, screen, waitFor } from "@testing-library/react";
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
  });

  it("shows an empty state when there is no BOM", async () => {
    vi.mocked(api.getBom).mockResolvedValue([]);
    renderScreen();
    await waitFor(() =>
      expect(screen.getByTestId("empty-state")).toBeInTheDocument(),
    );
    expect(screen.getByText(/No BOM yet/)).toBeInTheDocument();
  });
});
