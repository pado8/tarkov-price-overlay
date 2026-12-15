// 12-15 사용자: "30미터 안에 안보이게하는거 하지마 처음 여는 맵 기본은 120미터로 하되 사용자가 이 배율을 조정하면
// 그 맵마다 배율이 저장되어있어야해" — 미니맵에서 처음 여는 맵이 다른 맵에서 마지막으로 쓴 배율(예: 리저브 30m)을
// 물려받아 내 주변 ±15m 만 보이던 것(인터체인지 루팅 0개). 미니맵은 맵별 값이 없으면 기본 120m 로 시작한다.

/** 맵을 열 때 시작 배율 — [배율, 그 맵에 기억한 값인가].
 * 그 맵에 기억한 값 → 그 값 / 없으면 미니맵은 miniDefault, 큰 지도는 그 화면의 마지막 배율(lastBig, 전과 같음). */
export function startSpan(
  saved: unknown,
  hasMap: boolean,
  mini: boolean,
  lastBig: number,
  min: number,
  max: number,
  miniDefault: number,
): [number, boolean] {
  const n = Number(saved);
  if (hasMap && saved != null && Number.isFinite(n) && n > 0) return [Math.max(min, Math.min(max, n)), true];
  return [mini ? miniDefault : lastBig, false];
}
