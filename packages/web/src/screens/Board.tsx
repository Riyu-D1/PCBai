import { useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import KiCanvasEmbed from "../components/KiCanvasEmbed";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";

export default function Board() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const [selectedRef, setSelectedRef] = useState<string | null>(null);
  const [x, setX] = useState(0);
  const [y, setY] = useState(0);
  const [rotation, setRotation] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  if (!project) return null;

  async function move(commandType = "move_footprint", deltaDeg?: number) {
    if (!project || !selectedRef) return;
    setError(null);
    setMessage(null);
    try {
      const params = commandType === "move_footprint"
        ? { ref: selectedRef, x, y, rotation }
        : { ref: selectedRef, delta_deg: deltaDeg };
      await api.applyCommands(project, [{ type: commandType, params }], "human");
      setMessage("Board edit applied through the command journal.");
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "board edit failed");
    }
  }

  async function rerunDrc() {
    if (!project) return;
    setError(null);
    setMessage(null);
    try {
      const result = await api.runDrc(project);
      setMessage(`kicad-cli DRC finished with exit ${result.exit_code}; report: ${result.report}`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "DRC failed");
    }
  }

  return (
    <div>
      <h1>Board</h1>
      <div className="split-view">
        <div>
          <KiCanvasEmbed key={`${eventVersion}-${reload}`} kind="board" src={api.boardUrl(project)} />
          <p className="muted">The viewer is read-only; placement edits use invertible journal commands.</p>
        </div>
        <aside className="side-panel">
          <Async load={() => Promise.all([api.getGraph(project), api.getValidation(project)])} deps={[project, eventVersion, reload]}>
            {([graph, validation]) => {
              const placements = Object.values(graph.placements).sort((a, b) => a.ref.localeCompare(b.ref));
              const selected = selectedRef ? graph.placements[selectedRef] : undefined;
              return (
                <div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <h2>Placements</h2>
                    <button type="button" onClick={rerunDrc}>Re-run DRC</button>
                  </div>
                  {placements.length === 0 ? (
                    <EmptyState title="No placed footprints" hint="The board file contains no footprint placements yet." />
                  ) : (
                    <select
                      aria-label="Footprint"
                      value={selectedRef ?? ""}
                      onChange={(event) => {
                        const ref = event.target.value || null;
                        setSelectedRef(ref);
                        const placement = ref ? graph.placements[ref] : undefined;
                        setX(placement?.x_mm ?? 0);
                        setY(placement?.y_mm ?? 0);
                        setRotation(placement?.rotation_deg ?? 0);
                      }}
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
                      <p>{selected.side} · rotation {selected.rotation_deg}°</p>
                      <label>X mm<input type="number" step="0.1" value={x} onChange={(e) => setX(Number(e.target.value))} /></label>
                      <label>Y mm<input type="number" step="0.1" value={y} onChange={(e) => setY(Number(e.target.value))} /></label>
                      <label>Rotation°<input type="number" step="1" value={rotation} onChange={(e) => setRotation(Number(e.target.value))} /></label>
                      <div className="button-row">
                        <button type="button" onClick={() => setX((v) => v - 0.5)}>← 0.5</button>
                        <button type="button" onClick={() => setX((v) => v + 0.5)}>→ 0.5</button>
                        <button type="button" onClick={() => setY((v) => v - 0.5)}>↑ 0.5</button>
                        <button type="button" onClick={() => setY((v) => v + 0.5)}>↓ 0.5</button>
                      </div>
                      <div className="button-row">
                        <button type="button" onClick={() => move()}>Apply move</button>
                        <button type="button" onClick={() => move("rotate_footprint", 90)}>Rotate +90°</button>
                        <button type="button" onClick={() => move("rotate_footprint", 180)}>Rotate 180°</button>
                      </div>
                      <p className="muted">True layer flipping is not exposed because the current core command set implements position/rotation, not footprint side inversion.</p>
                    </div>
                  )}
                  <h2>Findings</h2>
                  {validation.findings.length === 0 ? (
                    <EmptyState title="No current findings" hint="The lightweight validation pass reported no warnings." />
                  ) : (
                    <ul data-testid="board-findings">
                      {validation.findings.map((finding) => (
                        <li key={finding.id}>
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
