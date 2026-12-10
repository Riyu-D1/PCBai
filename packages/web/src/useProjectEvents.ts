import { useEffect, useState } from "react";
import { watchProject } from "./api/client";

export function useProjectEvents(project: string | null): number {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!project) return;
    const controller = new AbortController();
    watchProject(
      project,
      () => setVersion((value) => value + 1),
      controller.signal,
    ).catch(() => {
      // SSE is an enhancement; screens still work with explicit reloads.
    });
    return () => controller.abort();
  }, [project]);
  return version;
}
