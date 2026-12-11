import { useState } from "react";
import { api } from "../api/client";
import { Async } from "./states";
import { useProjectEvents } from "../useProjectEvents";
import { formatDateTime, formatParams } from "../ui/format";
import { Pill, statusTone } from "../ui/Pill";
import { useWorkspaceSelection } from "../workspaceSelection";

type Tab = "messages" | "checks" | "journal" | "agents";

export default function BottomPanel({ projectKey, open, onToggle }: { projectKey: string; open: boolean; onToggle: () => void }) {
  const [tab, setTab] = useState<Tab>("checks");
  const eventVersion = useProjectEvents(projectKey);
  const { selectComponent, selectNet } = useWorkspaceSelection();
  return (
    <section className={`bottom-panel${open ? " is-open" : ""}`} aria-label="Messages, checks, journal, and agents">
      <div className="bottom-panel-bar">
        <div className="bottom-tabs" role="tablist">
          {(["messages", "checks", "journal", "agents"] as Tab[]).map((item) => (
            <button key={item} type="button" role="tab" aria-selected={tab === item} className={tab === item ? "active" : ""} onClick={() => { setTab(item); if (!open) onToggle(); }}>{item}</button>
          ))}
        </div>
        <button type="button" className="bottom-collapse" onClick={onToggle} aria-label={open ? "Collapse bottom panel" : "Expand bottom panel"}>{open ? "▾" : "▴"}</button>
      </div>
      {open && (
        <div className="bottom-panel-content">
          <Async load={() => Promise.all([
            api.getValidation(projectKey).catch(() => null),
            api.getGateStatus(projectKey).catch(() => null),
            api.getJournal(projectKey).catch(() => []),
            api.getAgents(projectKey).catch(() => null),
          ])} deps={[projectKey, eventVersion]}>
            {([validation, gate, journal, agents]) => {
              if (tab === "journal") {
                const entries = [...journal].slice(-12).reverse();
                return entries.length === 0 ? <p className="small-muted">No journal entries.</p> : (
                  <table className="bottom-table">
                    <thead><tr><th>Time</th><th>Command</th><th>Actor</th><th>Parameters</th><th>Result</th></tr></thead>
                    <tbody>{entries.map((entry) => <tr key={`${entry.command.id}-${entry.applied_at}`}><td>{formatDateTime(entry.applied_at)}</td><td>{entry.command.type}</td><td>{entry.command.actor}</td><td>{formatParams(entry.command.params)}</td><td>{entry.result}</td></tr>)}</tbody>
                  </table>
                );
              }
              if (tab === "agents") {
                return agents ? (
                  <div className="bottom-agents">
                    <div><strong>Actors</strong><p>{agents.actors.length ? agents.actors.map((actor) => `${actor.actor} (${actor.count})`).join(", ") : "none recorded"}</p></div>
                    <div><strong>Human questions</strong><p>{agents.pending_questions.length ? agents.pending_questions.join("; ") : "none"}</p></div>
                  </div>
                ) : <p className="small-muted">Agent coordination data unavailable.</p>;
              }
              if (tab === "checks") {
                return (
                  <div className="bottom-checks">
                    <div className="check-strip">
                      <Pill tone={statusTone(gate?.status ?? null)}>{gate?.status?.replace(/_/g, " ") ?? "gate not run"}</Pill>
                      {validation ? <span>{validation.findings.filter((finding) => finding.severity === "error").length} errors · {validation.findings.filter((finding) => finding.severity === "warning").length} warnings in local validation</span> : <span>Validation unavailable</span>}
                    </div>
                    {validation && <Findings validation={validation.findings.slice(0, 30)} onSelect={(ref, net) => { if (ref) selectComponent(ref); if (net) selectNet(net); }} />}
                  </div>
                );
              }
              return validation ? <Findings validation={validation.findings.filter((finding) => finding.severity === "info").slice(0, 50)} onSelect={(ref, net) => { if (ref) selectComponent(ref); if (net) selectNet(net); }} /> : <p className="small-muted">No messages.</p>;
            }}
          </Async>
        </div>
      )}
    </section>
  );
}

function Findings({ validation, onSelect }: { validation: Array<{ id: string; severity: string; rule: string; message: string; source: string; location: { ref: string | null; net: string | null } }>; onSelect: (ref: string | null, net: string | null) => void }) {
  if (validation.length === 0) return <p className="small-muted">No findings.</p>;
  return (
    <table className="bottom-table">
      <thead><tr><th>Severity</th><th>Rule</th><th>Location</th><th>Message</th><th>Source</th></tr></thead>
      <tbody>
        {validation.map((finding) => (
          <tr key={finding.id}>
            <td>{finding.severity}</td>
            <td>{finding.rule}</td>
            <td><button type="button" className="link-button" onClick={() => onSelect(finding.location.ref, finding.location.net)}>{finding.location.ref ?? finding.location.net ?? "project"}</button></td>
            <td>{finding.message}</td>
            <td>{finding.source}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
