import { FormEvent, useRef, useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import type { Component, DesignGraph, Finding, Part } from "../api/types";
import KiCanvasEmbed from "../components/KiCanvasEmbed";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";

function componentLcsc(component: Component): string {
  return component.fields.LCSC ?? component.fields["LCSC Part #"] ?? "";
}

function footprintPackageHint(footprintValue: string): string | undefined {
  const name = footprintValue.split(":").pop() ?? "";
  const imperial = name.match(/(?:^|_)(\d{4})(?:_|$)/);
  if (imperial) return imperial[1];
  return undefined;
}

type EditCommand = { type: string; params: Record<string, unknown> };

export default function Schematic() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const graphRef = useRef<DesignGraph | null>(null);
  const [selectedRef, setSelectedRef] = useState<string | null>(null);
  const [value, setValue] = useState("");
  const [footprint, setFootprint] = useState("");
  const [lcsc, setLcsc] = useState("");
  const [dnp, setDnp] = useState(false);
  const [originalValue, setOriginalValue] = useState("");
  const [originalFootprint, setOriginalFootprint] = useState("");
  const [originalLcsc, setOriginalLcsc] = useState("");
  const [originalDnp, setOriginalDnp] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<Part[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [alternatives, setAlternatives] = useState<Array<{ part: Part; approval: string }> | null>(null);
  const [reload, setReload] = useState(0);

  if (!project) return null;

  function populateComponent(ref: string | null, graph: DesignGraph | null) {
    const comp = ref ? graph?.components[ref] : undefined;
    const nextValue = comp?.value ?? "";
    const nextFootprint = comp?.schematic_footprint ?? comp?.footprint ?? "";
    const nextLcsc = comp ? componentLcsc(comp) : "";
    const nextDnp = comp?.dnp ?? false;
    setValue(nextValue);
    setFootprint(nextFootprint);
    setLcsc(nextLcsc);
    setDnp(nextDnp);
    setOriginalValue(nextValue);
    setOriginalFootprint(nextFootprint);
    setOriginalLcsc(nextLcsc);
    setOriginalDnp(nextDnp);
  }

  function selectComponent(ref: string | null) {
    setSelectedRef(ref);
    setAlternatives(null);
    setSearchResults(null);
    populateComponent(ref, graphRef.current);
  }

  async function refreshComponent(ref: string | null) {
    if (!project || !ref) return;
    const drafts = { value, footprint, lcsc, dnp };
    const dirty = {
      value: value !== originalValue,
      footprint: footprint !== originalFootprint,
      lcsc: lcsc !== originalLcsc,
      dnp: dnp !== originalDnp,
    };
    const graph = await api.getGraph(project);
    graphRef.current = graph;
    populateComponent(ref, graph);
    if (dirty.value) setValue(drafts.value);
    if (dirty.footprint) setFootprint(drafts.footprint);
    if (dirty.lcsc) setLcsc(drafts.lcsc);
    if (dirty.dnp) setDnp(drafts.dnp);
  }

  async function applyCommands(commands: EditCommand[], success: string) {
    if (!project) return;
    setError(null);
    setNotice(null);
    try {
      await api.applyCommands(project, commands, "human");
      setNotice(success);
      setReload((x) => x + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "edit failed");
    }
  }

  async function applyEdit(event: FormEvent) {
    event.preventDefault();
    if (!selectedRef) return;
    const commands: EditCommand[] = [
      ...(value !== originalValue
        ? [{ type: "set_value", params: { ref: selectedRef, value } }]
        : []),
      ...(footprint.trim() !== originalFootprint
        ? [{ type: "set_footprint", params: { ref: selectedRef, footprint: footprint.trim() } }]
        : []),
      ...(lcsc.trim() !== originalLcsc
        ? lcsc.trim()
          ? [{ type: "assign_lcsc", params: { ref: selectedRef, lcsc: lcsc.trim() } }]
          : [{ type: "clear_lcsc", params: { ref: selectedRef } }]
        : []),
      ...(dnp !== originalDnp
        ? [{ type: "set_dnp", params: { ref: selectedRef, dnp } }]
        : []),
    ];
    if (commands.length === 0) {
      setNotice("No changes to apply.");
      return;
    }
    await applyCommands(commands, "Edit applied through the command journal.");
    const normalizedFootprint = footprint.trim();
    const normalizedLcsc = lcsc.trim();
    setFootprint(normalizedFootprint);
    setLcsc(normalizedLcsc);
    setOriginalValue(value);
    setOriginalFootprint(normalizedFootprint);
    setOriginalLcsc(normalizedLcsc);
    setOriginalDnp(dnp);
  }

  async function searchParts(event: FormEvent) {
    event.preventDefault();
    if (!project || !searchQuery.trim()) return;
    setSearching(true);
    setError(null);
    try {
      setSearchResults(await api.searchParts(project, searchQuery.trim(), footprintPackageHint(footprint)));
    } catch (exc) {
      setSearchResults(null);
      setError(exc instanceof Error ? exc.message : "parts search failed");
    } finally {
      setSearching(false);
    }
  }

  async function assignPart(lcscPart: string) {
    if (!selectedRef) return;
    setLcsc(lcscPart);
    await applyCommands(
      [{ type: "assign_lcsc", params: { ref: selectedRef, lcsc: lcscPart } }],
      `Assigned ${lcscPart} to ${selectedRef}.`,
    );
    setOriginalLcsc(lcscPart);
  }

  async function swapToPart(part: Part) {
    if (!selectedRef) return;
    await applyCommands(
      [{ type: "swap_part", params: { ref: selectedRef, lcsc: part.lcsc } }],
      `Swapped ${selectedRef} to ${part.lcsc} through one journal command.`,
    );
    setLcsc(part.lcsc);
    setOriginalLcsc(part.lcsc);
    setAlternatives(null);
  }

  async function loadAlternatives(lineIndex: number) {
    if (!project) return;
    setError(null);
    setAlternatives(null);
    try {
      setAlternatives(await api.getAlternatives(project, lineIndex));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "could not load alternatives");
    }
  }

  async function undoEdit() {
    if (!project) return;
    setError(null);
    setNotice(null);
    try {
      await api.undo(project);
      await refreshComponent(selectedRef);
      setReload((value) => value + 1);
      setNotice("Last journal command undone.");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "undo failed");
    }
  }

  return (
    <div>
      <h1>Schematic</h1>
      <div className="split-view">
        <div>
          <KiCanvasEmbed
            key={`${eventVersion}-${reload}`}
            kind="schematic"
            src={api.schematicUrl(project)}
            filesSrc={api.schematicFilesUrl(project)}
            selectedRef={selectedRef}
            onSelectRef={selectComponent}
          />
          <p className="muted">Click a symbol in the viewer or choose one from the design graph. Structured edits are journaled and undoable.</p>
        </div>
        <aside className="side-panel">
          <Async load={() => Promise.all([api.getGraph(project), api.getValidation(project), api.getBom(project).catch(() => [])])} deps={[project, eventVersion, reload]}>
            {([graph, validation, bom]) => {
              graphRef.current = graph;
              const components = Object.values(graph.components).sort((a, b) => a.ref.localeCompare(b.ref));
              const selected = selectedRef ? graph.components[selectedRef] : undefined;
              const findings = selectedRef
                ? validation.findings.filter((finding: Finding) => finding.location?.ref === selectedRef)
                : [];
              const bomLineIndex = selectedRef ? bom.findIndex((line) => line.designators.includes(selectedRef)) : -1;
              const bomLine = bomLineIndex >= 0 ? bom[bomLineIndex] : undefined;
              const pinRows = selectedRef
                ? Object.values(graph.nets).flatMap((net) =>
                    net.pins
                      .filter((pin) => pin.component_ref === selectedRef)
                      .map((pin) => ({ pin, netName: net.name })),
                  ).sort((a, b) => a.pin.number.localeCompare(b.pin.number, undefined, { numeric: true }))
                : [];
              return (
                <div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <h2>Components</h2>
                    <button type="button" onClick={undoEdit}>Undo</button>
                  </div>
                  {components.length === 0 ? (
                    <EmptyState title="No schematic components" hint="This KiCad schematic has no parsed symbol instances yet." />
                  ) : (
                    <select
                      aria-label="Component"
                      value={selectedRef ?? ""}
                      onChange={(event) => selectComponent(event.target.value || null)}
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
                        <dt>In BOM</dt><dd>{selected.in_bom ? "yes" : "no"}</dd>
                        <dt>Current DNP</dt><dd>{selected.dnp ? "yes" : "no"}</dd>
                      </dl>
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
                        <label>Footprint<input value={footprint} onChange={(event) => setFootprint(event.target.value)} /></label>
                        <label>LCSC<input value={lcsc} onChange={(event) => setLcsc(event.target.value)} placeholder="C…" /></label>
                        <label><input type="checkbox" checked={dnp} onChange={(event) => setDnp(event.target.checked)} /> Do not populate</label>
                        <button type="submit">Apply structured edit</button>
                      </form>

                      <h3>Pins and nets</h3>
                      {pinRows.length === 0 ? (
                        <p className="muted">No connected PCB pads are recorded for this symbol.</p>
                      ) : (
                        <table>
                          <thead><tr><th>Pin</th><th>Name</th><th>Net</th></tr></thead>
                          <tbody>
                            {pinRows.map(({ pin, netName }) => (
                              <tr key={`${pin.number}-${netName}`}><td>{pin.number}</td><td>{pin.name || "—"}</td><td>{netName}</td></tr>
                            ))}
                          </tbody>
                        </table>
                      )}

                      <h3>Find and assign a part</h3>
                      <form onSubmit={searchParts} className="button-row">
                        <input aria-label="Part search" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} placeholder="Search supplier parts" />
                        <button type="submit" disabled={searching}>{searching ? "Searching…" : "Search"}</button>
                      </form>
                      {searchResults !== null && (
                        searchResults.length === 0 ? (
                          <p className="muted">No supplier parts matched that search.</p>
                        ) : (
                          <table data-testid="schematic-part-search">
                            <thead><tr><th>LCSC</th><th>Description</th><th>Stock</th><th></th></tr></thead>
                            <tbody>
                              {searchResults.map((part) => (
                                <tr key={part.lcsc}>
                                  <td>{part.lcsc}</td><td>{part.description || part.mpn}</td><td>{part.stock ?? "unknown"}</td>
                                  <td><button type="button" onClick={() => assignPart(part.lcsc)}>Assign</button></td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        )
                      )}

                      {bomLine && (
                        <div>
                          <div className="button-row">
                            <button type="button" onClick={() => loadAlternatives(bomLineIndex)}>Load alternatives</button>
                          </div>
                          {alternatives !== null && (
                            alternatives.length === 0 ? <p className="muted">No fitted alternatives are available for this BOM line.</p> : (
                              <table data-testid="schematic-alternatives">
                                <thead><tr><th>LCSC</th><th>Description</th><th>Stock</th><th></th></tr></thead>
                                <tbody>
                                  {alternatives.filter(({ part }) => part.lcsc !== bomLine.lcsc).map(({ part }) => (
                                    <tr key={part.lcsc}>
                                      <td>{part.lcsc}</td><td>{part.description || part.mpn}</td><td>{part.stock ?? "unknown"}</td>
                                      <td><button type="button" onClick={() => swapToPart(part)}>Swap</button></td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )
                          )}
                        </div>
                      )}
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
