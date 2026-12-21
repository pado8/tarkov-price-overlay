// 12-19 주말 점검 app-077: 화면 오류 경계(ErrorBoundary)의 '설정 초기화' — 시험할 수 있게 저장소를 인자로 받는 순수 함수로 뗌.
// 초기화해도 남기는 것: 설치 번호·통계 동의/안내·통계 대기열과 하루 요약(통계가 끊기거나 두 번 세지 않게).
export const KEEP_ON_RESET = /^tarkov\.(installId|statsConsent|statsNoticeShown|stats\.)/;
export const SNAPSHOT_KEY = "tarkov.crashResetSnapshot"; // 초기화 직전 값(한 벌) — 잘못 눌렀을 때 손으로 되살릴 수 있게

type Store = Pick<Storage, "length" | "key" | "getItem" | "setItem" | "removeItem">;

/** 남길 키 밖의 앱 설정을 지우고 지운 개수를 돌려준다. 지우기 전 전체를 SNAPSHOT_KEY 에 한 벌(너무 크면 사본 없이). */
export function resetUiSettings(store: Store, now = Date.now()): number {
  const all: Record<string, string> = {};
  const drop: string[] = [];
  for (let i = 0; i < store.length; i++) {
    const k = store.key(i);
    if (!k || k === SNAPSHOT_KEY) continue;
    all[k] = store.getItem(k) ?? "";
    if (!KEEP_ON_RESET.test(k)) drop.push(k);
  }
  try {
    store.setItem(SNAPSHOT_KEY, JSON.stringify({ at: now, all }));
  } catch {}
  for (const k of drop) store.removeItem(k);
  return drop.length;
}
