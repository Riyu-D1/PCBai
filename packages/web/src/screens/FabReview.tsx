import { FormEvent, useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import { EmptyState } from "../components/states";
import type { FabReviewFinding } from "../api/types";

export default function FabReview() {
  const project = useProject();
  const [message, setMessage] = useState("");
  const [findings, setFindings] = useState<FabReviewFinding[] | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [imageName, setImageName] = useState<string | null>(null);
  if (!project) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!project || !message.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const result = await api.getFabReviewDraft(project, message);
      setFindings(result.findings);
      setDraft(result.draft_reply_md);
    } catch (exc) {
      setFindings(null);
      setDraft(null);
      setError(exc instanceof Error ? exc.message : "fab review failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <h1>Fab review</h1>
      <form onSubmit={submit} className="card" style={{ marginBottom: "1rem" }}>
        <label htmlFor="fab-message">Paste the fabrication review message</label>
        <textarea
          id="fab-message"
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          rows={7}
          style={{ width: "100%", marginTop: "0.5rem" }}
          placeholder="Example: R1 annular ring is too small…"
        />
        <label>Optional fabrication image<input type="file" accept="image/*" onChange={(event) => setImageName(event.target.files?.[0]?.name ?? null)} /></label>
        {imageName && <p className="muted">Attached image: {imageName}. The deterministic backend does not analyze images yet; findings come only from the pasted text.</p>}
        <button type="submit" disabled={loading || !message.trim()}>
          {loading ? "Checking…" : "Check message"}
        </button>
      </form>
      {error && <p role="alert">{error}</p>}

      {draft && (
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <h2>Draft reply — human must review before sending</h2>
            <button
              type="button"
              onClick={async () => {
                await navigator.clipboard.writeText(draft);
                setCopied(true);
              }}
            >
              Copy draft
            </button>
          </div>
          {copied && <p role="status">Copied.</p>}
          <pre className="plan-markdown">{draft}</pre>
        </div>
      )}
      {findings === null ? (
        <EmptyState
          title="No fab message checked"
          hint="Paste a real fabrication review message. PCBai will parse it deterministically; it never sends a reply."
        />
      ) : findings.length === 0 ? (
        <EmptyState
          title="No fabrication concerns recognized"
          hint="The deterministic parser found no designator or manufacturing concern in this message. Read the original message before deciding."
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
      )}
    </div>
  );
}
