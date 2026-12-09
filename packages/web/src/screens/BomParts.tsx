import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

function bestPrice(tiers: { qty: number; usd: number }[]): string {
  if (tiers.length === 0) return "—";
  const sorted = [...tiers].sort((a, b) => a.qty - b.qty);
  return `$${sorted[0].usd.toFixed(4)} @${sorted[0].qty}`;
}

export default function BomParts() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>BOM &amp; Parts</h1>
      <Async load={() => api.getBom(project)} deps={[project]}>
        {(bom) =>
          bom.length === 0 ? (
            <EmptyState
              title="No BOM yet"
              hint="Run the parts fitting pipeline (CLI or MCP) to generate a BOM."
            />
          ) : (
            <table data-testid="bom-table">
              <thead>
                <tr>
                  <th>Designators</th>
                  <th>Value</th>
                  <th>Footprint</th>
                  <th>LCSC</th>
                  <th>Qty</th>
                  <th>Fit</th>
                  <th>Stock</th>
                  <th>Unit price</th>
                </tr>
              </thead>
              <tbody>
                {bom.map((line, i) => (
                  <tr key={i}>
                    <td>{line.designators.join(", ")}</td>
                    <td>{line.value}</td>
                    <td>{line.footprint}</td>
                    <td>{line.lcsc ?? "unfitted"}</td>
                    <td>{line.qty}</td>
                    <td>
                      <span className={`badge ${line.fit.status === "fitted" ? "info" : "warning"}`}>
                        {line.fit.status}
                      </span>
                    </td>
                    <td>
                      {line.part?.stock != null ? line.part.stock : "unknown"}
                    </td>
                    <td>{line.part ? bestPrice(line.part.price_tiers) : "—"}</td>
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
