import { useProject } from "../App";
import { api } from "../api/client";
import { Async } from "../components/states";

export default function Overview() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>Overview — {project}</h1>
      <Async load={() => api.getProject(project)} deps={[project]}>
        {(p) => (
          <div className="card" data-testid="project-card">
            <table>
              <tbody>
                <tr>
                  <th>Path</th>
                  <td>{p.path}</td>
                </tr>
                <tr>
                  <th>KiCad version</th>
                  <td>{p.kicad_version ?? "unknown"}</td>
                </tr>
                <tr>
                  <th>Schematic</th>
                  <td>{p.sch_path}</td>
                </tr>
                <tr>
                  <th>Board</th>
                  <td>{p.pcb_path}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </Async>
      <Async load={() => api.getGraph(project)} deps={[project]}>
        {(graph) => (
          <div className="card" data-testid="graph-stats">
            <strong>Design graph</strong>
            <p>
              {Object.keys(graph.components).length} components ·{" "}
              {Object.keys(graph.nets).length} nets ·{" "}
              {Object.keys(graph.placements).length} placements
            </p>
          </div>
        )}
      </Async>
    </div>
  );
}
