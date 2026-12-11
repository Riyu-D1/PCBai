import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import BrowserPanel from "./BrowserPanel";
import type { DesignGraph, Project, ValidationReport } from "../api/types";
import { WorkspaceSelectionContext } from "../workspaceSelection";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual("../api/client");
  return {
    ...actual,
    api: { getGraph: vi.fn(), getValidation: vi.fn() },
  };
});

import { api } from "../api/client";

const project: Project = {
  id: "demo-id",
  path: "/tmp/demo",
  name: "demo",
  kicad_version: 10,
  sch_path: "/tmp/demo/demo.kicad_sch",
  pcb_path: "/tmp/demo/demo.kicad_pcb",
  pro_path: "/tmp/demo/demo.kicad_pro",
  pcbai_yaml: {},
};

const graph: DesignGraph = {
  components: {
    R1: { ref: "R1", value: "10k", lib_id: "Device:R", footprint: "pcbai:R_0603", dnp: false, in_bom: true, in_pos: true, fields: {}, sch_uuid: null, pcb_uuid: null },
  },
  nets: {
    GND: { name: "GND", pins: [], netclass: "Power" },
  },
  placements: {},
  source_files: ["/tmp/demo/demo.kicad_sch"],
};

const validation: ValidationReport = {
  project: "demo",
  generated_at: "2026-12-11T00:00:00Z",
  findings: [{
    id: "finding-1",
    severity: "warning",
    rule: "erc",
    message: "Example finding",
    location: { ref: "R1", net: null, x: null, y: null, layer: null },
    evidence: [],
    confidence: "high",
    fix_hint: null,
    source: "kicad_erc",
  }],
};

afterEach(() => vi.clearAllMocks());

describe("CAD browser panel", () => {
  it("lists design objects and updates the shared workspace selection", async () => {
    vi.mocked(api.getGraph).mockResolvedValue(graph);
    vi.mocked(api.getValidation).mockResolvedValue(validation);
    const selectComponent = vi.fn();
    const selectNet = vi.fn();
    render(
      <MemoryRouter initialEntries={["/project/demo/schematic"]}>
        <WorkspaceSelectionContext.Provider value={{ selection: { ref: null, net: null }, selectComponent, selectNet, clearSelection: vi.fn() }}>
          <BrowserPanel projectKey="demo-id" project={project} eventVersion={0} />
        </WorkspaceSelectionContext.Provider>
      </MemoryRouter>,
    );

    const component = await screen.findByRole("button", { name: /R1.*10k/ });
    fireEvent.click(component);
    expect(selectComponent).toHaveBeenCalledWith("R1");

    fireEvent.click(screen.getByRole("button", { name: /GND.*0 pins/ }));
    expect(selectNet).toHaveBeenCalledWith("GND");

    fireEvent.click(screen.getByRole("button", { name: /warning: erc/ }));
    expect(selectComponent).toHaveBeenCalledWith("R1");
    await waitFor(() => expect(screen.getByText(/shared across Schematic/)).toBeInTheDocument());
  });
});
