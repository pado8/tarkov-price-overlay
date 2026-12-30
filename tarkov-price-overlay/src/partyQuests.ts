// 파티원 진행 퀘스트 공유 → '같이 할 맵' 추천 — 목록 검사·메시지·보낼 때 정하기(화면·소켓 없음, tests/partyQuests.test.mjs).
// 파티 Worker 는 {t:"q"} 를 다른 멤버에게 넘기기만 하고 기억하지 않는다. 그래서 새 사람이 들어오면(join) 기존 멤버가 한 번 다시 보낸다.
// 추천 계산은 사이드카(POST /radar/partyquests)가 한다 — 퀘스트→맵 자료가 거기 있다.

export type QuestList = { m: "regular" | "pve"; s: string[] };

export const Q_MAX = 60; // 서버(Q_MAX_IDS)·사이드카(PARTY_Q_MAX)와 같은 값
export const Q_MIN_MS = 5500; // 서버는 멤버당 5초에 1개만 받는다 → 여유를 두고 5.5초
const ID_RE = /^[0-9a-f]{24}$/;

/** 받은 값·내 값을 같은 모양으로 — 모드가 이상하거나 목록이 아니면 null, 틀린 id·중복은 빼고 정렬, 60개까지. */
export function cleanList(v: unknown): QuestList | null {
  if (!v || typeof v !== "object") return null;
  const o = v as { m?: unknown; s?: unknown };
  const m = o.m === "pve" ? "pve" : o.m === "regular" ? "regular" : null;
  if (!m || !Array.isArray(o.s)) return null;
  const s = [...new Set(o.s.filter((x): x is string => typeof x === "string" && ID_RE.test(x)))].sort().slice(0, Q_MAX);
  return { m, s };
}

/** 서버로 보낼 글자 — 반드시 {"t":"q" 로 시작해야 한다(서버가 1KB 넘는 메시지는 이 머리글만 받는다). */
export function qMessage(l: QuestList): string {
  return JSON.stringify({ t: "q", m: l.m, s: l.s });
}

/**
 * 지금 보낼 글자를 정한다. null = 보낼 것 없음.
 * - 공유를 켰고 내 목록을 알면 그 목록. 마지막으로 보낸 것과 같으면 안 보낸다(force = 새 사람이 들어와 다시 보내야 할 때).
 * - 공유를 껐는데 전에 목록을 보낸 적이 있으면 빈 목록을 한 번 보내 거둬들인다.
 */
export function nextMessage(mine: QuestList | null, share: boolean, lastSent: string, force: boolean): string | null {
  if (!share) {
    if (!lastSent) return null;
    const last = cleanList(safeParse(lastSent));
    if (!last || last.s.length === 0) return null;
    return qMessage({ m: last.m, s: [] });
  }
  if (!mine) return null;
  const msg = qMessage(mine);
  return !force && msg === lastSent ? null : msg;
}

function safeParse(s: string): unknown {
  try {
    return JSON.parse(s);
  } catch {
    return null;
  }
}

/**
 * 파티원만 하는 퀘스트를 내 지도에도 그리려고 사이드카(POST /radar/partyquests/show)에 알릴 값.
 * 끄거나 보낼 사람이 없으면 빈 목록(= 지도에서 지움)과 빈 표식. 표식(sig)은 사이드카가 /radar 응답에 돌려준다 —
 * 사이드카가 다시 떠서 목록을 잊었는지 앱이 그것으로 안다.
 */
export function showPayload(mine: QuestList | null, friends: Record<string, QuestList>, on: boolean):
  { m: "regular" | "pve"; members: { mid: string; s: string[] }[]; sig: string } {
  const m = mine?.m ?? "regular";
  const members = on ? sameModeMembers(mine, friends).filter((x) => x.s.length > 0) : [];
  if (!members.length) return { m, members: [], sig: "" };
  const body = m + "|" + members.map((x) => x.mid + ":" + x.s.join(",")).join("|");
  let h = 5381;
  for (let i = 0; i < body.length; i++) h = ((h * 33) ^ body.charCodeAt(i)) >>> 0;
  return { m, members, sig: `${members.length}-${h.toString(36)}` };
}

/** 추천 계산에 넘길 파티원 — 나와 같은 모드이고 목록을 보낸 사람만. */
export function sameModeMembers(mine: QuestList | null, friends: Record<string, QuestList>): { mid: string; s: string[] }[] {
  if (!mine) return [];
  return Object.entries(friends)
    .filter(([, l]) => l.m === mine.m)
    .map(([mid, l]) => ({ mid, s: l.s }))
    .sort((a, b) => a.mid.localeCompare(b.mid));
}
