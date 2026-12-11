import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";
import { basename, formatDateTime } from "../ui/format";
import { PageHeader } from "../ui/PageHeader";

export default function Overview() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  if (!project) return null;

  return (
    <div>
      <PageHeader title="Overview" eyebrow="Project status">Current board structure, checks, orderability, and recent activity.</PageHeader>
      <Async
        load={() => Promise.all([
          api.getProject(project),
          api.getGraph(project),
          api.getValidation(project),
          api.getBom(project).catch(() => null),
          api.getGateStatus(project).catch(() => null),
          api.getGate(project).catch(() => null),
          api.getJournal(project).catch(() => []),
          api.getPlan(project).catch(() => null),
        ])}
        deps={[project, eventVersion]}
      >
        {([p, graph, validation, bom, gateStatus, gate, journal, plan]) => {
          const errorCount = validation.findings.filter((f) => f.severity === "error").length;
          const warningCount = validation.findings.filter((f) => f.severity === "warning").length;
          const fitted = bom?.filter((line) => line.fit.status === "fitted").length ?? 0;
          const total = bom?.length ?? 0;
          return (
            <div>
              <div className="cards-grid">
                <div className="card" data-testid="project-card">
                  <strong>Project</strong>
                  <p>{p.name}</p>
                  <p className="small-muted" title={p.path}>{basename(p.path)}</p>
                  <p>KiCad version: {p.kicad_version ?? "unknown"}</p>
                </div>
                <div className="card">
                  <strong>Checks</strong>
                  {gate ? (
                    <p>ERC {gate.erc.errors}/{gate.erc.warnings} · DRC {gate.drc.errors}/{gate.drc.warnings} · parity {gate.parity.errors} (errors/warnings)</p>
                  ) : (
                    <p>{errorCount} errors · {warningCount} warnings in current local validation; full ERC/DRC unavailable</p>
                  )}
                </div>
                <div className="card">
                  <strong>Orderability</strong>
                  <p>{total === 0 ? "No BOM lines" : `${fitted}/${total} BOM lines fitted`}</p>
                </div>
                <div className="card">
                  <strong>Gate status</strong>
                  <p>{gateStatus ? gateStatus.status.replace(/_/g, " ") : "not run or unavailable"}</p>
                  {gateStatus?.invalidated_by && <p role="alert">Invalidated: {gateStatus.invalidated_by}</p>}
                </div>
                <div className="card" data-testid="graph-stats">
                  <strong>Design graph</strong>
                  <p>
                    {Object.keys(graph.components).length} components · {Object.keys(graph.nets).length} nets · {Object.keys(graph.placements).length} placements
                  </p>
                </div>
              </div>
              <div className="card">
                <h2>Latest journal entries</h2>
                {journal.length === 0 ? (
                  <EmptyState title="No commands yet" hint="Structured edits and undo operations will appear here." />
                ) : (
                  <ul>
                    {[...journal].slice(-5).reverse().map((entry) => (
                      <li key={`${entry.command.id}-${entry.applied_at}`}>
                        <span title={entry.applied_at}>{formatDateTime(entry.applied_at)}</span> — {entry.command.type} by {entry.command.actor}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="card">
                <h2>PLAN.md</h2>
                {plan?.markdown ? (
                  <pre className="plan-markdown">{plan.markdown}</pre>
                ) : (
                  <EmptyState title="No project plan" hint="Create .pcbai/PLAN.md with the manager role or CLI workflow." />
                )}
              </div>
            </div>
          );
        }}
      </Async>
    </div>
  );
}
