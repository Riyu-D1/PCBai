import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readRecovery, saveRecoveryDraft } from "./recovery";
import { useAutosaveState } from "./useAutosave";

describe("useAutosaveState", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.useFakeTimers();
  });

  afterEach(() => vi.useRealTimers());

  it("debounces draft writes and flushes them", () => {
    const { result } = renderHook(() => useAutosaveState("p1"));

    act(() => {
      result.current.saveDraft("board", { ref: "R1", x: 1, y: 2, rotation: 45, side: "Top" });
    });

    expect(result.current.savePhase).toBe("saving");
    expect(result.current.recoveryAvailable).toBe(false);
    expect(readRecovery("p1")).toBeNull();

    act(() => {
      vi.advanceTimersByTime(400);
    });

    expect(result.current.savePhase).toBe("saved");
    expect(result.current.recoveryAvailable).toBe(false);
    expect(readRecovery("p1")?.drafts.board?.rotation).toBe(45);
  });

  it("Ctrl+S-style flush writes pending state immediately", () => {
    const { result } = renderHook(() => useAutosaveState("p1"));

    act(() => {
      result.current.saveDraft("schematic", { ref: "R1", value: "11k", footprint: "0603", lcsc: "", dnp: false });
      result.current.flush();
    });

    expect(readRecovery("p1")?.drafts.schematic?.value).toBe("11k");
    expect(result.current.savePhase).toBe("saved");
  });

  it("restores stored drafts explicitly and discard clears them", () => {
    saveRecoveryDraft("p1", "board", { ref: "R1", x: 1, y: 2, rotation: 45, side: "Top" });
    const { result } = renderHook(() => useAutosaveState("p1"));

    expect(result.current.recovery?.drafts.board?.rotation).toBe(45);
    expect(result.current.recoveryAvailable).toBe(true);
    expect(result.current.restoreVersion).toBe(0);

    act(() => result.current.restoreRecovery());
    expect(result.current.recoveryAvailable).toBe(false);
    expect(result.current.restoreVersion).toBe(1);
    expect(result.current.restoredDrafts.board?.rotation).toBe(45);

    act(() => result.current.consumeRestoredDraft("board"));
    expect(result.current.restoredDrafts.board).toBeUndefined();

    act(() => result.current.discardRecovery());
    expect(result.current.recovery).toBeNull();
    expect(readRecovery("p1")).toBeNull();
  });

  it("clearing a dirty section preserves another recovered section", () => {
    saveRecoveryDraft("p1", "board", { ref: "R1", x: 1, y: 2, rotation: 45, side: "Top" });
    const { result } = renderHook(() => useAutosaveState("p1"));

    act(() => {
      result.current.saveDraft("schematic", { ref: "R1", value: "11k", footprint: "0603", lcsc: "", dnp: false });
      result.current.flush();
    });
    expect(readRecovery("p1")?.drafts.schematic?.value).toBe("11k");

    act(() => {
      result.current.saveDraft("board", null);
      result.current.flush();
    });

    expect(readRecovery("p1")?.drafts.board).toBeUndefined();
    expect(readRecovery("p1")?.drafts.schematic?.value).toBe("11k");
  });
});
