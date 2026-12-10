import { useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";

export default function OpenInKiCad({ kind }: { kind: "schematic" | "board" }) {
  const project = useProject();
  const [path, setPath] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  if (!project) return null;

  async function reveal() {
    setError(null);
    try {
      const details = await api.getProject(project as string);
      setPath(kind === "schematic" ? details.sch_path : details.pcb_path);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "could not resolve project path");
    }
  }

  return (
    <div className="card card-compact">
      <div className="button-row">
        <button type="button" onClick={reveal}>Reveal KiCad path</button>
        <span className="muted">Wire/label edits belong in KiCad; save there and PCBai file-watch reloads the change.</span>
      </div>
      {path && (
        <p className="muted">
          <span className="path-label" title={path}>Local path hidden in the UI; hover to inspect it.</span>{" "}
          <button type="button" className="link-button" onClick={async () => { await navigator.clipboard.writeText(path); setCopied(true); }}>Copy path</button>
          {copied && <span role="status"> — copied</span>}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
