import { act, render, waitFor } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import KiCanvasEmbed from "./KiCanvasEmbed";

const fakeViewers: Record<string, any> = {};

class FakeKiCanvasEmbed extends HTMLElement {
  connectedCallback() {
    const shadow = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    window.setTimeout(() => {
      shadow.innerHTML = "";
      for (const [kind, tag] of [["board", "kc-board-app"], ["schematic", "kc-schematic-app"]]) {
        const app = document.createElement(tag) as any;
        app.viewer = fakeViewers[kind];
        shadow.appendChild(app);
      }
    }, 0);
  }
}

function makeViewer(kind: "board" | "schematic") {
  const listeners: Record<string, EventListener> = {};
  const grown = { w: 100, h: 50, grow: vi.fn((amount: number) => ({ w: 100, h: 50, amount })) };
  return {
    kind,
    listeners,
    document: {},
    loaded: { isOpen: true, then: (resolve: (value: boolean) => unknown) => Promise.resolve(true).then(resolve) },
    viewport: { camera: { bbox: null as unknown } },
    layers: { by_name: vi.fn(() => ({ bbox: grown })) },
    grown,
    select: vi.fn((item: unknown) => {
      listeners["kicanvas:select"]?.({ detail: { item: typeof item === "string" ? { reference: item } : null } } as CustomEvent);
    }),
    draw: vi.fn(),
    zoom_to_board: vi.fn(),
    addEventListener: vi.fn((type: string, listener: EventListener) => {
      listeners[type] = listener;
    }),
    removeEventListener: vi.fn(),
  };
}

beforeAll(() => {
  if (!customElements.get("kicanvas-embed")) {
    customElements.define("kicanvas-embed", FakeKiCanvasEmbed);
  }
  if (!document.querySelector('script[src="/kicanvas/kicanvas.js"]')) {
    const script = document.createElement("script");
    script.setAttribute("src", "/kicanvas/kicanvas.js");
    document.head.appendChild(script);
  }
});

beforeEach(() => {
  fakeViewers.board = makeViewer("board");
  fakeViewers.schematic = makeViewer("schematic");
  vi.stubGlobal("fetch", vi.fn(async () => ({
    ok: true,
    text: async () => "(kicad_pcb)",
  })));
});


async function emitViewerLoad(kind: "board" | "schematic") {
  await waitFor(() => expect(fakeViewers[kind].listeners["kicanvas:load"]).toBeTruthy(), { timeout: 1000 });
  await act(async () => {
    fakeViewers[kind].listeners["kicanvas:load"]?.({ type: "kicanvas:load" } as Event);
  });
}

