import { useEffect, useRef, useState } from "react";
import { EmptyState } from "./states";
import { storedToken } from "../api/client";

// KiCanvas is not published to npm; upstream distributes it as a browser
// script in packages/web/public/kicanvas/. Inline kicanvas-source children
// preserve the .kicad_sch/.kicad_pcb filename that KiCanvas needs to detect
// the document type; blob URLs do not.

interface Props {
  kind: "schematic" | "board";
  src: string;
  filesSrc?: string;
  selectedRef?: string | null;
  selectedNet?: string | null;
  onSelectRef?: (ref: string | null) => void;
  onSelectNet?: (net: string | null) => void;
}

interface BBoxLike {
  w: number;
  h: number;
  grow(amount: number): BBoxLike;
}

interface ViewerLike {
  document?: unknown;
  loaded?: { isOpen?: boolean; then?: Promise<boolean>["then"] };
  viewport?: { camera: { bbox: BBoxLike } };
  layers?: { by_name(name: string): { bbox?: BBoxLike } | undefined };
  select(item: string | null): void;
  highlight_net?(net: number | string | null): void;
  draw(): void;
  zoom_to_board?: () => void;
  addEventListener(type: string, listener: EventListener, options?: AddEventListenerOptions): void;
  removeEventListener(type: string, listener: EventListener): void;
}

interface ViewerFile {
  name: string;
  content: string;
}

const KICANVAS_SCRIPT = window.pcbaiDesktop?.isDesktop ? "kicanvas/kicanvas.js" : "/kicanvas/kicanvas.js";

function loadScript(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const defined = () => Boolean(customElements.get("kicanvas-embed"));
    const existing = document.querySelector(`script[src="${url}"]`);
    if (existing) {
      if (defined()) {
        resolve();
      } else {
        customElements.whenDefined("kicanvas-embed").then(
          () => resolve(),
          () => reject(new Error("kicanvas custom element is unavailable")),
        );
      }
      return;
    }
    const script = document.createElement("script");
    script.src = url;
    script.type = "module";
    script.onload = () => {
      if (defined()) {
        resolve();
        return;
      }
      const timeout = new Promise<never>((_, timeoutReject) =>
        window.setTimeout(() => timeoutReject(new Error("kicanvas custom element did not register")), 1500),
      );
      Promise.race([customElements.whenDefined("kicanvas-embed"), timeout]).then(() => resolve(), reject);
    };
    script.onerror = () => reject(new Error("script load failed"));
    document.head.appendChild(script);
  });
}


function selectionRef(item: unknown): string | null {
  if (!item || typeof item !== "object") return null;
  const reference = (item as { reference?: unknown }).reference;
  return typeof reference === "string" && reference && reference !== "?" ? reference : null;
}

function selectionNet(item: unknown): string | null {
  if (!item || typeof item !== "object") return null;
  const candidate = item as { netname?: unknown; net?: unknown };
  if (typeof candidate.netname === "string" && candidate.netname) return candidate.netname;
  if (typeof candidate.net === "string" && candidate.net) return candidate.net;
  if (candidate.net && typeof candidate.net === "object") {
    const name = (candidate.net as { name?: unknown }).name;
    if (typeof name === "string" && name) return name;
  }
  return null;
}

function fitViewerToObjects(viewer: ViewerLike, kind: "schematic" | "board") {
  if (!viewer.viewport?.camera) return;
  const fitInteractive = () => {
    const interactive = viewer.layers?.by_name(":Interactive");
    const bbox = interactive?.bbox;
    if (bbox && bbox.w > 0 && bbox.h > 0 && viewer.viewport?.camera) {
      viewer.viewport.camera.bbox = bbox.grow(Math.max(5, Math.max(bbox.w, bbox.h) * 0.08));
    }
  };
  if (kind === "board" && viewer.zoom_to_board) {
    viewer.zoom_to_board();
    const cameraBox = viewer.viewport.camera.bbox;
    if (!cameraBox || cameraBox.w <= 0 || cameraBox.h <= 0) fitInteractive();
  } else {
    fitInteractive();
  }
  viewer.draw();
}

