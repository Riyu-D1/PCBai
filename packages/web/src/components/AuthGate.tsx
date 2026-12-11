import { FormEvent, ReactNode, useEffect, useState } from "react";
import { hasSession, login } from "../api/client";

export default function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"checking" | "needed" | "ready">("checking");
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams(window.location.search);
    const urlToken = params.get("token");
    if (urlToken) {
      window.localStorage.setItem("pcbai-api-token", urlToken);
      params.delete("token");
      const suffix = params.size ? `?${params.toString()}` : "";
      window.history.replaceState(null, "", `${window.location.pathname}${suffix}${window.location.hash}`);
    }
    (async () => {
      if (await hasSession()) {
        if (!cancelled) setState("ready");
      } else if (!cancelled) {
        window.localStorage.removeItem("pcbai-api-token");
        setState("needed");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await login(token.trim());
      setState("ready");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "sign-in failed");
    }
  }

  if (state === "checking") {
    return <div className="state-box">Checking local API session…</div>;
  }
  if (state === "needed") {
    return (
      <div className="ui-card auth-card">
        <h1>Sign in to PCBai</h1>
        <p className="muted">
          Start the API with <code>pcbai serve</code> and open the one-click URL it
          prints, or paste the token here. The token protects project files on this machine from other
          local processes and browser pages.
        </p>
        <form onSubmit={submit}>
          <input
            aria-label="API token"
            type="password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            className="auth-token-input"
          />
          <button type="submit">Sign in</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </div>
    );
  }
  return <>{children}</>;
}
