import { FormEvent, ReactNode, useEffect, useState } from "react";
import { hasSession, login } from "../api/client";

export default function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"checking" | "needed" | "ready">("checking");
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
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
      <div style={{ maxWidth: "34rem", margin: "4rem auto" }} className="card">
        <h1>Sign in to PCBai</h1>
        <p style={{ color: "#8b98a8" }}>
          Start the API with <code>pcbai serve</code> and paste the token it
          prints. The token protects project files on this machine from other
          local processes and browser pages.
        </p>
        <form onSubmit={submit}>
          <input
            aria-label="API token"
            type="password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            style={{ width: "100%", marginBottom: "0.75rem" }}
          />
          <button type="submit">Sign in</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </div>
    );
  }
  return <>{children}</>;
}
