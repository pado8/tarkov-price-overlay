// 자동 조회: 같은 물건 위에서 마우스를 조금 움직였을 때 또 조회할지. 툴팁 글자 모양이 직전에 읽은 것과 같으면 건너뛴다.
export type AutoRead = {
  sig: string; // 읽은 툴팁의 글자 모양(엔진 /autoscan/peek 의 sig)
  item: string; // 카드에 뜬 아이템
  lang: string;
  mode: string;
  at: number; // 읽은 시각(Date.now)
  left: boolean; // 그 뒤 툴팁이 없는 자리에 머문 적이 있음 = 물건에서 떠났다
};

export const AUTO_REPEAT_MAX_MS = 5 * 60_000; // 이만큼 지났으면 같은 물건이어도 시세를 새로 본다

export function skipRepeat(
  prev: AutoRead | null,
  now: { same: boolean; lang: string; mode: string; at: number; cardUp: boolean; cardItem: string | null }
): boolean {
  if (!prev || !now.same) return false;
  if (prev.lang !== now.lang || prev.mode !== now.mode) return false;
  if (now.at - prev.at > AUTO_REPEAT_MAX_MS) return false;
  if (now.cardUp) return now.cardItem === prev.item; // 다른 물건을 골라 봤으면 다시 조회
  return !prev.left; // 카드가 숨겨졌으면 물건에서 떠났다 돌아왔을 때만 다시 띄운다
}
