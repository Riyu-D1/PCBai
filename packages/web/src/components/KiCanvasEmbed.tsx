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
}

interface ViewerFile {
  name: string;
  content: string;
}

const KICANVAS_SCRIPT = "/kicanvas/kicanvas.js";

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

export default function KiCanvasEmbed({ kind, src, filesSrc }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "unavailable">(
    "loading",
  );

  useEffect(() => {
    let cancelled = false;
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
        if (!cancelled) setStatus("ready");
      } catch {
        if (!cancelled) setStatus("unavailable");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [src, filesSrc]);

  if (status === "unavailable") {
    return (
      <EmptyState
        title={`${kind === "schematic" ? "Schematic" : "Board"} viewer unavailable`}
        hint="The bundled KiCanvas viewer could not load or render this KiCad document. The raw file remains available through the project API; this empty state is not a substitute render."
      />
    );
  }
  return (
    <div>
      {status === "loading" && (
        <div className="state-box" data-testid="viewer-loading">
          Loading viewer…
        </div>
      )}
      <div
        ref={hostRef}
        className="viewer-frame"
        data-testid={`${kind}-viewer`}
        style={{ display: status === "ready" ? "block" : "none" }}
      />
    </div>
  );
}
