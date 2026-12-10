import { useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import type { BomLine, FitResult, Part } from "../api/types";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";

function bestPrice(tiers: { qty: number; usd: number }[]): string {
  if (tiers.length === 0) return "not priced";
  const sorted = [...tiers].sort((a, b) => a.qty - b.qty);
  return `$${sorted[0].usd.toFixed(4)} @${sorted[0].qty}`;
}

function provenance(part: Part | null): string {
  if (!part) return "—";
  const fixture = part.source.fixture ? "fixture provenance" : part.source.provider;
  if (!part.source.fixture && part.source.snapshot_date) {
    return `${fixture} · snapshot ${part.source.snapshot_date}`;
  }
  return `${fixture} · fetched ${new Date(part.source.fetched_at).toLocaleDateString()}`;
}

export default function BomParts() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const [selectedLine, setSelectedLine] = useState<number | null>(null);
  const [selectedBomLine, setSelectedBomLine] = useState<BomLine | null>(null);
  const [alternatives, setAlternatives] = useState<Array<{ part: Part; fit: FitResult; approval: string }> | null>(null);
  const [drawerError, setDrawerError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [showUnfittedOnly, setShowUnfittedOnly] = useState(false);

  if (!project) return null;

  async function openAlternatives(index: number, line: BomLine) {
    if (!project) return;
    setSelectedLine(index);
    setSelectedBomLine(line);
    setAlternatives(null);
    setDrawerError(null);
    try {
      const loaded = await api.getAlternatives(project, index);
      setAlternatives(loaded.filter(({ part }) => part.lcsc !== line.lcsc));
    } catch (exc) {
      setDrawerError(exc instanceof Error ? exc.message : "could not load alternatives");
    }
  }

  async function approveSwap(line: BomLine, lcsc: string) {
    if (!project) return;
    setDrawerError(null);
    setNotice(null);
    try {
      await api.applyCommands(
        project,
        line.designators.map((ref) => ({ type: "assign_lcsc", params: { ref, lcsc } })),
        "human",
      );
      setNotice(`Approved swap intent applied: ${line.designators.join(", ")} now reference ${lcsc}.`);
      setSelectedLine(null);
      setReload((value) => value + 1);
    } catch (exc) {
      setDrawerError(exc instanceof Error ? exc.message : "swap approval failed");
    }
  }

  return (
    <div>
      <h1>BOM &amp; Parts</h1>
      <Async load={() => api.getBom(project)} deps={[project, eventVersion, reload]}>
        {(bom) => {
          const rows = bom
            .map((line, originalIndex) => ({ line, originalIndex }))
            .filter(({ line }) => !showUnfittedOnly || line.fit.status !== "fitted");
          return bom.length === 0 ? (
            <EmptyState
              title="No BOM yet"
              hint="The schematic has no orderable components, or parts fitting has not been run. No sample parts are fabricated here."
            />
          ) : (
            <div>
              <label style={{ display: "block", marginBottom: "0.75rem" }}>
                <input type="checkbox" checked={showUnfittedOnly} onChange={(event) => setShowUnfittedOnly(event.target.checked)} /> Show unfitted/problem lines only
              </label>
              {notice && <p role="status">{notice}</p>}
              <div className="table-scroll"><table data-testid="bom-table">
                <thead>
                  <tr>
                    <th>Designators</th>
                    <th>Value</th>
                    <th>Footprint</th>
                    <th>LCSC</th>
                    <th>Qty</th>
                    <th>Fit</th>
                    <th>Stock</th>
                    <th>Class</th>
                    <th>Unit price</th>
                    <th>Provenance</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map(({ line, originalIndex }) => (
                    <tr key={originalIndex}>
                      <td>{line.designators.join(", ")}</td>
                      <td>{line.value}</td>
                      <td>{line.footprint}</td>
                      <td>{line.lcsc ?? "unfitted"}</td>
                      <td>{line.qty}</td>
                      <td>
                        <span className={`badge ${line.fit.status === "fitted" ? "info" : "warning"}`}>
                          {line.fit.status}
                        </span>
                        {line.fit.status !== "fitted" && line.fit.notes.length > 0 && (
                          <div className="muted" style={{ fontSize: "0.75rem", maxWidth: "16rem" }}>{line.fit.notes[0]}</div>
                        )}
                      </td>
                      <td>{line.part?.stock != null ? line.part.stock : "unknown"}</td>
                      <td>{line.part?.library_type ?? "—"}</td>
                      <td>{line.part ? bestPrice(line.part.price_tiers) : "—"}</td>
                      <td>{provenance(line.part)}</td>
                      <td><button type="button" onClick={() => openAlternatives(originalIndex, line)}>Alternatives</button></td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
              {rows.length === 0 && <EmptyState title="No unfitted lines" hint="Every BOM line is currently fitted according to the available provider data." />}
            </div>
          );
        }}
      </Async>
      {selectedLine !== null && (
        <div className="drawer" data-testid="alternatives-drawer">
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <h2>Alternatives</h2>
            <button type="button" onClick={() => setSelectedLine(null)}>Close</button>
          </div>
          <p className="muted">Alternatives are proposals only until approved; approval writes journal commands and never silently mutates files.</p>
          {drawerError && <p role="alert">{drawerError}</p>}
          {alternatives === null && !drawerError ? (
            <div className="state-box">Loading provider alternatives…</div>
          ) : alternatives?.length === 0 ? (
            <EmptyState title="No fitted alternatives" hint="The configured provider returned no electrically/package-compatible candidates. This is an honest empty result, not generated sample data." />
          ) : (
            <table>
              <thead><tr><th>LCSC</th><th>Description</th><th>Package</th><th>Stock</th><th>Class</th><th>Provenance</th><th></th></tr></thead>
              <tbody>
                {alternatives?.map(({ part }) => (
                  <tr key={part.lcsc}>
                    <td>{part.lcsc}</td>
                    <td>{part.description || part.mpn}</td>
                    <td>{part.package}</td>
                    <td>{part.stock ?? "unknown"}</td>
                    <td>{part.library_type}</td>
                    <td>{provenance(part)}</td>
                    <td>
                      {selectedBomLine && <button type="button" onClick={() => approveSwap(selectedBomLine, part.lcsc)}>Approve swap</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
