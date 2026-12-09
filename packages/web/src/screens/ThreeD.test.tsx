import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ThreeD from "./ThreeD";
import { ProjectContext } from "../App";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual<typeof import("../api/client")>("../api/client");
  return {
    ...actual,
    fetchAuthorized: vi.fn(),
    api: {
      ...actual.api,
      modelUrl: vi.fn(() => "/api/projects/demo/3d-model"),
      export3dModel: vi.fn(),
    },
  };
});

import { fetchAuthorized } from "../api/client";

describe("ThreeD screen", () => {
  it("shows an explicit missing-artifact state when board.glb does not exist", async () => {
    vi.mocked(fetchAuthorized).mockRejectedValue(new Error("asset request failed (404)"));
    render(
      <ProjectContext.Provider value="demo">
        <ThreeD />
      </ProjectContext.Provider>,
    );
    await waitFor(() => expect(screen.getByText("board.glb is missing")).toBeInTheDocument());
    expect(screen.getByText(/not fabricated/)).toBeInTheDocument();
  });
});
