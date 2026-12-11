import { beforeEach, describe, expect, it } from "vitest";
import { listRecoveries, readRecovery, saveRecoveryDraft, clearRecovery } from "./recovery";

describe("recovery draft store", () => {
  beforeEach(() => window.localStorage.clear());

  it("stores, merges, lists, and removes inspector drafts", () => {
    saveRecoveryDraft("board-key", "board", { ref: "R1", x: 1, y: 2, rotation: 45, side: "Top" });
    saveRecoveryDraft("board-key", "schematic", { ref: "R1", value: "11k", footprint: "0603", lcsc: "C1", dnp: false });

    const stored = readRecovery("board-key");
    expect(stored?.version).toBe(1);
    expect(stored?.project).toBe("board-key");
    expect(stored?.updatedAt).toBeTruthy();
    expect(stored?.drafts.board?.rotation).toBe(45);
    expect(stored?.drafts.schematic?.value).toBe("11k");
    expect(listRecoveries().map((item) => item.project)).toEqual(["board-key"]);

    saveRecoveryDraft("board-key", "board", null);
    expect(readRecovery("board-key")?.drafts.board).toBeUndefined();
    expect(readRecovery("board-key")?.drafts.schematic?.value).toBe("11k");

    saveRecoveryDraft("board-key", "schematic", null);
    expect(readRecovery("board-key")).toBeNull();
    expect(listRecoveries()).toEqual([]);
  });

  it("ignores malformed or foreign recovery data", () => {
    window.localStorage.setItem("pcbai-recovery-v1:bad", "not json");
    window.localStorage.setItem("pcbai-recovery-v1:wrong", JSON.stringify({ version: 2, project: "wrong", drafts: {} }));
    window.localStorage.setItem("unrelated", "{}");

    expect(readRecovery("bad")).toBeNull();
    expect(readRecovery("wrong")).toBeNull();
    expect(listRecoveries()).toEqual([]);
  });

  it("clears one project without clearing another", () => {
    saveRecoveryDraft("one", "board", { ref: "R1", x: 1, y: 2, rotation: 0, side: "Top" });
    saveRecoveryDraft("two", "board", { ref: "U1", x: 3, y: 4, rotation: 90, side: "Bottom" });

    clearRecovery("one");

    expect(readRecovery("one")).toBeNull();
    expect(readRecovery("two")?.drafts.board?.ref).toBe("U1");
  });
});
