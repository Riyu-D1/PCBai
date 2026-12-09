import { useEffect, useState, type ReactNode } from "react";
import { ApiUnavailable } from "../api/client";

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="state-box" data-testid="empty-state">
      <strong>{title}</strong>
      {hint && <p style={{ marginBottom: 0 }}>{hint}</p>}
    </div>
  );
}

export function LoadingState() {
  return (
    <div className="state-box" data-testid="loading-state">
      Loading…
    </div>
  );
}

export function ErrorState({ error }: { error: Error }) {
  const offline = error instanceof ApiUnavailable;
  return (
    <div className="state-box" data-testid="error-state">
      <strong>{offline ? "API server not running" : "Failed to load"}</strong>
      <p style={{ marginBottom: 0 }}>
        {offline
          ? "Start the local PCBai API server (uvicorn on port 8000) and reload."
          : error.message}
      </p>
    </div>
  );
}

interface AsyncProps<T> {
  load: () => Promise<T>;
  deps?: unknown[];
  children: (data: T) => ReactNode;
}

export function Async<T>({ load, deps = [], children }: AsyncProps<T>) {
  const [state, setState] = useState<
    | { kind: "loading" }
    | { kind: "error"; error: Error }
    | { kind: "data"; data: T }
  >({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    load()
      .then((data) => {
        if (!cancelled) setState({ kind: "data", data });
      })
      .catch((error) => {
        if (!cancelled) setState({ kind: "error", error });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  if (state.kind === "loading") return <LoadingState />;
  if (state.kind === "error") return <ErrorState error={state.error} />;
  return <>{children(state.data)}</>;
}
