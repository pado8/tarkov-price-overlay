import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { MiniWindow } from "./MiniWindow";
import { initEnginePort } from "./engine";
import { ErrorBoundary } from "./ErrorBoundary";

// 앱 창은 브라우저가 아니다 — F5·Ctrl+R·Ctrl+F5 로 화면이 새로고침되면 상태가 날아가고(조회 번호 초기화 → 조회가
// '밀린 조회'로 버려짐) 진행 중인 일이 끊긴다. 조회 키가 F5 이고 키를 가로채지 않는 방식이면 창에 포커스가 있을 때 새로고침이
// 된다. 기본 동작만 막고 전파는 그대로 둔다(단축키 녹화·다른 키 처리는 그대로).
window.addEventListener(
  "keydown",
  (e) => {
    if (e.key === "F5" || ((e.ctrlKey || e.metaKey) && (e.key === "r" || e.key === "R"))) e.preventDefault();
  },
  true
);

if (new URLSearchParams(window.location.search).get("window") === "minimap") {
  // 나란히 보기와 함께 띄우는 미니맵 창 — 투명 창에 지도만
  document.documentElement.style.background = "transparent";
  document.body.style.background = "transparent";
  document.body.style.margin = "0";
  // 엔진 포트를 먼저 받는다(src/engine.ts — 8765 를 다른 프로그램이 쓰면 18765·28765)
  void initEnginePort().finally(() => ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(<ErrorBoundary where="minimap"><MiniWindow /></ErrorBoundary>));
} else {
  void initEnginePort().finally(() =>
    ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
      <React.StrictMode>
        <ErrorBoundary where="main">
          <App />
        </ErrorBoundary>
      </React.StrictMode>,
    ),
  );
}
