import { useEffect, useState } from "react";
import { watchProject } from "./api/client";

// One mutation typically writes several watched files (journal, board, DRC
// report), and the server polls once per second, so a single logical change
// arrives as a short burst of project-change events. Coalesce the burst into
// one refresh instead of queuing a full refetch wave per file.
const DEBOUNCE_MS = 400;

export function useProjectEvents(project: string | null): number {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!project) return;
    const controller = new AbortController();
    let timer: number | undefined;
    watchProject(
      project,
      () => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => setVersion((value) => value + 1), DEBOUNCE_MS);
      },
      controller.signal,
    ).catch(() => {
      // SSE is an enhancement; screens still work with explicit reloads.
    });
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [project]);
  return version;
}
