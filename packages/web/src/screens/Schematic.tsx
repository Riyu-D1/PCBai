import { FormEvent, useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import type { Component, Finding } from "../api/types";
import KiCanvasEmbed from "../components/KiCanvasEmbed";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";

function componentLcsc(component: Component): string {
  return component.fields.LCSC ?? component.fields["LCSC Part #"] ?? "";
}

export default function Schematic() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const [selectedRef, setSelectedRef] = useState<string | null>(null);
  const [value, setValue] = useState("");
  const [lcsc, setLcsc] = useState("");
  const [originalValue, setOriginalValue] = useState("");
  const [originalLcsc, setOriginalLcsc] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  if (!project) return null;

  async function applyEdit(event: FormEvent) {
    event.preventDefault();
    if (!project || !selectedRef) return;
    setError(null);
    setNotice(null);
    try {
      const commands = [
        ...(value !== originalValue
          ? [{ type: "set_value", params: { ref: selectedRef, value } }]
          : []),
        ...(lcsc.trim() && lcsc.trim() !== originalLcsc
          ? [{ type: "assign_lcsc", params: { ref: selectedRef, lcsc: lcsc.trim() } }]
          : []),
      ];
      if (commands.length === 0) {
        setNotice("No changes to apply.");
        return;
      }
      await api.applyCommands(project, commands, "human");
      setOriginalValue(value);
      setOriginalLcsc(lcsc.trim());
      setNotice("Edit applied through the command journal.");
      setReload((x) => x + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "edit failed");
    }
  }

  return (
    <div>
      <h1>Schematic</h1>
      <div className="split-view">
        <div>
          <KiCanvasEmbed key={`${eventVersion}-${reload}`} kind="schematic" src={api.schematicUrl(project)} filesSrc={api.schematicFilesUrl(project)} />
          <p className="muted">
            KiCanvas selection callbacks are not available in this local embed, so choose a
            component from the real design graph below.
          </p>
        </div>
        <aside className="side-panel">
          <Async load={() => Promise.all([api.getGraph(project), api.getValidation(project), api.getBom(project).catch(() => [])])} deps={[project, eventVersion, reload]}>
            {([graph, validation, bom]) => {
              const components = Object.values(graph.components).sort((a, b) => a.ref.localeCompare(b.ref));
              const selected = selectedRef ? graph.components[selectedRef] : undefined;
              const findings = selectedRef
                ? validation.findings.filter((finding: Finding) => finding.location?.ref === selectedRef)
                : [];
              const bomLine = selectedRef ? bom.find((line) => line.designators.includes(selectedRef)) : undefined;
              return (
                <div>
                  <h2>Components</h2>
                  {components.length === 0 ? (
                    <EmptyState title="No schematic components" hint="This KiCad schematic has no parsed symbol instances yet." />
                  ) : (
                    <select
                      aria-label="Component"
                      value={selectedRef ?? ""}
                      onChange={(event) => {
                        const ref = event.target.value || null;
                        setSelectedRef(ref);
                        const comp = ref ? graph.components[ref] : undefined;
                        const nextValue = comp?.value ?? "";
                        const nextLcsc = comp ? componentLcsc(comp) : "";
                        setValue(nextValue);
                        setLcsc(nextLcsc);
                        setOriginalValue(nextValue);
                        setOriginalLcsc(nextLcsc);
                      }}
                    >
                      <option value="">Select a component…</option>
                      {components.map((component) => (
                        <option key={component.ref} value={component.ref}>
                          {component.ref} — {component.value || "no value"}
                        </option>
                      ))}
                    </select>
                  )}
                  {selected && (
                    <div className="card" data-testid="component-panel">
                      <h3>{selected.ref}</h3>
                      <dl>
                        <dt>Library</dt><dd>{selected.lib_id || "unknown"}</dd>
                        <dt>Footprint</dt><dd>{selected.footprint || "unassigned"}</dd>
                        <dt>DNP</dt><dd>{selected.dnp ? "yes" : "no"}</dd>
                      </dl>
                      {selected.fields.LCSC && <p>LCSC: {selected.fields.LCSC}</p>}
                      {bomLine?.part?.datasheet_url && <p><a href={bomLine.part.datasheet_url} target="_blank" rel="noreferrer">Part datasheet</a></p>}
                      {bomLine?.part?.source.fixture && <p className="muted">Part data is labelled fixture provenance, not live stock/pricing.</p>}
                      {findings.length > 0 && (
                        <div>
                          <strong>Findings</strong>
                          <ul>
                            {findings.map((finding) => <li key={finding.id}>{finding.severity}: {finding.message}</li>)}
                          </ul>
                        </div>
                      )}
                      <form onSubmit={applyEdit}>
                        <label>Value<input value={value} onChange={(event) => setValue(event.target.value)} /></label>
                        <label>LCSC<input value={lcsc} onChange={(event) => setLcsc(event.target.value)} placeholder="C…" /></label>
                        <button type="submit">Apply structured edit</button>
                      </form>
                      <p className="muted">DNP editing is not exposed because the current core command set has no invertible DNP command.</p>
                    </div>
                  )}
                  {notice && <p role="status">{notice}</p>}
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
