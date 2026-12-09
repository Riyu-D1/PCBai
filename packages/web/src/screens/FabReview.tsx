import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

export default function FabReview() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>Fab review</h1>
      <Async load={() => api.getFabReview(project)} deps={[project]}>
        {(findings) =>
          findings.length === 0 ? (
            <EmptyState
              title="No fab review findings"
              hint="Either the review has not run yet, or it passed clean. Check the Journal for review commands."
            />
          ) : (
            <table data-testid="fabreview-table">
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Ref</th>
                  <th>Message</th>
                  <th>Proposed action</th>
                </tr>
              </thead>
              <tbody>
                {findings.map((f, i) => (
                  <tr key={i}>
                    <td>
                      <span className={`badge ${f.severity}`}>{f.severity}</span>
                    </td>
                    <td>{f.ref ?? "—"}</td>
                    <td>{f.message}</td>
                    <td>{f.proposed_action ?? "—"}</td>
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
