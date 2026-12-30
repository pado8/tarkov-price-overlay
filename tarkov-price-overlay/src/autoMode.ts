// 시세 모드를 지금 하는 게임 모드(게임 로그)에 맞추기 — 설정값과 판정만(화면·통신 없음)
export const AUTO_MODE_KEY = "tarkov.autoGameMode";

// 기본은 켬. 사용자가 끈 것("false")만 끔으로 읽는다
export const loadAutoMode = (): boolean => {
  try {
    return localStorage.getItem(AUTO_MODE_KEY) !== "false";
  } catch {
    return true;
  }
};

type Followed = { mode_followed_from?: string | null; live_game_mode?: string | null };

// 조회 응답이 '게임 모드에 맞춰 조회했다'고 하면 설정을 바꿀 모드, 아니면 null.
// 그 사이 설정이 바뀌었으면(원래 설정 ≠ 지금 설정) 건드리지 않는다
export const followTarget = (res: Followed | null | undefined, setting: string): string | null =>
  res?.mode_followed_from && res.live_game_mode && res.mode_followed_from === setting && res.live_game_mode !== setting
    ? res.live_game_mode
    : null;

// 사용자가 직접 고른 모드가 지금 게임 모드와 다르면 맞추기를 끈다 — 안 끄면 다음 조회에 도로 바뀐다.
// 게임 모드를 모를 때는 그대로 둔다
export const manualPickTurnsOff = (auto: boolean, picked: string, live: string | null | undefined): boolean =>
  auto && !!live && picked !== live;
