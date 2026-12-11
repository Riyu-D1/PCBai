import { FormEvent, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useProject } from "../App";
import { useWorkspaceSelection } from "../workspaceSelection";
import { api } from "../api/client";
import type { Component, DesignGraph, Finding, Part } from "../api/types";
import KiCanvasEmbed from "../components/KiCanvasEmbed";
import { Async, EmptyState } from "../components/states";
import { useDebouncedValue } from "../useDebouncedValue";
import { useProjectEvents } from "../useProjectEvents";
import OpenInKiCad from "../components/OpenInKiCad";
import { useAutosave } from "../useAutosave";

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
  const workspaceSelection = useWorkspaceSelection();
  const eventVersion = useProjectEvents(project);
  const [searchParams, setSearchParams] = useSearchParams();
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
  const viewerVersion = useDebouncedValue(`${eventVersion}-${reload}`, 200);
  const [addChoice, setAddChoice] = useState("");
  const [addRef, setAddRef] = useState("");
  const [importRef, setImportRef] = useState("");
  const [importLcsc, setImportLcsc] = useState("");
  const [importValue, setImportValue] = useState("");
  const [adding, setAdding] = useState(false);
  const schematicWasDirtyRef = useRef(false);
  const { saveDraft, restoreVersion, restoredDrafts, consumeRestoredDraft } = useAutosave();

  useEffect(() => {
    const sharedRef = workspaceSelection.selection.ref;
    if (sharedRef && sharedRef !== selectedRef) {
      selectComponent(sharedRef);
    } else if (!sharedRef && selectedRef) {
      setSelectedRef(null);
      populateComponent(null, graphRef.current);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceSelection.selection.ref]);

  useEffect(() => {
    if (!project || restoreVersion === 0) return;
    const draft = restoredDrafts.schematic;
    if (!draft) return;
    let cancelled = false;
    (async () => {
      try {
        const graph = await api.getGraph(project);
        if (cancelled) return;
        graphRef.current = graph;
        setSelectedRef(draft.ref);
        workspaceSelection.selectComponent(draft.ref);
        populateComponent(draft.ref, graph);
        setValue(draft.value);
        setFootprint(draft.footprint);
        setLcsc(draft.lcsc);
        setDnp(draft.dnp);
        setAlternatives(null);
        setSearchResults(null);
        consumeRestoredDraft("schematic");
      } catch {
        if (!cancelled) setError("Recovery draft could not be read against the current schematic graph.");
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
        (value !== originalValue || footprint !== originalFootprint || lcsc !== originalLcsc || dnp !== originalDnp),
    );
    if (dirty) {
      schematicWasDirtyRef.current = true;
      saveDraft("schematic", { ref: selectedRef, value, footprint, lcsc, dnp });
    } else if (schematicWasDirtyRef.current) {
      schematicWasDirtyRef.current = false;
      saveDraft("schematic", null);
    }
  }, [project, selectedRef, value, footprint, lcsc, dnp, originalValue, originalFootprint, originalLcsc, originalDnp, saveDraft]);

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
    workspaceSelection.selectComponent(ref);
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
      const response = await api.applyCommands(project, commands, "human");
      setNotice(success);
      setReload((x) => x + 1);
      return response;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "edit failed");
      // Command batches are applied in order and are not atomic as a whole;
      // reload so any successful earlier command is visible after a later failure.
      setReload((x) => x + 1);
    }
  }


  async function syncPcb() {
    if (!window.confirm("Sync PCB replaces existing segments and vias with a fresh whole-board autoroute. Continue?")) return;
    await applyCommands(
      [{ type: "sync_pcb", params: { route: true, router: "auto" } }],
      "Schematic connectivity synchronized into the PCB; routing result is in the journal.",
    );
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

  function suggestedRef(prefix: string, graph: DesignGraph): string {
    let highest = 0;
    for (const ref of Object.keys(graph.components)) {
      if (!ref.startsWith(prefix)) continue;
      const suffix = Number(ref.slice(prefix.length));
      if (Number.isFinite(suffix)) highest = Math.max(highest, suffix);
    }
    return `${prefix}${highest + 1}`;
  }

  async function addCatalogComponent(catalog: Array<{ lib_id: string; value: string; footprint: string; prefix: string; lcsc: string | null; mpn: string | null; dnp: boolean }>, graph: DesignGraph) {
    const row = catalog[Number(addChoice)];
    if (!row) {
      setError("Choose a library component first.");
      return;
    }
    const ref = (addRef || suggestedRef(row.prefix, graph)).trim().toUpperCase();
    if (!ref) return;
    setAdding(true);
    try {
      await applyCommands(
        [
          { type: "add_component", params: { ref, lib_id: row.lib_id, value: row.value, footprint: row.footprint.includes(":") ? row.footprint : `pcbai:${row.footprint}`, lcsc: row.lcsc, dnp: row.dnp, x: 120, y: 120, fields: row.lcsc && row.mpn ? { MPN: row.mpn } : {} } },
          { type: "sync_pcb", params: { route: true, router: "auto" } },
        ],
        `${ref} inserted, placed on the PCB, and synchronized. Finish wiring/labels in KiCad, then rerun PCB sync to reroute.`,
      );
      selectComponent(ref);
    } finally {
      setAdding(false);
    }
  }

  async function importAndAddLcsc(event: FormEvent) {
    event.preventDefault();
    if (!project) return;
    setAdding(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.addLcscComponent(project, { ref: importRef.trim(), lcsc: importLcsc.trim(), value: importValue.trim() || undefined, x: 140, y: 120 });
      setNotice(`${result.ref} imported from ${result.lcsc}, placed on the PCB, and synchronized. Finish wiring/labels in KiCad, then rerun PCB sync to reroute.`);
      setReload((value) => value + 1);
      selectComponent(result.ref);
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : "LCSC import failed";
      setError(message);
      if (message.includes("inserted in the schematic")) {
        selectComponent(importRef.trim().toUpperCase());
      }
      setReload((value) => value + 1);
    } finally {
      setAdding(false);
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
        <div className="viewer-column">
          <KiCanvasEmbed
            key={viewerVersion}
            kind="schematic"
            src={api.schematicUrl(project)}
            filesSrc={api.schematicFilesUrl(project)}
            selectedRef={selectedRef}
            onSelectRef={selectComponent}
          />
          <p className="muted">Click a symbol in the viewer or choose one from the design graph. Structured edits are journaled and undoable.</p>
        </div>
        <aside className="side-panel">
          <Async load={() => Promise.all([api.getGraph(project), api.getValidation(project), api.getBom(project).catch(() => []), api.getLibraryComponents(project)])} deps={[project, eventVersion, reload]}>
            {([graph, validation, bom, libraryCatalog]) => {
              graphRef.current = graph;
              const requestedRef = searchParams.get("ref");
              if (requestedRef && graph.components[requestedRef] && selectedRef !== requestedRef) {
                queueMicrotask(() => {
                  selectComponent(requestedRef);
                  const next = new URLSearchParams(searchParams);
                  next.delete("ref");
                  setSearchParams(next, { replace: true });
                });
              }
              const draftsDirty = value !== originalValue || footprint !== originalFootprint || lcsc !== originalLcsc || dnp !== originalDnp;
              const selectedComponent = selectedRef ? graph.components[selectedRef] : undefined;
              if (selectedComponent && !draftsDirty) {
                const nextLcsc = componentLcsc(selectedComponent);
                const nextFootprint = selectedComponent.schematic_footprint ?? selectedComponent.footprint ?? "";
                if (selectedComponent.value !== value || nextFootprint !== footprint || nextLcsc !== lcsc || selectedComponent.dnp !== dnp) {
                  queueMicrotask(() => populateComponent(selectedRef, graph));
                }
              }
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
                  <OpenInKiCad kind="schematic" />
                  <details className="card card-compact">
                    <summary><strong>Add component</strong></summary>
                    <p className="muted">Insertion places the footprint on the PCB, synchronizes pad nets, and replaces existing copper with a fresh whole-board autoroute. Wire/label edits are intentionally done in KiCad; rerun PCB sync after those edits to reroute.</p>
                    <label>From tested block library parts</label>
                    <div className="button-row">
                      <select aria-label="Library component" value={addChoice} onChange={(event) => {
                        setAddChoice(event.target.value);
                        const row = libraryCatalog[Number(event.target.value)];
                        if (row) setAddRef(suggestedRef(row.prefix, graph));
                      }}>
                        <option value="">Choose component…</option>
                        {libraryCatalog.map((row, index) => (
                          <option key={`${row.lib_id}-${row.value}-${index}`} value={index}>{row.prefix} · {row.value} · {row.source_blocks[0]}{row.lcsc ? ` · ${row.lcsc}` : ""}</option>
                        ))}
                      </select>
                      <input aria-label="New reference" value={addRef} onChange={(event) => setAddRef(event.target.value)} placeholder="R12" className="field-short" />
                      <button type="button" disabled={adding || addChoice === ""} onClick={() => addCatalogComponent(libraryCatalog, graph)}>{adding ? "Adding…" : "Add"}</button>
                    </div>
                    <form onSubmit={importAndAddLcsc} className="form-spaced">
                      <label>From LCSC number through external easyeda2kicad importer</label>
                      <div className="button-row">
                        <input aria-label="LCSC import reference" value={importRef} onChange={(event) => setImportRef(event.target.value)} placeholder="U9" className="field-short" />
                        <input aria-label="LCSC number" value={importLcsc} onChange={(event) => setImportLcsc(event.target.value)} placeholder="C25804" />
                        <input aria-label="LCSC imported value" value={importValue} onChange={(event) => setImportValue(event.target.value)} placeholder="Value (optional)" />
                        <button type="submit" disabled={adding || !importRef.trim() || !importLcsc.trim()}>{adding ? "Importing…" : "Import + add"}</button>
                      </div>
                    </form>
                  </details>
                  <div className="section-header">
                    <h2>Components</h2>
                    <div className="button-row">
                      <button type="button" onClick={syncPcb}>Sync PCB</button>
                      <button type="button" onClick={undoEdit}>Undo</button>
                    </div>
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
