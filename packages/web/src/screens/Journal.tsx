import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

export default function Journal() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>Journal</h1>
      <Async load={() => api.getJournal(project)} deps={[project]}>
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
                  <th>Result</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.command.id}>
                    <td>{new Date(e.applied_at).toLocaleString()}</td>
                    <td>{e.command.type}</td>
                    <td>{e.command.actor}</td>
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
