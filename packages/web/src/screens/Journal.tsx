import { useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";
import { Button } from "../ui/Button";
import { formatDateTime, formatParams } from "../ui/format";
import { PageHeader } from "../ui/PageHeader";

export default function Journal() {
  const project = useProject();
  const eventVersion = useProjectEvents(project);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  if (!project) return null;

  async function undo(n = 1) {
    if (!project) return;
    setMessage(null);
    setError(null);
    try {
      const result = await api.undo(project, n);
      setMessage(`Undid ${result.entries.length} command${result.entries.length === 1 ? "" : "s"}.`);
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "undo failed");
    }
  }

  return (
    <div>
      <PageHeader title="Journal" eyebrow="Command history">Every journalable mutation, newest first.</PageHeader>
      <div className="button-row">
        <Button type="button" onClick={() => undo(1)}>Undo last command</Button>
      </div>
      {message && <p role="status">{message}</p>}
      {error && <p role="alert">{error}</p>}
      <Async load={() => api.getJournal(project)} deps={[project, eventVersion, reload]}>
        {(entries) =>
          entries.length === 0 ? (
            <EmptyState
              title="No journal entries"
              hint="Commands applied to this project will appear here, newest last."
            />
          ) : (
            <table className="journal-table" data-testid="journal-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Command</th>
                  <th>Actor</th>
                  <th>Parameters</th>
                  <th>Result</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {[...entries].reverse().map((e) => (
                  <tr key={`${e.command.id}-${e.applied_at}`}>
                    <td><span title={e.applied_at}>{formatDateTime(e.applied_at)}</span></td>
                    <td>{e.command.type}</td>
                    <td>{e.command.actor}</td>
                    <td>{formatParams(e.command.params)}</td>
                    <td>{e.result}</td>
                    <td>{e.message ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Async>
    </div>
  );
}
