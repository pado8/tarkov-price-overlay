// 임시 번호로 넣어 둔 퀘스트가 게임 번호를 찾아 옮겨 가면, 이 PC 에 저장해 둔 표시(직접 추가·직접 달성·숨김)도
// 새 번호로 고친다. 옮긴 표({옛 번호: 새 번호})는 엔진이 알려 준다. 백업을 복원하면 옛 번호가 되살아나므로
// 앱이 켜질 때마다 다시 본다.

export type IdMap = Readonly<Record<string, string>>;
export const QUEST_IDS_RENAMED_EVT = "tarkov-quest-ids-renamed";

const STARTED_KEY = "tarkov.manualQuestStarted";
const DONE_KEY = "tarkov.manualQuestDone";
const HIDDEN_KEY = "tarkov.radar.hiddenQuests";

const to = (map: IdMap, id: string): string => (typeof map[id] === "string" ? map[id] : id);

/** 모드별 번호 목록({모드: [번호]}). 바뀐 것이 없으면 null. */
export function renameIdLists(all: unknown, map: IdMap): Record<string, string[]> | null {
  if (!all || typeof all !== "object" || Array.isArray(all)) return null;
  let changed = false;
  const out: Record<string, unknown> = {};
  for (const [m, ids] of Object.entries(all as Record<string, unknown>)) {
    if (!Array.isArray(ids)) {
      out[m] = ids;
      continue;
    }
    const next = [...new Set(ids.map((x) => (typeof x === "string" ? to(map, x) : x)))];
    if (next.length !== ids.length || next.some((x, i) => x !== ids[i])) changed = true;
    out[m] = next;
  }
  return changed ? (out as Record<string, string[]>) : null;
}

/** 번호가 든 항목 목록([{id, …}]) — 새 번호가 이미 있으면 옛 항목은 뺀다. 바뀐 것이 없으면 null. */
export function renameIdRows<T extends { id?: unknown }>(rows: unknown, map: IdMap): T[] | null {
  if (!Array.isArray(rows)) return null;
  let changed = false;
  const seen = new Set<string>();
  const out: T[] = [];
  for (const r of rows as T[]) {
    if (!r || typeof r !== "object" || typeof r.id !== "string") {
      out.push(r);
      continue;
    }
    const id = to(map, r.id);
    if (id !== r.id) changed = true;
    if (seen.has(id)) {
      changed = true;
      continue;
    }
    seen.add(id);
    out.push(id === r.id ? r : { ...r, id });
  }
  return changed ? out : null;
}

/** 번호 목록([번호]). 바뀐 것이 없으면 null. */
export function renameIdList(ids: unknown, map: IdMap): string[] | null {
  const r = renameIdLists({ _: ids }, map);
  return r ? r._ : null;
}

function rewrite(store: Storage, key: string, fn: (v: unknown) => unknown | null): boolean {
  try {
    const raw = store.getItem(key);
    if (!raw) return false;
    const next = fn(JSON.parse(raw));
    if (next == null) return false;
    store.setItem(key, JSON.stringify(next));
    return true;
  } catch {
    return false;
  }
}

/** 저장값을 새 번호로 고치고, 고친 저장 칸 이름을 돌려준다. more 로 다른 저장 칸을 더할 수 있다. */
export function applyQuestIdRename(store: Storage, map: IdMap | null | undefined, more: Record<string, (v: unknown, map: IdMap) => unknown | null> = {}): string[] {
  if (!map || typeof map !== "object" || !Object.keys(map).length) return [];
  const jobs: Record<string, (v: unknown, map: IdMap) => unknown | null> = {
    [STARTED_KEY]: renameIdLists,
    [DONE_KEY]: renameIdLists,
    [HIDDEN_KEY]: renameIdRows,
    ...more,
  };
  return Object.entries(jobs)
    .filter(([key, fn]) => rewrite(store, key, (v) => fn(v, map)))
    .map(([key]) => key);
}
