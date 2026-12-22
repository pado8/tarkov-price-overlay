// 12-19 주말 점검 app-077: 화면 오류 경계(ErrorBoundary)의 '설정 초기화' — 시험할 수 있게 저장소를 인자로 받는 순수 함수로 뗌.
// 초기화해도 남기는 것: 설치 번호·통계 동의/안내·통계 대기열과 하루 요약(통계가 끊기거나 두 번 세지 않게).
// + 지도 자료 보내기 동의(거절한 PC 가 초기화 뒤 다시 보내는 쪽이 되지 않게).
export const KEEP_ON_RESET = /^tarkov\.(installId|statsConsent|statsNoticeShown|stats\.|mapShare\.)/;
// 안내 문구가 "퀘스트 진행·은신처는 그대로"라고 말한다 — 진행 자료는 값이 멀쩡한 JSON(객체·배열)일 때만 남긴다
// (깨진 값이 화면 오류의 원인일 수 있어 그때는 같이 지운다. 지운 값은 사본에 남는다).
export const KEEP_PROGRESS = /^tarkov\.(hideoutLevels|hideoutMgmtLevel|manualQuestDone|manualQuestStarted|prestigeSeen|questResetSeen|radar\.(doneObjectives|myLabels|plans|planSel|myKeys|myKeysOff)|keySpawns\.pinned)$/;
function keepProgress(k: string, v: string): boolean {
  if (!KEEP_PROGRESS.test(k)) return false;
  try {
    const o = JSON.parse(v);
    return o !== null && o !== undefined;
  } catch {
    return false;
  }
}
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
    if (!KEEP_ON_RESET.test(k) && !keepProgress(k, all[k])) drop.push(k);
  }
  try {
    store.setItem(SNAPSHOT_KEY, JSON.stringify({ at: now, all }));
  } catch {}
  for (const k of drop) store.removeItem(k);
  return drop.length;
}
