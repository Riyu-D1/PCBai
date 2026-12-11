import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { DesignGraph } from "../api/types";
import { Button } from "../ui/Button";
import { Input } from "../ui/controls";
import { Card } from "../ui/Card";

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

  const undo = useCallback(async () => {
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
  }, [project]);

  const runDrc = useCallback(async () => {
    setBusy(true);
    try {
      const result = await api.runDrc(project);
      setStatus(`DRC finished with exit ${result.exit_code}. Report path is available in the project artifacts.`);
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "DRC failed");
    } finally {
      setBusy(false);
    }
  }, [project]);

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
  }, [project, navigate, undo, runDrc]);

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
      <div className="rail-section"><Button type="button" onClick={() => setOpen(true)} aria-label="Open command palette">{navigator.platform.toLowerCase().includes("mac") ? "⌘K" : "Ctrl+K"} Command</Button></div>
      {open && (
        <div role="dialog" aria-label="Command palette" className="command-overlay" onClick={() => setOpen(false)}>
          <Card className="command-dialog" onClick={(event) => event.stopPropagation()}>
            <Input
              autoFocus
              aria-label="Project-wide find or command"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Find ref, value, or net — or choose a command"
              />

            {!query.trim() && (
              <div className="command-list">
                <Button type="button" disabled={busy} onClick={() => { setOpen(false); void undo(); }}><span>Undo last journal command</span><kbd>U</kbd></Button>
                <Button type="button" disabled={busy} onClick={() => { setOpen(false); void runDrc(); }}><span>Run DRC</span><kbd>D</kbd></Button>
                <Button type="button" onClick={() => { setOpen(false); navigate(`/project/${encodeURIComponent(project)}/gate`); }}><span>Open order gate</span><kbd>G</kbd></Button>
                <Button type="button" onClick={() => { setOpen(false); navigate(`/project/${encodeURIComponent(project)}/schematic`); }}><span>Open schematic</span></Button>
                <Button type="button" onClick={() => { setOpen(false); navigate(`/project/${encodeURIComponent(project)}/board`); }}><span>Open board</span></Button>
              </div>
            )}
            {query.trim() && (
              <div className="command-list">
                <strong>Components</strong>
                {results.components.length === 0 ? <p className="muted">No matching refs or values.</p> : results.components.map((row) => (
                  <Button type="button" key={row.ref} onClick={() => goComponent(row.ref)}>
                    <span>{row.ref}</span><span className="muted">{row.value}</span>
                  </Button>
                ))}
                <strong className="command-group-label">Nets</strong>
                {results.nets.length === 0 ? <p className="muted">No matching nets.</p> : results.nets.map((net) => (
                  <Button type="button" key={net} onClick={() => goNet(net)}><span>{net}</span></Button>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
      {status && <p role="status" className="toast ui-card">{status}</p>}
    </>
  );
}
