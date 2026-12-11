import { FormEvent, useEffect, useState, type DragEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, desktopBridge } from "../api/client";
import { Async, EmptyState } from "../components/states";
import { Button } from "../ui/Button";
import { Card, CardHeader } from "../ui/Card";
import { Input, Textarea } from "../ui/controls";
import { basename } from "../ui/format";
import { PageHeader } from "../ui/PageHeader";
import { Pill, statusTone } from "../ui/Pill";
import { clearRecovery, listRecoveries } from "../recovery";

type Starter = { id: string; title: string; description: string; spec: string; blocks: string[] };
type BlockDoc = { type: string; description: string; ports: string[]; params: Record<string, unknown>; parts: Array<Record<string, unknown>>; warnings: string[] };
type SpecValidation = { valid: boolean; errors: string[]; summary: { board?: string; blocks: number; connections: number; rails: number } | null };

function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "not recorded";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "not recorded";
  const options: Intl.DateTimeFormatOptions = { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" };
  if (date.getFullYear() !== new Date().getFullYear()) options.year = "numeric";
  return date.toLocaleString(undefined, options);
}

function environmentRow(
  label: string,
  available: boolean,
  availableText: string,
  unavailableText: string,
  detail?: ReactNode,
  tone?: "neutral" | "success" | "warning" | "danger" | "info",
) {
  return (
    <div className="environment-row">
      <span>{label}</span>
      <Pill tone={tone ?? (available ? "success" : "warning")}>{available ? availableText : unavailableText}</Pill>
      {detail && <small>{detail}</small>}
    </div>
  );
}