describe("KiCanvasEmbed viewer bridge", () => {
  it("fits board objects, forwards clicked footprint refs, and applies external selection", async () => {
    const onSelectRef = vi.fn();
    render(<KiCanvasEmbed kind="board" src="/board" selectedRef="R1" onSelectRef={onSelectRef} />);
    await emitViewerLoad("board");

    await waitFor(() => expect(fakeViewers.board.zoom_to_board).toHaveBeenCalled(), { timeout: 1000 });
    expect(fakeViewers.board.draw).toHaveBeenCalled();
    await waitFor(() => expect(fakeViewers.board.select).toHaveBeenCalledWith("R1"));

    fakeViewers.board.listeners["kicanvas:select"]?.({ detail: { item: { reference: "U1" } } } as CustomEvent);
    expect(onSelectRef).toHaveBeenCalledWith("U1");
  });

  it("forwards clicked copper net selections to the workspace", async () => {
    const onSelectNet = vi.fn();
    render(<KiCanvasEmbed kind="board" src="/board" selectedRef={null} selectedNet={null} onSelectNet={onSelectNet} />);
    await emitViewerLoad("board");

    fakeViewers.board.listeners["kicanvas:select"]?.({ detail: { item: { net: "+3V3" } } } as CustomEvent);

    expect(onSelectNet).toHaveBeenCalledWith("+3V3");
  });

  it("highlights a selected board net by name and clears it", async () => {
    fakeViewers.board.highlight_net = vi.fn();
    fakeViewers.board.loaded = { isOpen: false };
    const view = render(<KiCanvasEmbed kind="board" src="/board" selectedRef={null} selectedNet="GND" />);
    await waitFor(() => expect(fakeViewers.board.listeners["kicanvas:load"]).toBeTruthy(), { timeout: 1000 });
    expect(fakeViewers.board.highlight_net).not.toHaveBeenCalled();
    await emitViewerLoad("board");

    await waitFor(() => expect(fakeViewers.board.highlight_net).toHaveBeenCalledWith("GND"));

    view.rerender(<KiCanvasEmbed kind="board" src="/board" selectedRef={null} selectedNet={null} />);

    await waitFor(() => expect(fakeViewers.board.highlight_net).toHaveBeenCalledWith(null));
  });

  it("marks the host when KiCanvas finishes loading", async () => {
    const view = render(<KiCanvasEmbed kind="board" src="/board" />);
    await emitViewerLoad("board");

    await waitFor(() => expect(view.container.querySelector('[data-testid="board-viewer"]')).toHaveAttribute("data-kicanvas-loaded", "true"));
  });

  it("does not clear inspector state for programmatic highlight misses", async () => {
    const onSelectRef = vi.fn();
    const view = render(<KiCanvasEmbed kind="board" src="/board" selectedRef="R1" onSelectRef={onSelectRef} />);
    await waitFor(() => expect(fakeViewers.board.select).toHaveBeenCalledWith("R1"));
    onSelectRef.mockClear();

    view.rerender(<KiCanvasEmbed kind="board" src="/board" selectedRef={null} onSelectRef={onSelectRef} />);

    await waitFor(() => expect(fakeViewers.board.select).toHaveBeenCalledWith(null));
    expect(onSelectRef).not.toHaveBeenCalled();
  });

  it("falls back to interactive objects when board outline zoom is empty", async () => {
    fakeViewers.board.zoom_to_board.mockImplementation(() => {
      fakeViewers.board.viewport.camera.bbox = { w: 0, h: 0 };
    });
    render(<KiCanvasEmbed kind="board" src="/board" />);
    await emitViewerLoad("board");

    await waitFor(() => expect(fakeViewers.board.viewport.camera.bbox).toEqual({ w: 100, h: 50, amount: 8 }), { timeout: 1000 });
  });

  it("fits schematic object bounds rather than the worksheet", async () => {
    render(<KiCanvasEmbed kind="schematic" src="/schematic" selectedRef={null} />);
    await emitViewerLoad("schematic");

    await waitFor(() => expect(fakeViewers.schematic.viewport.camera.bbox).toEqual({ w: 100, h: 50, amount: 8 }), { timeout: 1000 });
    expect(fakeViewers.schematic.zoom_to_board).not.toHaveBeenCalled();
    expect(fakeViewers.schematic.select).toHaveBeenCalledWith(null);
  });

  it("waits for the schematic viewer load barrier before fitting object bounds", async () => {
    let resolveLoaded!: (value: boolean) => void;
    const loadedPromise = new Promise<boolean>((resolve) => {
      resolveLoaded = resolve;
    });
    const loaded = { isOpen: false, then: loadedPromise.then.bind(loadedPromise) };
    fakeViewers.schematic.loaded = loaded;
    render(<KiCanvasEmbed kind="schematic" src="/schematic" selectedRef={null} />);

    await waitFor(() => expect(fakeViewers.schematic.addEventListener).toHaveBeenCalledWith("kicanvas:select", expect.any(Function)), { timeout: 1000 });
    await new Promise((resolve) => window.setTimeout(resolve, 170));
    expect(fakeViewers.schematic.viewport.camera.bbox).toBeNull();

    loaded.isOpen = true;
    await act(async () => {
      resolveLoaded(true);
      fakeViewers.schematic.listeners["kicanvas:load"]?.(new Event("kicanvas:load"));
    });

    await waitFor(() => expect(fakeViewers.schematic.viewport.camera.bbox).toEqual({ w: 100, h: 50, amount: 8 }), { timeout: 1000 });
  });
});
