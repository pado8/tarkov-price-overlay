// 12-21 처음 켤 때 화면 언어 — 사용 통계 첫날 이탈 분석(사용자 '추천대로 진행해 1.4.1 로'): 지금까지는 누구나 처음엔 한국어 화면이었다.
// 12-01~13 새 설치 중 한국 밖에서 첫날 한국어 화면을 그대로 둔 설치는 29% 만 다시 왔다(다른 말로 바꾼 설치 67%).
// 저장된 설정이 없는(= 처음 켠) PC 에서만 윈도우 언어로 고른다 — App 이 켤 때 설정을 저장하므로 기존 사용자는 그대로.
// 값은 WebView2 의 navigator.languages(웹뷰 언어 = 윈도우 표시 언어) 첫 항목. 게임 언어(gameLang)는 건드리지 않는다.

export type UiLang = "ko" | "en" | "ru" | "zh";

// 러시아어를 흔히 함께 쓰는 나라의 윈도우 언어 → 러시아어 화면. 우크라이나어(uk)는 영어로 둔다(판단: 러시아어를 강요하지 않음).
const RU_FAMILY = new Set(["ru", "be", "kk", "ky", "uz", "tg"]);

/** 윈도우(웹뷰) 언어 목록 → 처음 화면 언어와 지표용 OS 언어 앞 2글자. 목록이 비면 예전 기본값(한국어). */
export function pickUiLang(langs: readonly string[] | null | undefined): { lang: UiLang; os: string } {
  const first = (langs ?? []).find((l) => typeof l === "string" && l.trim()) ?? "";
  const os = first.trim().toLowerCase().split(/[-_]/)[0].replace(/[^a-z]/g, "").slice(0, 3);
  if (!os) return { lang: "ko", os: "" };
  if (os === "ko") return { lang: "ko", os };
  if (os === "zh") return { lang: "zh", os };
  if (RU_FAMILY.has(os)) return { lang: "ru", os };
  return { lang: "en", os };
}
