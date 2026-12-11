import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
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

import { api, fetchAuthorized } from "../api/client";

describe("ThreeD screen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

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

  it("remounts the 3D viewer host after exporting a missing GLB", async () => {
    vi.mocked(fetchAuthorized)
      .mockRejectedValueOnce(new Error("asset request failed (404)"))
      .mockImplementationOnce(() => new Promise<Response>(() => {}));
    vi.mocked(api.export3dModel).mockResolvedValue({ artifact: "board.glb", exists: true });
    render(
      <ProjectContext.Provider value="demo">
        <ThreeD />
      </ProjectContext.Provider>,
    );
    await waitFor(() => expect(screen.getByText("board.glb is missing")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Export board.glb with kicad-cli" }));
    await waitFor(() => expect(api.export3dModel).toHaveBeenCalledWith("demo"));
    await waitFor(() => expect(screen.getByTestId("three-loading")).toBeInTheDocument());
    await waitFor(() => expect(fetchAuthorized).toHaveBeenCalledTimes(2));
  });

});
