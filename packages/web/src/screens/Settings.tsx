import { useState } from "react";
import { api } from "../api/client";
import { Async } from "../components/states";
import { Button } from "../ui/Button";
import { Card, CardHeader } from "../ui/Card";
import { formatDateTime } from "../ui/format";
import { PageHeader } from "../ui/PageHeader";
import { Pill, statusTone } from "../ui/Pill";

function boolText(value: boolean): string {
  return value ? "configured" : "not configured";
}

export default function Settings() {
  const [refreshing, setRefreshing] = useState(false);
  const [reload, setReload] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refreshSnapshot() {
    setRefreshing(true);
    setMessage(null);
    setError(null);
    try {
      const result = await api.refreshSnapshot();
      setMessage(`Snapshot refreshed: ${result.row_count.toLocaleString()} rows, published ${result.published_at ?? "unknown"}.`);
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "snapshot refresh failed");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="workspace-narrow">
      <PageHeader title="Settings" eyebrow="Local machine">
        Local tool, supplier-data, and optional endpoint status. Secrets are never displayed.
      </PageHeader>
      {message && <p role="status">{message}</p>}
      {error && <p role="alert">{error}</p>}
      <Async load={() => api.getSettingsStatus()} deps={[reload]}>
        {(settings) => (
          <div>
            <div className="cards-grid">
              <Card>
                <span className="metric-label">Edition</span>
                <span className="metric-value">{settings.edition}</span>
                <p className="muted">Community edition. No accounts, billing, licence keys, or telemetry.</p>
              </Card>
              <Card>
                <span className="metric-label">KiCad CLI</span>
                <span className="metric-value">{settings.kicad.version ?? "not found"}</span>
                <p className="muted" title={settings.kicad.path ?? settings.kicad.error ?? undefined}>
                  {settings.kicad.available ? "Detected on this machine" : settings.kicad.error}
                </p>
              </Card>
              <Card>
                <span className="metric-label">Telemetry</span>
                <span className="metric-value">{settings.telemetry.mode}</span>
                <p className="muted">Telemetry is not implemented and remains off.</p>
              </Card>
            </div>

            <Card>
              <CardHeader
                title="Parts snapshot"
                action={<Button type="button" onClick={refreshSnapshot} disabled={refreshing}>{refreshing ? "Refreshing…" : "Refresh snapshot"}</Button>}
              />
              <dl>
                <dt>Status</dt>
                <dd><Pill tone={settings.parts_snapshot.stale ? "warning" : settings.parts_snapshot.configured ? "success" : "neutral"}>{settings.parts_snapshot.configured ? (settings.parts_snapshot.stale ? "stale" : "configured") : "not configured"}</Pill></dd>
                <dt>Snapshot date</dt>
                <dd>{settings.parts_snapshot.snapshot_date ?? "unknown"}</dd>
                <dt>Rows</dt>
                <dd>{settings.parts_snapshot.row_count?.toLocaleString() ?? "unknown"}</dd>
                <dt>Fetched</dt>
                <dd><span title={settings.parts_snapshot.fetched_at ?? undefined}>{formatDateTime(settings.parts_snapshot.fetched_at)}</span></dd>
                <dt>Database</dt>
                <dd className="path-label" title={settings.parts_snapshot.path ?? undefined}>{settings.parts_snapshot.path ?? "not downloaded"}</dd>
              </dl>
            </Card>

            <div className="cards-grid">
              <Card>
                <CardHeader title="JLC Open API" />
                <p><Pill tone={statusTone(settings.jlc_api.configured ? "configured" : "not configured")}>{boolText(settings.jlc_api.configured)}</Pill></p>
                <p className="muted">
                  app id {settings.jlc_api.app_id ? "set" : "missing"} · access key {settings.jlc_api.access_key ? "set" : "missing"} · secret key {settings.jlc_api.secret_key ? "set" : "missing"}
                </p>
              </Card>
              <Card>
                <CardHeader title="Optional LLM endpoint" />
                <p><Pill tone={statusTone(settings.llm.configured ? "configured" : "not configured")}>{boolText(settings.llm.configured)}</Pill></p>
                <p className="muted">
                  {settings.llm.configured ? `${settings.llm.model ?? "configured model"} through ${settings.llm.base_url}` : "Set PCBAI_LLM_BASE_URL and PCBAI_LLM_API_KEY on the local API server to enable drafting."}
                </p>
              </Card>
            </div>
          </div>
        )}
      </Async>
    </div>
  );
}
