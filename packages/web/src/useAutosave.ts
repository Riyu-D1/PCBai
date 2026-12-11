import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  clearRecovery,
  readRecovery,
  writeRecovery,
  type RecoveryDrafts,
  type RecoveryRecord,
  type RecoverySection,
} from "./recovery";

export type SavePhase = "saved" | "saving";

export type AutosaveState = {
  recovery: RecoveryRecord | null;
  recoveryAvailable: boolean;
  restoredDrafts: RecoveryDrafts;
  restoreVersion: number;
  savePhase: SavePhase;
  saveDraft: <S extends RecoverySection>(section: S, draft: RecoveryDrafts[S] | null) => void;
  flush: () => void;
  restoreRecovery: () => void;
  consumeRestoredDraft: (section: RecoverySection) => void;
  discardRecovery: () => void;
};

type PendingDrafts = Partial<Record<RecoverySection, RecoveryDrafts[RecoverySection] | null>>;

export function useAutosaveState(project: string): AutosaveState {
  const [recovery, setRecovery] = useState<RecoveryRecord | null>(() => readRecovery(project));
  const [recoveryAvailable, setRecoveryAvailable] = useState(() => readRecovery(project) !== null);
  const [restoredDrafts, setRestoredDrafts] = useState<RecoveryDrafts>({});
  const [restoreVersion, setRestoreVersion] = useState(0);
  const [savePhase, setSavePhase] = useState<SavePhase>("saved");
  const pendingRef = useRef<PendingDrafts>({});
  const timerRef = useRef<number | undefined>(undefined);

  const flush = useCallback(() => {
    if (timerRef.current !== undefined) {
      window.clearTimeout(timerRef.current);
      timerRef.current = undefined;
    }
    const pending = pendingRef.current;
    pendingRef.current = {};
    if (Object.keys(pending).length === 0) return;
    const drafts: RecoveryDrafts = { ...(readRecovery(project)?.drafts ?? {}) };
    for (const [section, draft] of Object.entries(pending) as Array<[RecoverySection, RecoveryDrafts[RecoverySection] | null]>) {
      if (draft === null) {
        delete drafts[section];
      } else {
        drafts[section] = draft as never;
      }
    }
    setRecovery(writeRecovery(project, drafts));
    setSavePhase("saved");
  }, [project]);

  useEffect(() => {
    const stored = readRecovery(project);
    setRecovery(stored);
    setRecoveryAvailable(stored !== null);
    setRestoredDrafts({});
    setRestoreVersion(0);
    setSavePhase("saved");
    return flush;
  }, [project, flush]);

  const saveDraft = useCallback(
    <S extends RecoverySection>(section: S, draft: RecoveryDrafts[S] | null) => {
      pendingRef.current = { ...pendingRef.current, [section]: draft };
      setSavePhase("saving");
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(flush, 350);
    },
    [flush],
  );

  const restoreRecovery = useCallback(() => {
    if (!recovery) return;
    setRestoredDrafts(recovery.drafts);
    setRecoveryAvailable(false);
    setRestoreVersion((version) => version + 1);
    setSavePhase("saved");
  }, [recovery]);

  const consumeRestoredDraft = useCallback((section: RecoverySection) => {
    setRestoredDrafts((drafts) => {
      const next = { ...drafts };
      delete next[section];
      return next;
    });
  }, []);

  const discardRecovery = useCallback(() => {
    if (timerRef.current !== undefined) {
      window.clearTimeout(timerRef.current);
      timerRef.current = undefined;
    }
    pendingRef.current = {};
    clearRecovery(project);
    setRecovery(null);
    setRecoveryAvailable(false);
    setSavePhase("saved");
  }, [project]);

  return {
    recovery,
    recoveryAvailable,
    restoredDrafts,
    restoreVersion,
    savePhase,
    saveDraft,
    flush,
    restoreRecovery,
    consumeRestoredDraft,
    discardRecovery,
  };
}

export const AutosaveContext = createContext<AutosaveState | null>(null);

export function useAutosave(): AutosaveState {
  const value = useContext(AutosaveContext);
  if (!value) throw new Error("useAutosave must be used inside AutosaveContext");
  return value;
}

