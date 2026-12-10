import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { DesignGraph } from "../api/types";

function isEditableTarget(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && Boolean(target.closest("input, textarea, select, [contenteditable='true']"));
}

export default function CommandPalette({ project }: { project: string }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [graph, setGraph] = useState<DesignGraph | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function undo() {
    setBusy(true);
    try {
      await api.undo(project);
      window.dispatchEvent(new CustomEvent("pcbai:journal-undo", { detail: { project } }));
      setStatus("Last journal command undone.");
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "Undo failed");
    } finally {
      setBusy(false);
    }
  }

  async function runDrc() {
    setBusy(true);
    try {
      const result = await api.runDrc(project);
      setStatus(`DRC finished with exit ${result.exit_code}; report: ${result.report}`);
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "DRC failed");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
        return;
      }
      if (event.key === "Escape") {
        setOpen(false);
        return;
      }
      if (event.repeat || isEditableTarget(event.target) || event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "u") {
        event.preventDefault();
        void undo();
      } else if (key === "d") {
        event.preventDefault();
        void runDrc();
      } else if (key === "g") {
        event.preventDefault();
        navigate(`/project/${encodeURIComponent(project)}/gate`);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [project, navigate]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    api.getGraph(project).then(setGraph).catch(() => setGraph(null));
  }, [open, project]);

  const results = useMemo(() => {
    if (!graph || !query.trim()) return { components: [], nets: [] } as { components: Array<{ ref: string; value: string }>; nets: string[] };
    const q = query.trim().toLowerCase();
    const components = Object.values(graph.components)
      .filter((component) => component.ref.toLowerCase().includes(q) || component.value.toLowerCase().includes(q))
      .slice(0, 8)
      .map((component) => ({ ref: component.ref, value: component.value }));
    const nets = Object.keys(graph.nets).filter((net) => net.toLowerCase().includes(q)).slice(0, 8);
    return { components, nets };
  }, [graph, query]);

  function goComponent(ref: string) {
    setOpen(false);
    navigate(`/project/${encodeURIComponent(project)}/schematic?ref=${encodeURIComponent(ref)}`);
  }

  function goNet(net: string) {
    setOpen(false);
    navigate(`/project/${encodeURIComponent(project)}/board?net=${encodeURIComponent(net)}`);
  }

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} style={{ margin: "0.4rem 0.6rem" }}>⌘K Command</button>
      {open && (
        <div role="dialog" aria-label="Command palette" style={{ position: "fixed", inset: 0, zIndex: 50, background: "rgba(0,0,0,0.45)" }} onClick={() => setOpen(false)}>
          <div className="card" style={{ maxWidth: 680, margin: "10vh auto", padding: "1rem" }} onClick={(event) => event.stopPropagation()}>
            <input
              autoFocus
              aria-label="Project-wide find or command"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Find ref, value, or net — or choose a command"
              style={{ width: "100%", fontSize: "1.05rem" }}
            />
            {!query.trim() && (
              <div style={{ marginTop: "0.75rem", display: "grid", gap: "0.35rem" }}>
                <button type="button" disabled={busy} onClick={() => { setOpen(false); void undo(); }}>Undo last journal command <span className="muted">U</span></button>
                <button type="button" disabled={busy} onClick={() => { setOpen(false); void runDrc(); }}>Run DRC <span className="muted">D</span></button>
                <button type="button" onClick={() => { setOpen(false); navigate(`/project/${encodeURIComponent(project)}/gate`); }}>Open order gate <span className="muted">G</span></button>
                <button type="button" onClick={() => { setOpen(false); navigate(`/project/${encodeURIComponent(project)}/schematic`); }}>Open schematic</button>
                <button type="button" onClick={() => { setOpen(false); navigate(`/project/${encodeURIComponent(project)}/board`); }}>Open board</button>
              </div>
            )}
            {query.trim() && (
              <div style={{ marginTop: "0.75rem" }}>
                <strong>Components</strong>
                {results.components.length === 0 ? <p className="muted">No matching refs or values.</p> : results.components.map((row) => (
                  <button type="button" key={row.ref} onClick={() => goComponent(row.ref)} style={{ display: "block", width: "100%", textAlign: "left", marginTop: "0.25rem" }}>
                    {row.ref} <span className="muted">{row.value}</span>
                  </button>
                ))}
                <strong style={{ display: "block", marginTop: "0.75rem" }}>Nets</strong>
                {results.nets.length === 0 ? <p className="muted">No matching nets.</p> : results.nets.map((net) => (
                  <button type="button" key={net} onClick={() => goNet(net)} style={{ display: "block", width: "100%", textAlign: "left", marginTop: "0.25rem" }}>{net}</button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
      {status && <p role="status" style={{ position: "fixed", right: 16, bottom: 16, zIndex: 60, maxWidth: 520 }} className="card">{status}</p>}
    </>
  );
}
