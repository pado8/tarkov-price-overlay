// 12-04 미니맵 잠깐 가리기 — 키 신호(Rust mini-peek) → 지금 가려야 하는가. 창은 그대로 두고 그림만 감춘다(포커스·자동 숨김과 안 얽히게).
export type PeekMode = "hold" | "toggle"; // 누르고 있는 동안 · 누를 때마다
export type PeekState = { hidden: boolean; at: number }; // at = 키가 아직 눌려 있다고 마지막으로 들은 시각(ms)
export type PeekEvent = "press" | "held" | "release" | "reset" | "tick";

export const PEEK_OFF: PeekState = { hidden: false, at: 0 };

/** 12-06 가리기 키 칸에서 Ctrl·Alt 하나만 넣기 — 누르자마자 정하면 Ctrl+M 같은 조합을 못 넣으니, 수식 키만 눌렀다 **뗄 때** 정한다.
 *  pending = 지금 눌려 있는 단독 후보. 키를 누를 때(down)·뗄 때(up) 부르면 [새 pending, 정할 키 또는 null]. */
export function peekBareMod(code: string): "Ctrl" | "Alt" | null {
  if (code === "ControlLeft" || code === "ControlRight") return "Ctrl";
  if (code === "AltLeft" || code === "AltRight") return "Alt";
  return null;
}
export function peekModRecord(pending: string | null, kind: "down" | "up", code: string): [string | null, string | null] {
  const m = peekBareMod(code);
  if (kind === "down") return [m && (pending === null || pending === m) ? m : null, null]; // 다른 키·둘째 수식 키가 오면 단독 아님
  return m && m === pending ? [null, m] : [pending === m ? null : pending, null];
}
/** 누르고 있기: Rust 가 0.5초마다 '아직 눌림'을 보낸다 — 이 시간 동안 끊기면 뗌을 놓친 것으로 보고 다시 보인다. */
export const PEEK_LOST_MS = 2000;

/** visible = 지금 미니맵이 떠 있는가(없을 때 누른 것은 세지 않는다 — 나중에 뜬 미니맵이 처음부터 가려져 있지 않게). */
export function peekStep(s: PeekState, ev: PeekEvent, mode: PeekMode, visible: boolean, now: number): PeekState {
  if (ev === "reset") return s.hidden ? PEEK_OFF : s;
  if (mode === "toggle") return ev === "press" ? { hidden: !s.hidden && visible, at: now } : s;
  switch (ev) {
    case "press":
      return { hidden: visible, at: now };
    case "held":
      return s.hidden ? { hidden: true, at: now } : s;
    case "release":
      return s.hidden ? PEEK_OFF : s;
    case "tick":
      return s.hidden && now - s.at > PEEK_LOST_MS ? PEEK_OFF : s;
  }
}
