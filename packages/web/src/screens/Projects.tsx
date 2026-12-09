import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

export default function Projects() {
  return (
    <div style={{ padding: "2rem" }}>
      <h1>PCBai — Projects</h1>
      <p style={{ color: "#8b98a8" }}>
        Local-first. Projects are KiCad projects on this machine; no accounts,
        no cloud.
      </p>
      <Async load={() => api.listProjects()}>
        {(projects) =>
          projects.length === 0 ? (
            <EmptyState
              title="No projects found"
              hint="Create a KiCad project with the PCBai CLI, then reload."
            />
          ) : (
            <div>
              {projects.map((p) => (
                <div className="card" key={p.name}>
                  <Link to={`/project/${encodeURIComponent(p.name)}/overview`}>
                    <strong>{p.name}</strong>
                  </Link>
                  <div style={{ color: "#8b98a8", fontSize: "0.85rem" }}>
                    {p.path}
                    {p.kicad_version != null && ` · KiCad ${p.kicad_version}`}
                  </div>
                </div>
              ))}
            </div>
          )
        }
      </Async>
    </div>
  );
}
