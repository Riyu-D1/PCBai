import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useProject } from "../App";
import { useWorkspaceSelection } from "../workspaceSelection";
import { api } from "../api/client";
import type { DesignGraph } from "../api/types";
import KiCanvasEmbed from "../components/KiCanvasEmbed";
import OpenInKiCad from "../components/OpenInKiCad";
import { Async, EmptyState } from "../components/states";
import { useDebouncedValue } from "../useDebouncedValue";
import { useProjectEvents } from "../useProjectEvents";
import { useAutosave } from "../useAutosave";

type BoardCommand = { type: string; params: Record<string, unknown> };

export default function Board() {
  const project = useProject();
  const workspaceSelection = useWorkspaceSelection();
  const eventVersion = useProjectEvents(project);
  const [searchParams, setSearchParams] = useSearchParams();
  const graphRef = useRef<DesignGraph | null>(null);
  const selectionVersionRef = useRef(0);
  const [selectedRef, setSelectedRef] = useState<string | null>(null);
  const [hoveredFindingRef, setHoveredFindingRef] = useState<string | null>(null);
  const [x, setX] = useState(0);
  const [y, setY] = useState(0);
  const [rotation, setRotation] = useState(0);
  const [side, setSide] = useState<"Top" | "Bottom">("Top");
  const [originalX, setOriginalX] = useState(0);
  const [originalY, setOriginalY] = useState(0);
  const [originalRotation, setOriginalRotation] = useState(0);
  const [originalSide, setOriginalSide] = useState<"Top" | "Bottom">("Top");
  const [placementReady, setPlacementReady] = useState(false);
  const boardWasDirtyRef = useRef(false);
  const { saveDraft, restoreVersion, restoredDrafts, consumeRestoredDraft } = useAutosave();
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const viewerVersion = useDebouncedValue(`${eventVersion}-${reload}`, 200);

  useEffect(() => {
    function onJournalUndo(event: Event) {
      const detail = (event as CustomEvent<{ project?: string }>).detail;
      if (detail?.project !== project) return;
      void refreshPlacement(selectedRef);
      setReload((value) => value + 1);
    }
    window.addEventListener("pcbai:journal-undo", onJournalUndo);
    return () => window.removeEventListener("pcbai:journal-undo", onJournalUndo);
    // refreshPlacement is stable in practice but recreated with the component; re-registering the global listener every render would be worse.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project, selectedRef]);

  useEffect(() => {
    const sharedRef = workspaceSelection.selection.ref;
    if (sharedRef && sharedRef !== selectedRef) {
      void selectFootprint(sharedRef);
    } else if (!sharedRef && selectedRef) {
      setSelectedRef(null);
      populatePlacement(null, graphRef.current);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceSelection.selection.ref]);

  useEffect(() => {
    if (!project || restoreVersion === 0) return;
    const draft = restoredDrafts.board;
    if (!draft) return;
    let cancelled = false;
    (async () => {
      try {
        const graph = await api.getGraph(project);
        if (cancelled) return;
        graphRef.current = graph;
        setSelectedRef(draft.ref);
        workspaceSelection.selectComponent(draft.ref);
        populatePlacement(draft.ref, graph);
        setX(draft.x);
        setY(draft.y);
        setRotation(draft.rotation);
        setSide(draft.side);
        setPlacementReady(Boolean(draft.ref && graph.placements[draft.ref]));
        consumeRestoredDraft("board");
      } catch {
        if (!cancelled) setError("Recovery draft could not be read against the current board graph.");
      }
    })();
    return () => {
      cancelled = true;
    };
    // The restore effect must run only for an explicit restore version; re-running on every selection change would overwrite the user's edits.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project, restoreVersion]);

  useEffect(() => {
    if (!project) return;
    const dirty = Boolean(
      selectedRef &&
        placementReady &&
        (x !== originalX || y !== originalY || rotation !== originalRotation || side !== originalSide),
    );
    if (dirty) {
      boardWasDirtyRef.current = true;
      saveDraft("board", { ref: selectedRef, x, y, rotation, side });
    } else if (boardWasDirtyRef.current) {
      boardWasDirtyRef.current = false;
      saveDraft("board", null);
    }
  }, [project, selectedRef, placementReady, x, y, rotation, side, originalX, originalY, originalRotation, originalSide, saveDraft]);

  if (!project) return null;

  function populatePlacement(ref: string | null, graph: DesignGraph | null) {
    const placement = ref ? graph?.placements[ref] : undefined;
    const nextX = placement?.x_mm ?? 0;
    const nextY = placement?.y_mm ?? 0;
    const nextRotation = placement?.rotation_deg ?? 0;
    const nextSide = placement?.side ?? "Top";
    setX(nextX);
    setY(nextY);
    setRotation(nextRotation);
    setSide(nextSide);
    setOriginalX(nextX);
    setOriginalY(nextY);
    setOriginalRotation(nextRotation);
    setOriginalSide(nextSide);
    setPlacementReady(Boolean(ref && placement));
  }

  async function selectFootprint(ref: string | null) {
    const version = ++selectionVersionRef.current;
    setSelectedRef(ref);
    workspaceSelection.selectComponent(ref);
    populatePlacement(ref, graphRef.current);
    if (!ref || graphRef.current?.placements[ref] || !project) return;
    try {
      const graph = await api.getGraph(project);
      graphRef.current = graph;
      if (selectionVersionRef.current === version) populatePlacement(ref, graph);
    } catch {
      if (selectionVersionRef.current === version) setPlacementReady(false);
    }
  }

  async function refreshPlacement(ref: string | null) {
    if (!project || !ref) return;
    const graph = await api.getGraph(project);
    graphRef.current = graph;
    populatePlacement(ref, graph);
  }

  async function runDrcAfterEdit(prefix: string) {
    if (!project) return;
    try {
      const result = await api.runDrc(project);
      setMessage(`${prefix} Re-run DRC exit ${result.exit_code}. Fresh findings appear below.`);
    } catch (exc) {
      setMessage(`${prefix} The edit was journaled, but DRC could not be re-run: ${exc instanceof Error ? exc.message : "DRC failed"}`);
    }
  }

  async function applyBoardEdit(commands: BoardCommand[], prefix: string) {
    if (!project || commands.length === 0) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await api.applyCommands(project, commands, "human");
      await refreshPlacement(selectedRef);
      setReload((value) => value + 1);
      await runDrcAfterEdit(prefix);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "board edit failed");
    } finally {
      setBusy(false);
    }
  }

  async function applyMove() {
    if (!project || !selectedRef) return;
    const current = graphRef.current?.placements[selectedRef];
    const commands: BoardCommand[] = [];
    if (current && current.side !== side) {
      commands.push({ type: "flip_footprint", params: { ref: selectedRef } });
    }
    commands.push({ type: "move_footprint", params: { ref: selectedRef, x, y, rotation } });
    await applyBoardEdit(commands, "Placement edit applied through the command journal.");
  }

  async function nudge(dx: number, dy: number) {
    if (!selectedRef) return;
    const current = graphRef.current?.placements[selectedRef];
    const baseX = current?.x_mm ?? x;
    const baseY = current?.y_mm ?? y;
    const baseRotation = current?.rotation_deg ?? rotation;
    const nextX = Number((baseX + dx).toFixed(4));
    const nextY = Number((baseY + dy).toFixed(4));
    setX(nextX);
    setY(nextY);
    await applyBoardEdit(
      [{ type: "move_footprint", params: { ref: selectedRef, x: nextX, y: nextY, rotation: baseRotation } }],
      `Nudged ${selectedRef} by ${dx}, ${dy} mm.`,
    );
  }

  async function flipSelected() {
    if (!selectedRef) return;
    await applyBoardEdit([{ type: "flip_footprint", params: { ref: selectedRef } }], `Flipped ${selectedRef}.`);
  }

  async function rotateSelected(delta: number) {
    if (!selectedRef) return;
    await applyBoardEdit([{ type: "rotate_footprint", params: { ref: selectedRef, delta } }], `Rotated ${selectedRef} by ${delta}°.`);
  }

  async function rerunDrc() {
    if (!project) return;
    setError(null);
    setMessage(null);
    try {
      const result = await api.runDrc(project);
      setMessage(`kicad-cli DRC finished with exit ${result.exit_code}. Fresh findings appear below.`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "DRC failed");
    }
  }

  async function undoEdit() {
    if (!project) return;
    setError(null);
    setMessage(null);
    try {
      await api.undo(project);
      await refreshPlacement(selectedRef);
      setReload((value) => value + 1);
      setMessage("Last journal command undone.");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "undo failed");
    }
  }

  const viewerHighlightedRef = hoveredFindingRef ?? selectedRef;

  return (
    <div>
      <h1>Board</h1>
      <div className="split-view">
        <div className="viewer-column">
          <KiCanvasEmbed
            key={viewerVersion}
            kind="board"
            src={api.boardUrl(project)}
            selectedRef={viewerHighlightedRef}
            selectedNet={workspaceSelection.selection.net ?? searchParams.get("net")}
            onSelectRef={selectFootprint}
            onSelectNet={workspaceSelection.selectNet}
          />
          <p className="muted">Click a footprint in the viewer or choose one from the design graph. Every edit is an invertible journal command.</p>
        </div>
        <aside className="side-panel">
          <Async load={() => Promise.all([api.getGraph(project), api.getValidation(project)])} deps={[project, eventVersion, reload]}>
            {([graph, validation]) => {
              graphRef.current = graph;
              const placements = Object.values(graph.placements).sort((a, b) => a.ref.localeCompare(b.ref));
              const selected = selectedRef ? graph.placements[selectedRef] : undefined;
              if (selectedRef && selected && !placementReady) {
                queueMicrotask(() => populatePlacement(selectedRef, graph));
              }
              const requestedNet = searchParams.get("net");
              if (requestedNet && workspaceSelection.selection.net !== requestedNet) {
                queueMicrotask(() => {
                  workspaceSelection.selectNet(requestedNet);
                  const next = new URLSearchParams(searchParams);
                  next.delete("net");
                  setSearchParams(next, { replace: true });
                });
              }
              const effectiveNet = workspaceSelection.selection.net ?? requestedNet;
              const net = effectiveNet ? graph.nets[effectiveNet] : undefined;
              return (
                <div>
                  <OpenInKiCad kind="board" />
                  {effectiveNet && (
                    <div className="card" data-testid="net-find-result">
                      <strong>Net {effectiveNet}</strong>
                      {net ? <p className="muted">{net.pins.length} pins: {net.pins.slice(0, 10).map((pin) => `${pin.component_ref}.${pin.number}`).join(", ")}{net.pins.length > 10 ? "…" : ""}</p> : <p className="muted">No exact net match in the design graph.</p>}
                    </div>
                  )}
                  <div className="section-header">
                    <h2>Placements</h2>
                    <div className="button-row inline-actions">
                      <button type="button" onClick={rerunDrc}>Re-run DRC</button>
                      <button type="button" onClick={undoEdit}>Undo</button>
                    </div>
                  </div>
                  {placements.length === 0 ? (
                    <EmptyState title="No placed footprints" hint="The board file contains no footprint placements yet." />
                  ) : (
                    <select
                      aria-label="Footprint"
                      value={selectedRef ?? ""}
                      onChange={(event) => selectFootprint(event.target.value || null)}
                    >
                      <option value="">Select a footprint…</option>
                      {placements.map((placement) => (
                        <option key={placement.ref} value={placement.ref}>
                          {placement.ref} — {placement.x_mm.toFixed(2)}, {placement.y_mm.toFixed(2)}
                        </option>
                      ))}
                    </select>
                  )}
                  {selected && (
                    <div className="card" data-testid="placement-panel">
                      <h3>{selected.ref}</h3>
                      <label>X mm<input type="number" step="0.1" value={x} onChange={(e) => setX(Number(e.target.value))} /></label>
                      <label>Y mm<input type="number" step="0.1" value={y} onChange={(e) => setY(Number(e.target.value))} /></label>
                      <label>Rotation°<input type="number" step="1" value={rotation} onChange={(e) => setRotation(Number(e.target.value))} /></label>
                      <label>Side
                        <select value={side} onChange={(event) => setSide(event.target.value as "Top" | "Bottom")}>
                          <option>Top</option>
                          <option>Bottom</option>
                        </select>
                      </label>
                      <div className="button-row" aria-label="Nudge 0.1 mm">
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(-0.1, 0)}>← 0.1</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(0.1, 0)}>→ 0.1</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(0, -0.1)}>↑ 0.1</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(0, 0.1)}>↓ 0.1</button>
                      </div>
                      <div className="button-row" aria-label="Nudge 1 mm">
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(-1, 0)}>← 1</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(1, 0)}>→ 1</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(0, -1)}>↑ 1</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => nudge(0, 1)}>↓ 1</button>
                      </div>
                      <div className="button-row">
                        <button type="button" disabled={busy || !placementReady} onClick={applyMove}>Apply numeric edit</button>
                        <button type="button" disabled={busy || !placementReady} onClick={() => rotateSelected(90)}>Rotate 90°</button>
                        <button type="button" disabled={busy || !placementReady} onClick={flipSelected}>Flip</button>
                      </div>
                    </div>
                  )}
                  <h2>Findings</h2>
                  {validation.findings.length === 0 ? (
                    <EmptyState title="No current findings" hint="The lightweight validation pass reported no warnings." />
                  ) : (
                    <ul data-testid="board-findings">
                      {validation.findings.map((finding) => (
                        <li
                          key={finding.id}
                          onMouseEnter={() => finding.location?.ref && setHoveredFindingRef(finding.location.ref)}
                          onMouseLeave={() => setHoveredFindingRef(null)}
                          className={finding.location?.ref ? "clickable" : undefined}
                        >
                          <span className={`badge ${finding.severity}`}>{finding.severity}</span>{" "}
                          {finding.location?.ref ?? "project"}: {finding.message}
                        </li>
                      ))}
                    </ul>
                  )}
                  {message && <p role="status">{message}</p>}
                  {error && <p role="alert">{error}</p>}
                </div>
              );
            }}
          </Async>
        </aside>
      </div>
    </div>
  );
}
