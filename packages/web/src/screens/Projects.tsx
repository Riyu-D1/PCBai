import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

type Starter = { id: string; title: string; description: string; spec: string; blocks: string[] };
type BlockDoc = { type: string; description: string; ports: string[]; params: Record<string, unknown>; parts: Array<Record<string, unknown>>; warnings: string[] };
type SpecValidation = { valid: boolean; errors: string[]; summary: { board?: string; blocks: number; connections: number; rails: number } | null };

export default function Projects() {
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

  async function openProject(event: FormEvent) {
    event.preventDefault();
    setOpenError(null);
    try {
      await api.openProject(path.trim());
      setPath("");
      setReloadKey((value) => value + 1);
    } catch (exc) {
      setOpenError(exc instanceof Error ? exc.message : "could not open project");
    }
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
    <div style={{ padding: "2rem", maxWidth: 1180 }}>
      <h1>PCBai — Projects</h1>
      <p style={{ color: "#8b98a8" }}>
        Local-first. Projects are KiCad projects on this machine; no accounts,
        no cloud.
      </p>
      <form onSubmit={openProject} className="card" style={{ marginBottom: "1rem" }}>
        <label htmlFor="project-path">Open a KiCad project folder or file</label>
        <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.5rem" }}>
          <input
            id="project-path"
            value={path}
            onChange={(event) => setPath(event.target.value)}
            placeholder="/path/to/board or /path/to/board.kicad_pro"
            style={{ flex: 1 }}
          />
          <button type="submit">Open</button>
        </div>
      </form>

      <section className="card" style={{ marginBottom: "1rem" }}>
        <h2 style={{ marginTop: 0 }}>New board</h2>
        <p className="muted">
          Describe the board, use the prompt with your own coding agent, paste the resulting spec, then generate.
          PCBai itself does not require or bundle an LLM. Starter specs are examples for review, not hardware-proven designs.
        </p>
        <label>Board intent</label>
        <textarea value={intent} onChange={(e) => setIntent(e.target.value)} rows={3} style={{ width: "100%" }} placeholder="Example: RP2040 USB-C breakout with GPIO headers, reset and boot buttons" />
        <div style={{ display: "flex", gap: "0.5rem", margin: "0.6rem 0", flexWrap: "wrap" }}>
          <button type="button" onClick={showPrompt} disabled={!intent.trim() || busy}>Show agent prompt</button>
          {llmEnabled && <button type="button" onClick={draftWithLlm} disabled={!intent.trim() || busy}>Draft with configured LLM</button>}
        </div>
        {prompt && (
          <details open={!spec}>
            <summary><strong>Prompt to paste into your coding agent</strong></summary>
            <pre style={{ whiteSpace: "pre-wrap", maxHeight: 260, overflow: "auto", background: "#101720", padding: "0.75rem" }}>{prompt}</pre>
          </details>
        )}

        <h3>Starter specs</h3>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: "0.6rem" }}>
          {starters.map((starter) => (
            <button type="button" key={starter.id} onClick={() => loadStarter(starter)} className="card" style={{ textAlign: "left", cursor: "pointer" }}>
              <strong>{starter.title}</strong>
              <div className="muted" style={{ fontSize: "0.85rem" }}>{starter.blocks.join(", ")}</div>
            </button>
          ))}
        </div>

        <form onSubmit={initProject} style={{ marginTop: "1rem" }}>
          <label>Project folder<input value={newPath} onChange={(e) => setNewPath(e.target.value)} placeholder="/path/to/new-board" style={{ width: "100%" }} /></label>
          <label>Spec YAML<textarea value={spec} onChange={(e) => { setSpec(e.target.value); setInitMessage(null); }} rows={14} style={{ width: "100%", fontFamily: "monospace" }} data-testid="spec-editor" placeholder={"spec_version: 1\nboard:\n  name: …\n  layers: 2"} /></label>
          {validation && (
            <p role="status" style={{ color: validation.valid ? "#7ee787" : "#ff7b72" }}>
              {validation.valid
                ? `Valid spec: ${validation.summary?.board ?? "unnamed"}, ${validation.summary?.blocks ?? 0} blocks, ${validation.summary?.connections ?? 0} connections.`
                : `Invalid spec: ${(validation.errors[0] ?? "unknown validation error").replace(/^spec:\s*/, "")}`}
            </p>
          )}
          {validationError && <p role="alert">{validationError}</p>}
          <button type="submit" disabled={!newPath.trim() || !spec.trim() || validation?.valid === false}>Generate project</button>
        </form>
        {initMessage && <p role="status">{initMessage}</p>}

        <details style={{ marginTop: "1rem" }}>
          <summary><strong>Block reference</strong></summary>
          <p className="muted">Built-in deterministic blocks. Project-local blocks can be added under <code>blocks/&lt;type&gt;/block.yaml</code>; see <code>docs/blocks/authoring.md</code>.</p>
          {blockDocs.map((block) => (
            <details key={block.type} className="card">
              <summary><strong>{block.type}</strong> <span className="muted">{block.description}</span></summary>
              <p><strong>Ports:</strong> {block.ports.length ? block.ports.join(", ") : "none"}</p>
              {Object.keys(block.params || {}).length > 0 && <p><strong>Params:</strong> {Object.keys(block.params).join(", ")}</p>}
              {block.warnings.length > 0 && <p className="muted">{block.warnings.join(" ")}</p>}
              <table style={{ width: "100%", fontSize: "0.85rem" }}>
                <thead><tr><th>Role</th><th>Value</th><th>LCSC</th><th>Type</th></tr></thead>
                <tbody>{block.parts.map((part, index) => <tr key={index}><td>{String(part.role ?? "")}</td><td>{String(part.value ?? "")}</td><td>{String(part.lcsc ?? "")}</td><td>{String(part.library_type ?? "")}</td></tr>)}</tbody>
              </table>
            </details>
          ))}
        </details>
      </section>

      {openError && <p role="alert">{openError}</p>}
      <Async load={() => api.listProjects()} deps={[reloadKey]}>
        {(projects) =>
          projects.length === 0 ? (
            <EmptyState
              title="No projects found"
              hint="Open a KiCad project folder above, start a new board from a spec, or create one with the PCBai CLI."
            />
          ) : (
            <div>
              {projects.map((p) => {
                const key = p.id ?? p.name;
                return (
                  <div className="card" key={key}>
                    <Link to={`/project/${encodeURIComponent(key)}/overview`}>
                      <strong>{p.name}</strong>
                    </Link>
                    <div style={{ color: "#8b98a8", fontSize: "0.85rem" }}>
                      {p.path}
                      {p.kicad_version != null && ` · KiCad ${p.kicad_version}`}
                    </div>
                  </div>
                );
              })}
            </div>
          )
        }
      </Async>
    </div>
  );
}
