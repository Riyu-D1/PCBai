import { useEffect, useState, type ReactNode } from "react";
import { ApiUnavailable } from "../api/client";
import { StateBlock } from "../ui/StateBlock";

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return <StateBlock title={title} hint={hint} testId="empty-state" />;
}

export function LoadingState() {
  return <StateBlock title="Loading project data" hint="Reading the local KiCad project and PCBai artifacts." testId="loading-state" />;
}

export function ErrorState({ error }: { error: Error }) {
  const offline = error instanceof ApiUnavailable;
  return (
    <StateBlock
      title={offline ? "API server not running" : "Failed to load"}
      hint={offline ? "Start the local PCBai API server with `pcbai serve` and reload." : error.message}
      tone="danger"
      testId="error-state"
    />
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
    // Keep previous data visible while refreshing: resetting to the loading
    // state here unmounts children (and any status messages they render) for
    // the whole refetch, which cascades badly when file-watch events arrive
    // in bursts.
    setState((previous) => (previous.kind === "data" ? previous : { kind: "loading" }));
    load()
      .then((data) => {
        if (!cancelled) setState({ kind: "data", data });
      })
      .catch((error) => {
        if (!cancelled) setState((previous) => (previous.kind === "data" ? previous : { kind: "error", error }));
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
