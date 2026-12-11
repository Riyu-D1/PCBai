import { useEffect, useState } from "react";
import { api, desktopBridge } from "../api/client";
import { Async } from "../components/states";
import { Button } from "../ui/Button";
import { Card, CardHeader } from "../ui/Card";
import { Input } from "../ui/controls";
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
  const [llmBaseUrl, setLlmBaseUrl] = useState("");
  const [llmModel, setLlmModel] = useState("");
  const [llmKey, setLlmKey] = useState("");
  const [desktopLlm, setDesktopLlm] = useState<{ configured: boolean; encryptionAvailable: boolean } | null>(null);

  useEffect(() => {
    const desktop = desktopBridge();
    if (!desktop?.getLlmSettings) return;
    void desktop.getLlmSettings().then((settings) => {
      setLlmBaseUrl(settings.baseUrl);
      setLlmModel(settings.model);
      setDesktopLlm({ configured: settings.configured, encryptionAvailable: settings.encryptionAvailable });
    }).catch(() => setDesktopLlm(null));
  }, []);

  async function saveDesktopLlm() {
    const desktop = desktopBridge();
    if (!desktop?.setLlmSettings) return;
    setMessage(null);
    setError(null);
    try {
      await desktop.setLlmSettings({ baseUrl: llmBaseUrl, model: llmModel });
      if (llmKey.trim()) {
        await desktop.setLlmSecret?.(llmKey.trim());
        setLlmKey("");
      }
      const settings = await desktop.getLlmSettings?.();
      if (settings) setDesktopLlm({ configured: settings.configured, encryptionAvailable: settings.encryptionAvailable });
      setMessage("Desktop LLM settings saved. Restart PCBai so the local API sidecar picks them up.");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "could not save desktop LLM settings");
    }
  }

  async function clearDesktopLlmSecret() {
    const desktop = desktopBridge();
    if (!desktop?.clearLlmSecret) return;
    await desktop.clearLlmSecret();
    const settings = await desktop.getLlmSettings?.();
    if (settings) setDesktopLlm({ configured: settings.configured, encryptionAvailable: settings.encryptionAvailable });
    setMessage("Stored LLM API key cleared. Restart PCBai for the change to take effect.");
  }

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
                {desktopBridge()?.setLlmSettings && (
                  <div className="desktop-secret-editor">
                    <p className="muted">
                      Desktop storage: {desktopLlm?.encryptionAvailable ? "OS-backed encryption available" : "OS-backed encryption unavailable"}; key {desktopLlm?.configured ? "stored" : "not stored"}. The secret is never written into project files.
                    </p>
                    <label htmlFor="llm-base-url">Endpoint base URL</label>
                    <Input id="llm-base-url" value={llmBaseUrl} onChange={(event) => setLlmBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" />
                    <label htmlFor="llm-model">Model</label>
                    <Input id="llm-model" value={llmModel} onChange={(event) => setLlmModel(event.target.value)} placeholder="model name" />
                    <label htmlFor="llm-key">API key</label>
                    <Input id="llm-key" type="password" value={llmKey} onChange={(event) => setLlmKey(event.target.value)} placeholder={desktopLlm?.configured ? "stored; enter a replacement to rotate" : "not stored"} />
                    <div className="button-row">
                      <Button type="button" onClick={saveDesktopLlm} disabled={!desktopLlm?.encryptionAvailable}>Save desktop endpoint</Button>
                      <Button type="button" variant="ghost" onClick={clearDesktopLlmSecret} disabled={!desktopLlm?.configured}>Clear key</Button>
                    </div>
                  </div>
                )}
              </Card>
            </div>
          </div>
        )}
      </Async>
    </div>
  );
}
