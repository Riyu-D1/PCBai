import { useProject } from "../App";
import { api } from "../api/client";
import { Async } from "../components/states";

export default function OrderGate() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>Order gate</h1>
      <Async load={() => api.getGate(project)} deps={[project]}>
        {(gate) => (
          <div>
            <div className="card">
              <span className={`badge ${gate.status}`} data-testid="gate-status">
                {gate.status.replace(/_/g, " ")}
              </span>
              <p>
                ERC: {gate.erc.errors} errors / {gate.erc.warnings} warnings ·
                DRC: {gate.drc.errors} errors / {gate.drc.warnings} warnings ·
                Parity: {gate.parity.errors} errors
              </p>
              <p>
                Stock ok: {gate.stock_ok ? "yes" : "no"} · Unfitted lines:{" "}
                {gate.unfitted.length} · Extended parts:{" "}
                {gate.extended_part_count}
              </p>
              {gate.estimated_parts_cost && (
                <p>
                  Estimated parts cost:{" "}
                  {gate.estimated_parts_cost.usd != null
                    ? `$${gate.estimated_parts_cost.usd.toFixed(2)}`
                    : "unknown"}{" "}
                  (qty {gate.estimated_parts_cost.qty},{" "}
                  {gate.estimated_parts_cost.source})
                </p>
              )}
            </div>
            {gate.blocking.length > 0 && (
              <div className="card">
                <strong>Blocking findings</strong>
                <table data-testid="blocking-table">
                  <thead>
                    <tr>
                      <th>Severity</th>
                      <th>Rule</th>
                      <th>Message</th>
                      <th>Fix hint</th>
                    </tr>
                  </thead>
                  <tbody>
                    {gate.blocking.map((f) => (
                      <tr key={f.id}>
                        <td>
                          <span className={`badge ${f.severity}`}>{f.severity}</span>
                        </td>
                        <td>{f.rule}</td>
                        <td>{f.message}</td>
                        <td>{f.fix_hint ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Async>
    </div>
  );
}
