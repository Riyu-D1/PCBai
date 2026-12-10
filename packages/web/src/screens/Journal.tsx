import { useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";
import { useProjectEvents } from "../useProjectEvents";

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
      <h1>Journal</h1>
      <div className="button-row">
        <button type="button" onClick={() => undo(1)}>Undo last command</button>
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
            <table data-testid="journal-table">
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
                    <td>{new Date(e.applied_at).toLocaleString()}</td>
                    <td>{e.command.type}</td>
                    <td>{e.command.actor}</td>
                    <td><code>{JSON.stringify(e.command.params)}</code></td>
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
