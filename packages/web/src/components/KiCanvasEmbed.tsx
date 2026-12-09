import { useEffect, useRef, useState } from "react";
import { EmptyState } from "./states";
import { storedToken } from "../api/client";

// KiCanvas is not published to npm; upstream distributes it as a browser
// script. For a local-first app we expect a copy at public/kicanvas/kicanvas.js
// (dropped in by the user or a future build step). If it is absent we show a
// clearly-labelled empty state rather than faking a board render.

interface Props {
  kind: "schematic" | "board";
  src: string;
}

const KICANVAS_SCRIPT = "/kicanvas/kicanvas.js";

function loadScript(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const defined = () => Boolean(customElements.get("kicanvas-embed"));
    const existing = document.querySelector(`script[src="${url}"]`);
    if (existing) {
      if (defined()) resolve();
      else reject(new Error("kicanvas custom element is unavailable"));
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

export default function KiCanvasEmbed({ kind, src }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "unavailable">(
    "loading",
  );

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    (async () => {
      try {
        await loadScript(KICANVAS_SCRIPT);
        if (cancelled || !hostRef.current) return;
        const token = storedToken();
        const asset = await fetch(src, {
          headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        });
        if (!asset.ok) throw new Error("asset load failed");
        objectUrl = URL.createObjectURL(await asset.blob());
        const embed = document.createElement("kicanvas-embed");
        embed.setAttribute("src", objectUrl);
        embed.setAttribute("controls", "basic");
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
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src]);

  if (status === "unavailable") {
    return (
      <EmptyState
        title={`${kind === "schematic" ? "Schematic" : "Board"} viewer unavailable`}
        hint="kicanvas is not bundled (it is not published to npm). Place the kicanvas browser build in packages/web/public/kicanvas/ to enable in-browser KiCad rendering."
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
