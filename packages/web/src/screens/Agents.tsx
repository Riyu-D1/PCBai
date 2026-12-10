import { useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";

export default function Agents() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const [copied, setCopied] = useState(false);
  if (!project) return null;

  async function copyBrief(brief: string) {
    await navigator.clipboard.writeText(brief);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div>
      <h1>Agents</h1>
      <p className="muted">Read-only coordination view. The host agent performs work through MCP/CLI; this screen only exposes the shared plan, journal actors, human questions, and next-specialist brief.</p>
      <Async load={() => api.getAgents(project)} deps={[project, eventVersion]}>
        {(agents) => (
          <div>
            <div className="cards-grid">
              <div className="card">
                <strong>PLAN.md</strong>
                <p>{agents.plan_path ?? "No project plan exists yet."}</p>
              </div>
              <div className="card">
                <strong>Journal actors</strong>
                <p>{agents.actors.length === 0 ? "No journal entries" : `${agents.actors.length} actors / ${agents.journal_entry_count ?? agents.journal.length} entries`}</p>
              </div>
              <div className="card">
                <strong>Pending human questions</strong>
                <p>{agents.pending_questions.length}</p>
              </div>
            </div>

            <div className="card">
              <h2>Specialist brief</h2>
              <button type="button" onClick={() => void copyBrief(agents.brief)}>{copied ? "Copied" : "Copy brief"}</button>
              <pre className="plan-markdown" data-testid="agent-brief">{agents.display_brief ?? agents.brief}</pre>
            </div>

            <div className="card">
              <h2>Pending human questions</h2>
              {agents.pending_questions.length === 0 ? (
                <EmptyState title="No pending questions" hint="Questions written under Open questions for human in PLAN.md appear here." />
              ) : (
                <ul data-testid="pending-questions">{agents.pending_questions.map((question) => <li key={question}>{question}</li>)}</ul>
              )}
            </div>

            <div className="card">
              <h2>Journal by actor</h2>
              {agents.actors.length === 0 ? (
                <EmptyState title="No journal entries" hint="Commands applied by humans or agents will be grouped here." />
              ) : (
                <table data-testid="actor-journal">
                  <thead><tr><th>Actor</th><th>Entries</th><th>Command types</th><th>Latest</th></tr></thead>
                  <tbody>
                    {agents.actors.map((actor) => (
                      <tr key={actor.actor}>
                        <td>{actor.actor}</td>
                        <td>{actor.count}</td>
                        <td>{Object.entries(actor.commands).map(([type, count]) => `${type}×${count}`).join(", ")}</td>
                        <td>{actor.latest_at ? new Date(actor.latest_at).toLocaleString() : "unknown"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="card">
              <h2>PLAN.md</h2>
              {agents.plan_markdown ? <pre className="plan-markdown" data-testid="agents-plan">{agents.plan_markdown}</pre> : (
                <EmptyState title="No project plan" hint="Use the manager role or /pcbai-plan workflow to create .pcbai/PLAN.md." />
              )}
            </div>
          </div>
        )}
      </Async>
    </div>
  );
}
