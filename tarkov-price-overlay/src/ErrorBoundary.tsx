// 12-19 주말 점검 app-077(사용자 '판단 항목 추천대로'): 최상위 오류 경계 — 전엔 화면 그리기 중 예외 하나면 창 전체가 하얗게(투명 창이라
// 아무것도 안 보임) 멈췄고 이유도 알 길이 없었다. 여기서 잡아 짧은 안내와 '다시 불러오기'·'설정 초기화' 단추를 보인다.
// 이 파일은 i18n·App 이 깨졌어도 돌아야 하므로 다른 화면 모듈을 쓰지 않는다(문구도 자체 4개 언어).
import React from "react";
import { invoke } from "@tauri-apps/api/core";
import { stat } from "./statBus";
import { resetUiSettings } from "./uiReset";

type Lang = "ko" | "en" | "ru" | "zh";
const TEXT: Record<Lang, { title: string; body: string; reload: string; reset: string; confirm: string }> = {
  ko: { title: "화면 오류", body: "화면을 그리다 오류가 났습니다. 다시 불러와 보고, 계속되면 설정을 초기화해 주세요.", reload: "다시 불러오기", reset: "설정 초기화", confirm: "앱 화면 설정(단축키·창 위치·지도 표시 등)을 기본값으로 되돌릴까요? 퀘스트 진행·은신처는 그대로입니다." },
  en: { title: "Display error", body: "Something went wrong while drawing the screen. Try reloading; if it keeps happening, reset the settings.", reload: "Reload", reset: "Reset settings", confirm: "Reset app display settings (hotkeys, window positions, map options…) to defaults? Quest progress and hideout stay." },
  ru: { title: "Ошибка интерфейса", body: "При отрисовке экрана произошла ошибка. Попробуйте перезагрузить; если повторяется — сбросьте настройки.", reload: "Перезагрузить", reset: "Сбросить настройки", confirm: "Вернуть настройки приложения (клавиши, положение окон, карта…) к стандартным? Прогресс квестов и убежище сохранятся." },
  zh: { title: "界面错误", body: "绘制界面时出错。请重新加载；如果仍然出现，请重置设置。", reload: "重新加载", reset: "重置设置", confirm: "将应用设置（快捷键、窗口位置、地图选项等）恢复为默认值？任务进度和藏身处不受影响。" },
};
function lang(): Lang {
  try {
    const l = JSON.parse(localStorage.getItem("tarkov.captureRegion") || "{}").lang;
    return l === "en" || l === "ru" || l === "zh" ? l : "ko";
  } catch {
    return "ko";
  }
}

type State = { failed: boolean };

export class ErrorBoundary extends React.Component<{ children: React.ReactNode; where: string }, State> {
  state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  componentDidCatch(error: unknown): void {
    // 오류 이름만 로그(내용·경로는 남기지 않음) + 하루 요약 ueb(화면 오류 경계에 걸린 수)
    const name = error instanceof Error ? error.name : typeof error;
    invoke("log_msg", { msg: `React: ErrorBoundary(${this.props.where}) caught ${name}` }).catch(() => {});
    stat("ueb");
    // 클릭 투과는 App 안에서만 켜고 끈다 — App 이 떨어져 나가면 켜진 채 남아 아래 단추가 안 눌린다
    invoke("set_click_through", { ignore: false }).catch(() => {});
  }

  render() {
    if (!this.state.failed) return this.props.children;
    const t = TEXT[lang()];
    const btn: React.CSSProperties = { marginRight: 8, padding: "4px 10px", cursor: "pointer" };
    return (
      <div role="alert" style={{ position: "fixed", top: 8, left: 8, maxWidth: 360, padding: 12, background: "#1c1f24", color: "#e8e8e8", border: "1px solid #c0504d", borderRadius: 6, font: "13px/1.45 sans-serif", zIndex: 2147483647 }}>
        <div style={{ fontWeight: 700, marginBottom: 6 }}>⚠ {t.title}</div>
        <div style={{ marginBottom: 10 }}>{t.body}</div>
        <button type="button" style={btn} onClick={() => window.location.reload()}>{t.reload}</button>
        <button type="button" style={btn} onClick={() => {
          if (!window.confirm(t.confirm)) return;
          const n = resetUiSettings(localStorage);
          invoke("log_msg", { msg: `React: ErrorBoundary reset ${n} keys` }).catch(() => {});
          window.location.reload();
        }}>{t.reset}</button>
      </div>
    );
  }
}
