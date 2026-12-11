export type BoardRecoveryDraft = {
  ref: string | null;
  x: number;
  y: number;
  rotation: number;
  side: "Top" | "Bottom";
};

export type SchematicRecoveryDraft = {
  ref: string | null;
  value: string;
  footprint: string;
  lcsc: string;
  dnp: boolean;
};

export type RecoveryDrafts = {
  board?: BoardRecoveryDraft;
  schematic?: SchematicRecoveryDraft;
};

export type RecoverySection = keyof RecoveryDrafts;

export type RecoveryRecord = {
  version: 1;
  project: string;
  updatedAt: string;
  drafts: RecoveryDrafts;
};

const PREFIX = "pcbai-recovery-v1:";

function keyFor(project: string): string {
  return `${PREFIX}${project}`;
}

function validRecord(value: unknown): RecoveryRecord | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Partial<RecoveryRecord>;
  if (record.version !== 1 || typeof record.project !== "string" || !record.project) return null;
  if (typeof record.updatedAt !== "string" || !record.updatedAt) return null;
  if (!record.drafts || typeof record.drafts !== "object" || Array.isArray(record.drafts)) return null;
  return record as RecoveryRecord;
}

function parse(raw: string | null): RecoveryRecord | null {
  if (!raw) return null;
  try {
    return validRecord(JSON.parse(raw));
  } catch {
    return null;
  }
}

function hasDrafts(drafts: RecoveryDrafts): boolean {
  return Object.values(drafts).some((draft) => draft && typeof draft === "object");
}

export function readRecovery(project: string): RecoveryRecord | null {
  const record = parse(window.localStorage.getItem(keyFor(project)));
  return record?.project === project ? record : null;
}

export function writeRecovery(project: string, drafts: RecoveryDrafts): RecoveryRecord | null {
  if (!hasDrafts(drafts)) {
    clearRecovery(project);
    return null;
  }
  const record: RecoveryRecord = {
    version: 1,
    project,
    updatedAt: new Date().toISOString(),
    drafts,
  };
  window.localStorage.setItem(keyFor(project), JSON.stringify(record));
  return record;
}

export function saveRecoveryDraft<S extends RecoverySection>(
  project: string,
  section: S,
  draft: RecoveryDrafts[S] | null,
): RecoveryRecord | null {
  const drafts: RecoveryDrafts = { ...(readRecovery(project)?.drafts ?? {}) };
  if (draft === null) {
    delete drafts[section];
  } else {
    drafts[section] = draft;
  }
  return writeRecovery(project, drafts);
}

export function clearRecovery(project: string): void {
  window.localStorage.removeItem(keyFor(project));
}

export function listRecoveries(): RecoveryRecord[] {
  const records: RecoveryRecord[] = [];
  for (let index = 0; index < window.localStorage.length; index += 1) {
    const key = window.localStorage.key(index);
    if (!key?.startsWith(PREFIX)) continue;
    const record = parse(window.localStorage.getItem(key));
    if (record && key === keyFor(record.project) && hasDrafts(record.drafts)) records.push(record);
  }
  return records.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
}
