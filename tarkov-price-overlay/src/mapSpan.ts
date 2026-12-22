// 미니맵에서 처음 여는 맵이 다른 맵에서 마지막으로 쓴 배율(예: 30m)을 물려받으면 내 주변만 좁게 보인다.
// 미니맵은 맵별 값이 없으면 기본 120m 로 시작하고, 배율을 조정하면 그 맵에 기억한다.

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
