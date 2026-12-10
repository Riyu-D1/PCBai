import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

const SPEC_PROMPT = `Ask your coding agent to produce PCBai spec_version: 1 YAML using the schema in the project brief. Paste only the resulting YAML here. PCBai does not call an LLM in v1.`;

export default function Projects() {
  const [path, setPath] = useState("");
  const [newPath, setNewPath] = useState("");
  const [intent, setIntent] = useState("");
  const [spec, setSpec] = useState("");
  const [openError, setOpenError] = useState<string | null>(null);
  const [initMessage, setInitMessage] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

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
    <div style={{ padding: "2rem" }}>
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
      <details className="card">
        <summary><strong>Initialise a project from an agent-produced spec</strong></summary>
        <p className="muted">{SPEC_PROMPT}</p>
        <form onSubmit={initProject}>
          <label>Project folder<input value={newPath} onChange={(e) => setNewPath(e.target.value)} placeholder="/path/to/new-board" style={{ width: "100%" }} /></label>
          <label>Intent<textarea value={intent} onChange={(e) => setIntent(e.target.value)} rows={2} style={{ width: "100%" }} /></label>
          <label>Spec YAML<textarea value={spec} onChange={(e) => setSpec(e.target.value)} rows={10} style={{ width: "100%" }} data-testid="spec-editor" placeholder="spec_version: 1\nboard:\n  name: …\n  layers: 2" /></label>
          <button type="submit" disabled={!newPath.trim() || !spec.trim()}>Create project files</button>
        </form>
        {initMessage && <p role="status">{initMessage}</p>}
      </details>
      {openError && <p role="alert">{openError}</p>}
      <Async load={() => api.listProjects()} deps={[reloadKey]}>
        {(projects) =>
          projects.length === 0 ? (
            <EmptyState
              title="No projects found"
              hint="Open a KiCad project folder above, initialise one from a spec, or create one with the PCBai CLI."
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
