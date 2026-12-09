import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

export default function Projects() {
  const [path, setPath] = useState("");
  const [openError, setOpenError] = useState<string | null>(null);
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
        {openError && <p role="alert">{openError}</p>}
      </form>
      <Async load={() => api.listProjects()} deps={[reloadKey]}>
        {(projects) =>
          projects.length === 0 ? (
            <EmptyState
              title="No projects found"
              hint="Open a KiCad project folder above, or create one with the PCBai CLI."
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
