import { useEffect, useRef, useState } from "react";
import { useProject } from "../App";
import { api, ApiError, fetchAuthorized } from "../api/client";
import { Async, EmptyState } from "../components/states";
import type { BomLine } from "../api/types";
import { useProjectEvents } from "../useProjectEvents";

function ArtifactLink({ project, kind, label }: { project: string; kind: string; label: string }) {
  const [error, setError] = useState<string | null>(null);
  async function download() {
    setError(null);
    try {
      const res = await fetchAuthorized(api.artifactUrl(project, kind));
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = kind;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "artifact download failed");
    }
  }
  return (
    <span>
      <button type="button" className="link-button" onClick={download}>{label}</button>
      {error && <span role="alert"> — {error}</span>}
    </span>
  );
}

function PinOneImage({ project, reference }: { project: string; reference: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    fetchAuthorized(api.pin1Url(project, reference))
      .then(async (res) => {
        objectUrl = URL.createObjectURL(await res.blob());
        if (!cancelled) setUrl(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setUrl(null);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [project, reference]);
  if (!url) return null;
  return (
    <img
      src={url}
      alt={`Generated pin-1 orientation artifact for ${reference}`}
      className="pin1-image"
    />
  );
}


type ReleaseCheckResult = { ok: boolean; path: string; errors: string[] };

function needsPinOneCheck(line: BomLine): boolean {
  return /LED|diode|tantalum|electrolytic|SOIC|SOT|QFN|QFP|LQFP|\bIC\b|\bU\d+\b/i.test(`${line.designators.join(" ")} ${line.value} ${line.footprint}`);
}

export default function OrderGate() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const [signer, setSigner] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [refreshingSnapshot, setRefreshingSnapshot] = useState(false);
  const [releaseCheck, setReleaseCheck] = useState<ReleaseCheckResult | null>(null);
  const [checkingRelease, setCheckingRelease] = useState(false);
  const releaseCheckGeneration = useRef(0);
  if (!project) return null;


  async function runGate() {
    if (!project) return;
    releaseCheckGeneration.current += 1;
    setReleaseCheck(null);
    setError(null);
    setMessage(null);
    try {
      await api.runGate(project);
      setMessage("Gate re-run finished; artifacts are generated only when unblocked.");
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "gate run failed");
    }
  }

  async function markCheck(ref: string, status: string) {
    if (!project) return;
    setError(null);
    try {
      await api.saveVisualCheck(project, ref, status);
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "visual check save failed");
    }
  }

  async function checkRelease() {
    if (!project) return;
    setError(null);
    setReleaseCheck(null);
    const generation = releaseCheckGeneration.current;
    setCheckingRelease(true);
    try {
      const result = await api.checkRelease(project);
      if (generation === releaseCheckGeneration.current) setReleaseCheck(result);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "release check failed");
    } finally {
      setCheckingRelease(false);
    }
  }

  async function refreshSnapshot() {
    setError(null);
    setMessage(null);
    setRefreshingSnapshot(true);
    try {
      const result = await api.refreshSnapshot();
      setMessage(`Parts snapshot refreshed (${result.row_count.toLocaleString()} rows). Re-run the gate to use the new rows.`);
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "snapshot refresh failed");
    } finally {
      setRefreshingSnapshot(false);
    }
  }

  async function sign() {
    if (!project || !signer.trim()) return;
    setError(null);
    setMessage(null);
    try {
      await api.signGate(project, signer.trim());
      setMessage(`Signed off by ${signer.trim()}.`);
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "signoff failed");
    }
  }

  return (
    <div>
      <div className="section-header">
        <h1>Order gate</h1>
        <button type="button" onClick={runGate}>Run gate / build artifacts</button>
      </div>
      <Async load={() => Promise.all([
        api.getGate(project).catch((exc) => {
          if (exc instanceof ApiError && exc.status === 404) return null;
          throw exc;
        }),
        api.getGateStatus(project).catch(() => null),
        api.getProject(project),
        api.getSnapshotStatus().catch(() => null),
      ])} deps={[project, eventVersion, reload]}>
        {([gate, gateStatus, projectDetails, snapshotStatus]) => {
          if (!gate) {
            return (
              <div>
                <EmptyState title="Order gate has not been run" hint="Run the gate to evaluate ERC/DRC, schematic/layout parity, BOM orderability, and artifact readiness." />
                {error && <p role="alert">{error}</p>}
              </div>
            );
          }
          const blocked = gate.status === "blocked" || gate.blocking.length > 0 || gate.unfitted.length > 0;
          return (
            <div>
              {gateStatus?.invalidated_by && (
                <div className="card invalidation" role="alert">
                  Sign-off invalidated: {gateStatus.invalidated_by}. Re-run checks and sign again.
                </div>
              )}
              {snapshotStatus && (snapshotStatus.stale || !snapshotStatus.configured) && (
                <div className="card" data-testid="snapshot-refresh-card">
                  <strong>{snapshotStatus.configured ? "Parts snapshot is stale" : "No parts snapshot is cached"}</strong>
                  <p className="muted">
                    {snapshotStatus.configured
                      ? `Snapshot date: ${snapshotStatus.snapshot_date ?? "unknown"}; age: ${snapshotStatus.age_days == null ? "unknown" : `${Math.floor(snapshotStatus.age_days)} days`}. Stock and prices may have changed. Refreshing downloads hundreds of MB.`
                      : "The first gate run can download the dated public snapshot, or refresh it explicitly here. The download is hundreds of MB."}
                  </p>
                  <button type="button" onClick={refreshSnapshot} disabled={refreshingSnapshot}>
                    {refreshingSnapshot ? "Refreshing snapshot…" : "Refresh parts snapshot"}
                  </button>
                </div>
              )}
              <div className="card">
                <span className={`badge ${gate.status}`} data-testid="gate-status">
                  {gate.status.replace(/_/g, " ")}
                </span>
                <p>
                  ERC: {gate.erc.errors} errors / {gate.erc.warnings} warnings ·
                  DRC: {gate.drc.errors} errors / {gate.drc.warnings} warnings ·
                  Parity: {gate.parity.errors} errors
                </p>
                <p>
                  Stock ok: {gate.stock_ok ? "yes" : "no"} · Unfitted lines:{" "}
                  {gate.unfitted.length} · Extended parts: {gate.extended_part_count}
                </p>
                {gate.estimated_parts_cost ? (
                  <p>
                    Estimated parts cost: {gate.estimated_parts_cost.usd != null ? `$${gate.estimated_parts_cost.usd.toFixed(2)}` : "not estimated"}
                    {" "}({gate.estimated_parts_cost.qty} boards, {gate.estimated_parts_cost.source})
                  </p>
                ) : (
                  <p>Estimated parts cost: not estimated — no documented source data is available.</p>
                )}
              </div>

              <div className="card">
                <div className="section-header">
                  <h2>Artifacts</h2>
                  <button type="button" onClick={checkRelease} disabled={checkingRelease || !gate.artifacts.manifest}>
                    {checkingRelease ? "Checking release…" : "Check release package"}
                  </button>
                </div>
                {releaseCheck && (
                  <p role="status" data-testid="release-check-result">
                    {releaseCheck.ok
                      ? `Release package ready for JLCPCB upload: ${releaseCheck.path}`
                      : `Release package is not ready: ${releaseCheck.errors[0] ?? "unknown validation error"}`}
                  </p>
                )}
                {Object.values(gate.artifacts).some(Boolean) ? (
                  <ul className="artifact-list">
                    {gate.artifacts.gerbers_zip && <li><ArtifactLink project={project} kind="gerbers_zip" label="Gerbers zip" /></li>}
                    {gate.artifacts.bom_csv && <li><ArtifactLink project={project} kind="bom_csv" label="JLC BOM CSV" /></li>}
                    {gate.artifacts.cpl_csv && <li><ArtifactLink project={project} kind="cpl_csv" label="JLC CPL CSV" /></li>}
                    {gate.artifacts.manifest && <li><ArtifactLink project={project} kind="manifest" label="Manifest" /></li>}
                  </ul>
                ) : (
                  <EmptyState title="No release artifacts" hint="Artifacts are produced only when the gate is not blocked." />
                )}
              </div>

              <div className="card">
                <h2>Pin-1 / polarity visual checks</h2>
                <p className="muted">These are generated PCB pad-outline orientation artifacts, not supplier preview images or image analysis. Compare them with the JLCPCB assembly preview before ordering; toggles persist a human inspection decision to pcbai.yaml.</p>
                {(() => {
                  const orientationFor = (line: BomLine) =>
                    gate.orientation_checks.find((check) => check.designators.some((ref) => line.designators.includes(ref)));
                  const lines = gate.bom.filter((line) => {
                    if (!needsPinOneCheck(line)) return false;
                    const orientation = orientationFor(line);
                    return !orientation || orientation.visual_check_required;
                  });
                  if (lines.length === 0) {
                    return <EmptyState title="No visual pin-1 checks required" hint="Every polarized or pin-1-sensitive BOM line either has a human-verified rotation correction or did not match the conservative heuristic." />;
                  }
                  const checks = ((projectDetails.pcbai_yaml.gate as Record<string, unknown> | undefined)?.visual_checks ?? {}) as Record<string, { status?: string }>;
                  return lines.map((line) => (
                    <div className="card" key={line.designators.join(",")} data-testid="pin1-card">
                      <strong>{line.designators.join(", ")}</strong> — {line.value} · {line.footprint}
                      <div className="muted">
                        rotation correction: {orientationFor(line)?.correction_status === "community" ? "community (unverified)" : "none"}
                      </div>
                      <div className="pin1-list">
                        {line.designators.map((ref) => (
                          <div className="pin1-entry" key={ref}>
                            <PinOneImage project={project} reference={ref} />
                            <div className="pin1-controls">
                              <strong>{ref}</strong>
                              <span className="muted">{checks[ref]?.status?.replace(/_/g, " ") ?? "unchecked"}</span>
                              <div className="button-row">
                                <button type="button" onClick={() => markCheck(ref, "looks_right")}>Looks right</button>
                                <button type="button" onClick={() => markCheck(ref, "looks_wrong")}>Wrong</button>
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ));
                })()}
              </div>

              {gate.blocking.length > 0 && (
                <div className="card">
                  <strong>Blocking findings</strong>
                  <table data-testid="blocking-table">
                    <thead><tr><th>Severity</th><th>Rule</th><th>Message</th><th>Fix hint</th></tr></thead>
                    <tbody>
                      {gate.blocking.map((f) => (
                        <tr key={f.id}>
                          <td><span className={`badge ${f.severity}`}>{f.severity}</span></td>
                          <td>{f.rule}</td>
                          <td>{f.message}</td>
                          <td>{f.fix_hint ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {gate.unfitted.length > 0 && (
                <div className="card">
                  <strong>Unfitted BOM lines</strong>
                  <ul>{gate.unfitted.map((line) => <li key={line.designators.join(",")}>{line.designators.join(", ")} — {line.fit.notes.join("; ") || line.fit.status}</li>)}</ul>
                </div>
              )}

              <div className="card">
                <h2>Human sign-off</h2>
                <p className="muted">A human name is required. The button stays disabled while the gate is blocked or unfitted.</p>
                <input
                  aria-label="Human signer name"
                  value={signer}
                  onChange={(event) => setSigner(event.target.value)}
                  placeholder="Full name of the human reviewer"
                />{" "}
                <button type="button" disabled={blocked || !signer.trim()} onClick={sign} data-testid="signoff-button">
                  Sign off for ordering
                </button>
                {blocked && <p className="muted">Sign-off disabled: the gate is blocked.</p>}
                {message && <p role="status">{message}</p>}
                {error && <p role="alert">{error}</p>}
              </div>
            </div>
          );
        }}
      </Async>
    </div>
  );
}
