// 조회한 열쇠가 퀘스트에 필요한지 — 사이드카 /radar/keyquests 응답을 카드의 퀘스트 목록에 합치고 판정한다(순수 함수, tests/keyQuests.test.mjs).
//
// 카드 목록(used_in_tasks)은 건네주기·숨기기처럼 아이템이 없어지는 목표만 담는다. 열쇠는 문을 여는 데 쓰는 퀘스트가 대부분이라
// 여기서 더하고, 줄마다 '문 열기'·'건네주기'를 붙인다. 자료를 못 받았거나 확인되지 않은 열쇠는 '쓰지 않음'이라고 말하지 않는다.
import { WEAK_ALTERNATIVES } from "./sellAdvice";

export type KeyUse = "open" | "give" | "plant" | "find" | "sell";
export type KeyNeed = "required" | "any" | "maybe" | "optional";
export type KeyMark = { uses?: KeyUse[]; need?: KeyNeed; alts?: string[]; guide?: string | null };
export type KeyQuests<T> = { state: "used" | "none" | "unsure" | "nodata" | "not_key"; quests: (T & KeyMark)[] };

/** 같은 퀘스트는 한 줄로(원래 줄의 개수·FiR 은 그대로 두고 쓰임만 붙인다), 없던 퀘스트는 앞에 더한다. */
export function mergeKeyQuests<T extends { id: string | null }>(rows: T[], kq: KeyQuests<T> | null): (T & KeyMark)[] {
  if (!kq || !kq.quests.length) return rows;
  const by = new Map(kq.quests.filter((q) => q.id).map((q) => [q.id, q]));
  const have = new Set(rows.map((r) => r.id));
  const marked = rows.map((r) => {
    const k = r.id ? by.get(r.id) : undefined;
    return k ? { ...r, uses: k.uses, need: k.need, alts: k.alts, guide: k.guide } : r;
  });
  return [...kq.quests.filter((q) => !q.id || !have.has(q.id)), ...marked];
}

/** 이 줄 때문에 열쇠를 꼭 남겨야 하는지 — '필수 아님'·'고른 길에 따라'·'아무거나' 는 아니다. */
export const keyMust = (q: { need?: KeyNeed; alternatives?: number | null }): boolean =>
  q.need !== "optional" && q.need !== "maybe" && !((q.alternatives ?? 1) > WEAK_ALTERNATIVES);

export type KeyVerdict = { kind: "need" | "maybe" | "done" | "none" | "unsure" | "nodata"; left: number; started: number };

/** rows = 화면에 보이는 진행 상태까지 반영한 줄. 열쇠가 아니거나 아직 답을 못 받았으면 null(줄을 안 띄운다). */
export function keyVerdict(
  rows: { status: string | null; need?: KeyNeed; alternatives?: number | null }[],
  state: KeyQuests<unknown>["state"] | null
): KeyVerdict | null {
  if (!state || state === "not_key") return null;
  const real = rows.filter((r) => !((r.alternatives ?? 1) > WEAK_ALTERNATIVES));
  const open = real.filter((r) => r.status !== "completed" && r.status !== "failed");
  const must = open.filter(keyMust);
  const n = (l: typeof open) => ({ left: l.length, started: l.filter((r) => r.status === "started").length });
  if (must.length) return { kind: "need", ...n(must) };
  if (state === "nodata") return { kind: "nodata", left: 0, started: 0 };
  if (open.length) return { kind: "maybe", ...n(open) };
  if (real.length) return { kind: "done", left: 0, started: 0 };
  // 쓰는 퀘스트가 있다고 받았는데 줄이 없다 = 반대 진영 전용뿐이라 걸러진 것 → 내 진영에는 쓰지 않는다
  return { kind: state === "unsure" ? "unsure" : "none", left: 0, started: 0 };
}