export default function Projects() {
  const navigate = useNavigate();
  const [path, setPath] = useState("");
  const [newPath, setNewPath] = useState("");
  const [intent, setIntent] = useState("");
  const [spec, setSpec] = useState("");
  const [prompt, setPrompt] = useState("");
  const [llmEnabled, setLlmEnabled] = useState(false);
  const [validation, setValidation] = useState<SpecValidation | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [initMessage, setInitMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [starters, setStarters] = useState<Starter[]>([]);
  const [blockDocs, setBlockDocs] = useState<BlockDoc[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  const [recoveries, setRecoveries] = useState(() => listRecoveries());
  const [inspectedRecovery, setInspectedRecovery] = useState<string | null>(null);

  useEffect(() => {
    api.getSpecStarters().then(setStarters).catch(() => setStarters([]));
    api.getSpecBlocks().then(setBlockDocs).catch(() => setBlockDocs([]));
  }, []);

  useEffect(() => {
    if (!spec.trim()) {
      setValidation(null);
      setValidationError(null);
      return;
    }
    const handle = window.setTimeout(() => {
      api.validateSpec(spec)
        .then((result) => {
          setValidation(result);
          setValidationError(null);
        })
        .catch((exc) => {
          setValidation(null);
          setValidationError(exc instanceof Error ? exc.message : "validation request failed");
        });
    }, 350);
    return () => window.clearTimeout(handle);
  }, [spec]);

  async function openProjectPath(target: string) {
    setOpenError(null);
    try {
      await api.openProject(target.trim());
      setPath("");
      setReloadKey((value) => value + 1);
    } catch (exc) {
      setOpenError(exc instanceof Error ? exc.message : "could not open project");
    }
  }

  async function openProject(event: FormEvent) {
    event.preventDefault();
    await openProjectPath(path);
  }

  useEffect(() => {
    const desktop = desktopBridge();
    return desktop?.onOpenProjectFile?.((target) => void openProjectPath(target));
  }, []);

  async function chooseProjectFile() {
    const target = await desktopBridge()?.openProjectDialog?.();
    if (target) await openProjectPath(target);
  }

  function dropProjectFile(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const file = event.dataTransfer.files[0];
    const target = file ? desktopBridge()?.getPathForFile?.(file) : undefined;
    if (target) void openProjectPath(target);
  }

  async function showPrompt() {
    setOpenError(null);
    setBusy(true);
    try {
      const result = await api.getSpecPrompt(intent);
      setPrompt(result.prompt);
      setLlmEnabled(result.llm_enabled);
    } catch (exc) {
      setOpenError(exc instanceof Error ? exc.message : "could not build prompt");
    } finally {
      setBusy(false);
    }
  }

  async function draftWithLlm() {
    setOpenError(null);
    setBusy(true);
    try {
      const result = await api.draftSpec(intent);
      setSpec(result.spec);
      setInitMessage(`Drafted with ${result.model} through your configured endpoint. Validate and review it before generating.`);
    } catch (exc) {
      setOpenError(exc instanceof Error ? exc.message : "could not draft spec");
    } finally {
      setBusy(false);
    }
  }

  function loadStarter(starter: Starter) {
    setSpec(starter.spec);
    setIntent(`Create a ${starter.title} board`);
    setInitMessage(`Loaded starter ${starter.title}. Edit the path and review the spec before generating.`);
  }

  async function initProject(event: FormEvent) {
    event.preventDefault();
    setOpenError(null);
    setInitMessage(null);
    try {
      const created = await api.initFromSpec(newPath.trim(), spec, intent);
      const unrouted = created.generation?.unrouted_nets?.length ?? 0;
      const status = created.generation?.ok === false ? "generation failed" : "generation completed";
      setInitMessage(`Created ${created.name}; ${status}${unrouted ? ` with ${unrouted} unrouted nets` : " with no unrouted nets reported"}.`);
      setReloadKey((value) => value + 1);
    } catch (exc) {
      setOpenError(exc instanceof Error ? exc.message : "could not initialise project");
    }
  }

  return (
    <div className="projects-page" onDragOver={(event) => event.preventDefault()} onDrop={dropProjectFile}>
      <div className="workspace-narrow">
        <PageHeader title="PCBai projects" eyebrow="Local KiCad workspace">
          Open a real KiCad project or generate a reviewable draft from a deterministic spec. No accounts, no cloud project copies.
        </PageHeader>

        <div className="cards-grid onboarding-grid" aria-label="Getting started">
          <Card><span className="metric-label">1 · Open</span><p>Open a KiCad project already on this machine.</p></Card>
          <Card><span className="metric-label">2 · Generate</span><p>Describe a new board, review the generated spec, then create the KiCad files.</p></Card>
          <Card><span className="metric-label">3 · Check</span><p>Inspect schematic, board, parts fit, and gate evidence before any human sign-off.</p></Card>
        </div>

        <Async load={() => api.getEnvironment()}>
          {(environment) => (
            <Card className="environment-card">
              <CardHeader title="Environment" />
              <div className="environment-grid">
                {environmentRow(
                  "KiCad",
                  environment.kicad.available,
                  environment.kicad.version ? `KiCad ${environment.kicad.version}` : "available",
                  "not found",
                  environment.kicad.available ? (
                    environment.kicad.path
                  ) : (
                    <span>
                      {environment.kicad.message ?? "kicad-cli was not found"}{" "}
                      <a href="https://www.kicad.org/download/" target="_blank" rel="noreferrer">Install KiCad 8-10</a>.
                      Schematic and PCB viewing can still open local files; ERC, DRC, export, and gate actions are unavailable.
                    </span>
                  ),
                )}
                {environmentRow(
                  "Parts snapshot",
                  environment.parts_snapshot.available,
                  environment.parts_snapshot.snapshot_date ? `snapshot ${environment.parts_snapshot.snapshot_date}` : "available",
                  "not available",
                  environment.parts_snapshot.row_count ? `${environment.parts_snapshot.row_count.toLocaleString()} rows` : null,
                )}
                {environmentRow(
                  "MCP agent tools",
                  environment.mcp.available,
                  environment.mcp.tool_count ? `ready · ${environment.mcp.tool_count} tools` : "ready",
                  "not ready",
                  environment.mcp.available ? environment.mcp.path : environment.mcp.message,
                )}
                {environmentRow(
                  "JLC Open API",
                  environment.jlc_open_api.configured,
                  "credentials configured",
                  "credentials not configured",
                  "configuration only; no live API test is performed here",
                  environment.jlc_open_api.configured ? "info" : "warning",
                )}
              </div>
              <p className="muted environment-note">{environment.parts_snapshot.note}</p>
            </Card>
          )}
        </Async>

        <Card>
          <CardHeader title="Open project" />
          <form onSubmit={openProject}>
            <label htmlFor="project-path">KiCad project folder or .kicad_pro file</label>
            {desktopBridge() && <p className="muted">You can also drag a <code>.kicad_pro</code> file onto this window.</p>}
            <div className="input-row">
              <Input
                id="project-path"
                value={path}
                onChange={(event) => setPath(event.target.value)}
                placeholder="/path/to/board or /path/to/board.kicad_pro"
              />
              <Button type="submit" variant="primary">Open</Button>
              {desktopBridge()?.openProjectDialog && <Button type="button" onClick={chooseProjectFile}>Browse…</Button>}
            </div>
          </form>
        </Card>

        <Card>
          <CardHeader title="New board" />
          <p className="muted">
            Describe the board, use the prompt with your own coding agent, paste the resulting spec, then generate.
            Starter specs are examples for review, not hardware-proven designs.
          </p>
          <label htmlFor="board-intent">Board intent</label>
          <Textarea id="board-intent" value={intent} onChange={(e) => setIntent(e.target.value)} rows={3} placeholder="Example: RP2040 USB-C breakout with GPIO headers, reset and boot buttons" />
          <div className="button-row">
            <Button type="button" onClick={showPrompt} disabled={!intent.trim() || busy}>Show agent prompt</Button>
            {llmEnabled && <Button type="button" onClick={draftWithLlm} disabled={!intent.trim() || busy}>Draft with configured LLM</Button>}
          </div>
          {prompt && (
            <details open={!spec}>
              <summary><strong>Prompt to paste into your coding agent</strong></summary>
              <pre className="plan-markdown">{prompt}</pre>
            </details>
          )}

          <h3>Examples</h3>
          <div className="starter-grid">
            {starters.map((starter) => (
              <button type="button" key={starter.id} onClick={() => loadStarter(starter)} className="starter-card">
                <strong>{starter.title}</strong>
                <span>{starter.description}</span>
                <small>{starter.blocks.join(" · ")}</small>
              </button>
            ))}
          </div>

          <form onSubmit={initProject}>
            <label htmlFor="new-project-path">Project folder</label>
            <Input id="new-project-path" value={newPath} onChange={(e) => setNewPath(e.target.value)} placeholder="/path/to/new-board" />
            <label htmlFor="spec-editor">Spec YAML</label>
            <Textarea id="spec-editor" className="spec-editor" value={spec} onChange={(e) => { setSpec(e.target.value); setInitMessage(null); }} rows={14} data-testid="spec-editor" placeholder={"spec_version: 1\nboard:\n  name: …\n  layers: 2"} />
            {validation && (
              <p role="status">
                <Pill tone={validation.valid ? "success" : "danger"}>{validation.valid ? "Valid spec:" : "Invalid spec:"}</Pill>{" "}
                {validation.valid
                  ? `${validation.summary?.board ?? "unnamed"}, ${validation.summary?.blocks ?? 0} blocks, ${validation.summary?.connections ?? 0} connections.`
                  : (validation.errors[0] ?? "unknown validation error").replace(/^spec:\s*/, "")}
              </p>
            )}
            {validationError && <p role="alert">{validationError}</p>}
            <Button type="submit" variant="primary" disabled={!newPath.trim() || !spec.trim() || validation?.valid === false}>Generate project</Button>
          </form>
          {initMessage && <p role="status">{initMessage}</p>}

          <details>
            <summary><strong>Block reference</strong></summary>
            <p className="muted">Built-in deterministic blocks. Project-local blocks can be added under <code>blocks/&lt;type&gt;/block.yaml</code>; see <code>docs/blocks/authoring.md</code>.</p>
            {blockDocs.map((block) => (
              <details key={block.type} className="block-doc">
                <summary><strong>{block.type}</strong> <span className="muted">{block.description}</span></summary>
                <p><strong>Ports:</strong> {block.ports.length ? block.ports.join(", ") : "none"}</p>
                {Object.keys(block.params || {}).length > 0 && <p><strong>Params:</strong> {Object.keys(block.params).join(", ")}</p>}
                {block.warnings.length > 0 && <p className="muted">{block.warnings.join(" ")}</p>}
                <table>
                  <thead><tr><th>Role</th><th>Value</th><th>LCSC</th><th>Type</th></tr></thead>
                  <tbody>{block.parts.map((part, index) => <tr key={index}><td>{String(part.role ?? "")}</td><td>{String(part.value ?? "")}</td><td>{String(part.lcsc ?? "")}</td><td>{String(part.library_type ?? "")}</td></tr>)}</tbody>
                </table>
              </details>
            ))}
          </details>
        </Card>

        {openError && <p role="alert">{openError}</p>}
        <Async load={() => api.listProjects()} deps={[reloadKey]}>
          {(projects) =>
            projects.length === 0 ? (
              <EmptyState
                title="No projects found"
                hint="Open a KiCad project folder above, start a new board from a spec, or create one with the PCBai CLI."
              />
            ) : (
              <div className="project-list">
                {projects.map((p) => {
                  const key = p.id ?? p.name;
                  const recovery = recoveries.find((item) => item.project === key);
                  return (
                    <Card key={key} className="project-card">
                      <Link to={`/project/${encodeURIComponent(key)}/overview`}>
                        <strong>{p.name}</strong>
                      </Link>
                      <div className="small-muted" title={p.path}>
                        {basename(p.path) || p.name}
                        {p.kicad_version != null && ` · KiCad ${p.kicad_version}`}
                      </div>
                      <div className="project-card-meta">
                        <span>Modified {formatTimestamp(p.modified_at)}</span>
                        <Pill tone={statusTone(p.gate_status)}>{p.gate_status ? `Gate ${p.gate_status.replace(/_/g, " ")}` : "Gate not run"}</Pill>
                      </div>
                      {p.gate_generated_at && <div className="small-muted">Checked {formatTimestamp(p.gate_generated_at)}</div>}
                      {recovery && (
                        <div className="recovery-card" data-testid="recovery-available">
                          <div className="project-card-meta">
                            <Pill tone="warning">Recovery available</Pill>
                            <span>Autosaved {formatTimestamp(recovery.updatedAt)}</span>
                          </div>
                          <div className="button-row">
                            <Button type="button" size="sm" variant="primary" onClick={() => navigate(`/project/${encodeURIComponent(key)}/overview?restoreRecovery=1`)}>Restore</Button>
                            <Button type="button" size="sm" variant="ghost" onClick={() => setInspectedRecovery(inspectedRecovery === key ? null : key)}>Inspect</Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                if (!window.confirm(`Discard the stored recovery draft for ${p.name}?`)) return;
                                clearRecovery(key);
                                setRecoveries(listRecoveries());
                              }}
                            >
                              Discard
                            </Button>
                          </div>
                          {inspectedRecovery === key && <pre className="recovery-detail">{JSON.stringify(recovery.drafts, null, 2)}</pre>}
                        </div>
                      )}
                    </Card>
                  );
                })}
              </div>
            )
          }
        </Async>
      </div>
    </div>
  );
}
