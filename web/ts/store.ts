/**
 * 存档层（localStorage）：对应 Python 版的 Store（SQLite）。
 * 一条存档 = 一局的完整状态（Run.toDict）+ 元信息。
 */

const PREFIX = "umaps:run:";
const INDEX_KEY = "umaps:runs";

export interface SaveMeta {
  id: string;
  uma_id: number;
  seed: string;          // 64 位整数用字符串保存
  skin_id: string | null;
  card_ids: number[];
  updated_at: number;
  finished: boolean;
  grade: string;
  state: any;
}

function readIndex(): string[] {
  try {
    const raw = localStorage.getItem(INDEX_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr : [];
  } catch {
    return [];
  }
}

function writeIndex(ids: string[]): void {
  try {
    localStorage.setItem(INDEX_KEY, JSON.stringify(ids));
  } catch { /* 存储满等异常忽略 */ }
}

export function saveRun(meta: SaveMeta): void {
  try {
    localStorage.setItem(PREFIX + meta.id, JSON.stringify(meta));
    const ids = readIndex();
    if (!ids.includes(meta.id)) {
      ids.push(meta.id);
      writeIndex(ids);
    }
  } catch (e) {
    console.warn("save run failed", e);
  }
}

export function loadRun(id: string): SaveMeta | null {
  try {
    const raw = localStorage.getItem(PREFIX + id);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function listRuns(): SaveMeta[] {
  const out: SaveMeta[] = [];
  for (const id of readIndex()) {
    const meta = loadRun(id);
    if (meta) out.push(meta);
  }
  return out.sort((a, b) => b.updated_at - a.updated_at);
}

export function deleteRun(id: string): void {
  try {
    localStorage.removeItem(PREFIX + id);
    writeIndex(readIndex().filter((x) => x !== id));
  } catch { /* ignore */ }
}
