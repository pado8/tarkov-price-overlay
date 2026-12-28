// 화면 글자(CSS px)를 실제 픽셀로 바꾸는 배율 — 클릭을 받을 영역을 화면 좌표로 계산할 때 쓴다.
// 모니터 배율(창의 scaleFactor)만 쓰면 Windows 의 "텍스트 크기" 설정처럼 화면이 한 번 더 커진 PC 에서
// 영역이 실제보다 작게 계산돼 카드 오른쪽·아래쪽이 눌리지 않는다. 창의 실제 폭 ÷ 화면이 보는 폭이 참값이다.
export function cssPixelScale(innerPhysicalW: number, innerCssW: number, monitorScale: number): number {
  const fallback = monitorScale > 0 ? monitorScale : 1;
  if (!(innerPhysicalW > 0) || !(innerCssW > 0)) return fallback;
  const r = innerPhysicalW / innerCssW;
  // 말이 안 되는 값(창이 막 만들어지는 중 등)은 버린다
  if (!(r >= 0.5 && r <= 8)) return fallback;
  // 반올림 차이(1% 안)는 모니터 배율 그대로 — 125% 에서 1.249 같은 값으로 테두리가 흔들리지 않게
  return Math.abs(r - fallback) / fallback <= 0.01 ? fallback : r;
}
