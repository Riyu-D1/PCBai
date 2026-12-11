import { Link, useLocation } from "react-router-dom";
import { api } from "../api/client";
import type { Project } from "../api/types";
import { Async } from "./states";
import { useWorkspaceSelection } from "../workspaceSelection";
import { useProjectEvents } from "../useProjectEvents";

function basename(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

export default function BrowserPanel({ projectKey, project }: { projectKey: string; project: Project | null }) {
  const location = useLocation();
  const eventVersion = useProjectEvents(projectKey);
  const { selection, selectComponent, selectNet } = useWorkspaceSelection();
  const workspace = location.pathname.split("/")[3] || "overview";
  return (
    <div className="browser-panel" aria-label="Project browser">
      <section className="browser-section">
        <h2>Files</h2>
        {project ? (
          <div className="browser-list">
            <Link className="browser-row" to={`/project/${projectKey}/schematic`}><span>{basename(project.sch_path)}</span><small>schematic</small></Link>
            <Link className="browser-row" to={`/project/${projectKey}/board`}><span>{basename(project.pcb_path)}</span><small>PCB</small></Link>
            <Link className="browser-row" to={`/project/${projectKey}/overview`}><span>{basename(project.pro_path)}</span><small>project</small></Link>
          </div>
        ) : <p className="small-muted">Loading project…</p>}
      </section>
      <Async load={() => Promise.all([api.getGraph(projectKey), api.getValidation(projectKey).catch(() => null)])} deps={[projectKey, eventVersion]}>
        {([graph, validation]) => {
          const components = Object.values(graph.components).sort((a, b) => a.ref.localeCompare(b.ref, undefined, { numeric: true }));
          const nets = Object.values(graph.nets).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
          const findings = validation?.findings.filter((finding) => finding.severity !== "info") ?? [];
          return (
            <>
              <section className="browser-section">
                <h2>Design</h2>
                <div className="browser-list browser-list-scroll" role="listbox" aria-label="Components">
                  {components.map((component) => (
                    <button
                      type="button"
                      key={component.ref}
                      className={`browser-row${selection.ref === component.ref ? " is-selected" : ""}`}
                      onClick={() => selectComponent(component.ref)}
                    >
                      <span>{component.ref}</span>
                      <small>{component.value}</small>
                    </button>
                  ))}
                </div>
              </section>
              <section className="browser-section">
                <h2>Nets</h2>
                <div className="browser-list browser-list-scroll" role="listbox" aria-label="Nets">
                  {nets.map((net) => (
                    <button
                      type="button"
                      key={net.name}
                      className={`browser-row${selection.net === net.name ? " is-selected" : ""}`}
                      onClick={() => selectNet(net.name)}
                    >
                      <span>{net.name}</span>
                      <small>{net.pins.length} pins</small>
                    </button>
                  ))}
                </div>
              </section>
              <section className="browser-section">
                <h2>Findings</h2>
                {findings.length === 0 ? <p className="small-muted">No current validation findings.</p> : (
                  <div className="browser-list browser-list-scroll">
                    {findings.slice(0, 80).map((finding) => (
                      <button
                        type="button"
                        key={finding.id}
                        className="browser-row browser-row-finding"
                        onClick={() => {
                          if (finding.location.ref) selectComponent(finding.location.ref);
                          if (finding.location.net) selectNet(finding.location.net);
                        }}
                      >
                        <span>{finding.severity}: {finding.rule}</span>
                        <small>{finding.location.ref ?? finding.location.net ?? finding.message}</small>
                      </button>
                    ))}
                  </div>
                )}
              </section>
              {workspace !== "bom" && workspace !== "gate" && <div className="browser-hint">Selection is shared across Schematic, PCB, and 3D.</div>}
            </>
          );
        }}
      </Async>
    </div>
  );
}