function viewerFromEmbed(embed: HTMLElement, kind: "schematic" | "board"): ViewerLike | null {
  try {
    const app = embed.shadowRoot?.querySelector(kind === "board" ? "kc-board-app" : "kc-schematic-app");
    const viewer = (app as { viewer?: ViewerLike } | null)?.viewer;
    return viewer && typeof viewer.addEventListener === "function" ? viewer : null;
  } catch {
    return null;
  }
}

export default function KiCanvasEmbed({ kind, src, filesSrc, selectedRef, selectedNet, onSelectRef, onSelectNet }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const onSelectRefCallback = useRef(onSelectRef);
  const onSelectNetCallback = useRef(onSelectNet);
  const programmaticSelectRef = useRef(false);
  onSelectRefCallback.current = onSelectRef;
  onSelectNetCallback.current = onSelectNet;
  const [viewer, setViewer] = useState<ViewerLike | null>(null);
  const [viewerLoadVersion, setViewerLoadVersion] = useState(0);
  const [status, setStatus] = useState<"loading" | "ready" | "unavailable">(
    "loading",
  );

  useEffect(() => {
    let cancelled = false;
    let retry = 0;
    let detach: (() => void) | null = null;
    const host = hostRef.current;
    host?.removeAttribute("data-kicanvas-loaded");
    setViewerLoadVersion(0);
    (async () => {
      try {
        await loadScript(KICANVAS_SCRIPT);
        if (cancelled || !hostRef.current) return;
        const token = storedToken();
        const authHeaders = token ? { Authorization: `Bearer ${token}` } : undefined;
        let files: ViewerFile[];
        if (kind === "schematic" && filesSrc) {
          const asset = await fetch(filesSrc, { headers: authHeaders });
          if (!asset.ok) throw new Error("asset load failed");
          const payload = await asset.json();
          files = payload?.data?.files;
          if (!Array.isArray(files) || files.length === 0) throw new Error("schematic file list is empty");
        } else {
          const asset = await fetch(src, { headers: authHeaders });
          if (!asset.ok) throw new Error("asset load failed");
          files = [
            {
              name: kind === "schematic" ? "project.kicad_sch" : "project.kicad_pcb",
              content: await asset.text(),
            },
          ];
        }
        const embed = document.createElement("kicanvas-embed");
        embed.setAttribute("controls", "basic");
        // KiCanvas's focus overlay is useful on public embeds but intercepts every
        // click here before the canvas can pick the object underneath it.
        embed.setAttribute("controlslist", "nooverlay");
        embed.setAttribute("zoom", "objects");
        for (const file of files) {
          const source = document.createElement("kicanvas-source");
          source.setAttribute("name", file.name);
          source.textContent = file.content;
          embed.appendChild(source);
        }
        embed.style.width = "100%";
        embed.style.height = "100%";
        hostRef.current.innerHTML = "";
        hostRef.current.appendChild(embed);

        const connect = (attempt = 0) => {
          if (cancelled) return;
          const nextViewer = viewerFromEmbed(embed, kind);
          if (!nextViewer) {
            if (attempt < 100) retry = window.setTimeout(() => connect(attempt + 1), 50);
            return;
          }
          let zoomed = false;
          const zoom = () => {
            if (zoomed || !nextViewer.viewport?.camera) return;
            zoomed = true;
            fitViewerToObjects(nextViewer, kind);
          };
          if (kind === "board") {
            // KiCanvas normally opens a disambiguation menu because a pad hit is
            // both a footprint and a net. Product selection needs a single click,
            // so the first hit (the footprint layer) wins here.
            (nextViewer as ViewerLike & { contextMenuCallback?: unknown }).contextMenuCallback = null;
          }
          const selectListener = (event: Event) => {
            if (programmaticSelectRef.current) return;
            const item = (event as CustomEvent).detail?.item;
            const ref = selectionRef(item);
            if (ref) {
              onSelectRefCallback.current?.(ref);
            } else {
              const net = selectionNet(item);
              if (net) {
                onSelectNetCallback.current?.(net);
              } else {
                onSelectRefCallback.current?.(null);
              }
            }
          };
          nextViewer.addEventListener("kicanvas:select", selectListener);
          const zoomWhenObjectsExist = (attempt = 0) => {
            if (cancelled || zoomed) return;
            const bbox = nextViewer.layers?.by_name?.(":Interactive")?.bbox;
            if (bbox && bbox.w > 0 && bbox.h > 0) {
              zoom();
            } else if (attempt < 100) {
              retry = window.setTimeout(() => zoomWhenObjectsExist(attempt + 1), 50);
            }
          };
          const initialZoom = () => {
            if (kind === "board") {
              retry = window.setTimeout(zoom, 150);
            } else {
              zoomWhenObjectsExist();
            }
          };
          const loadListener = () => {
            host?.setAttribute("data-kicanvas-loaded", "true");
            setViewerLoadVersion((version) => version + 1);
            window.setTimeout(initialZoom, 0);
          };
          nextViewer.addEventListener("kicanvas:load", loadListener);
          const loaded = nextViewer.loaded;
          if (loaded?.isOpen) {
            loadListener();
          } else if (loaded && typeof loaded.then === "function") {
            void Promise.resolve(loaded).then(loadListener, () => {});
          } else {
            initialZoom();
          }
          detach = () => {
            nextViewer.removeEventListener("kicanvas:select", selectListener);
            nextViewer.removeEventListener("kicanvas:load", loadListener);
          };
          setViewer(nextViewer);
        };
        connect();
        if (!cancelled) setStatus("ready");
      } catch {
        if (!cancelled) setStatus("unavailable");
      }
    })();
    return () => {
      cancelled = true;
      window.clearTimeout(retry);
      detach?.();
      host?.removeAttribute("data-kicanvas-loaded");
      setViewer(null);
    };
  }, [kind, src, filesSrc]);

  useEffect(() => {
    if (!viewer || viewerLoadVersion === 0 || selectedRef === undefined) return;
    programmaticSelectRef.current = true;
    let highlightTimeout: number | undefined;
    try {
      if (kind === "board" && selectedNet !== undefined) {
        if (selectedNet && !selectedRef) {
          viewer.select(null);
          // KiCanvas uses one overlay for footprint selection and net highlight.
          // Its selection repaint is deferred, so the net repaint must be queued
          // after that clear instead of being erased by it.
          highlightTimeout = window.setTimeout(() => {
            try {
              viewer.highlight_net?.(selectedNet);
            } catch {
              // A net can disappear while an edit is being reloaded; the inspector remains authoritative.
            }
          }, 0);
        } else {
          viewer.highlight_net?.(null);
          viewer.select(selectedRef);
        }
      } else {
        viewer.select(selectedRef);
      }
    } catch {
      // A ref can disappear while an edit is being reloaded; the inspector remains authoritative.
    } finally {
      programmaticSelectRef.current = false;
    }
    return () => {
      if (highlightTimeout !== undefined) window.clearTimeout(highlightTimeout);
    };
  }, [viewer, viewerLoadVersion, kind, selectedRef, selectedNet]);

  if (status === "unavailable") {
    return (
      <EmptyState
        title={`${kind === "schematic" ? "Schematic" : "Board"} viewer unavailable`}
        hint="The bundled KiCanvas viewer could not load or render this KiCad document. The raw file remains available through the project API; this empty state is not a substitute render."
      />
    );
  }
  return (
    <div className="kicanvas-shell">
      {status === "loading" && (
        <div className="state-box" data-testid="viewer-loading">
          Loading viewer…
        </div>
      )}
      <div
        ref={hostRef}
        className={`viewer-frame${status === "ready" ? "" : " is-hidden"}`}
        data-testid={`${kind}-viewer`}
      />
    </div>
  );
}
