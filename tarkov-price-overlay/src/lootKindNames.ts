// 12-02 루팅 상자 종류별 필터 — 게임 한국어 자료에 이름이 없어 영어로 오는 종류(tarkov.dev loot_names)의 보조 이름.
// 다른 언어는 받은 이름 그대로. 키 = 상자 종류 normalizedName(LootRow[4]).
const KO: Record<string, string> = {
  "bank-safe": "은행 금고",
  "bank-cash-register": "은행 금전등록기",
  "civilian-body": "민간인 시체",
  "scav-body": "스캐브 시체",
  "lab-technician-body": "연구원 시체",
  "shturmans-stash": "슈투르만 은닉처",
};
const HANGUL = /[가-힣]/;

/** 상자 종류 이름 — 받은 이름(지금 언어)을 쓰고, 한국어 화면에서 한글이 없으면 보조 이름. 둘 다 없으면 fallback(묶음 이름). */
export function lootKindName(kind: string | undefined, received: string | undefined, lang: string, fallback: string): string {
  if (!kind) return received || fallback;
  if (lang === "ko" && (!received || !HANGUL.test(received)) && KO[kind]) return KO[kind];
  return received || fallback;
}
