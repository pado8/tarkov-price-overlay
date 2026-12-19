// 나란히 보기와 함께 띄우는 미니맵 창(index.html?window=minimap, 11-12 피드백 #61-5 '게임 위엔 작은 미니맵, 옆 모니터엔 큰 지도를 같이')
// 지도 데이터는 본 창(App.tsx)이 받아 이벤트로 넘겨 준다 — 이 창은 사이드카를 따로 부르지 않고 그리기·끌기·크기만 한다.
// 클릭 투과는 본 창과 같은 방식(set_click_through, 활성화 없이 스타일 비트만) — 커서가 올라와 있을 때만 마우스를 받는다(#55).
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { emitTo, listen } from "@tauri-apps/api/event";
import { availableMonitors, getCurrentWindow, LogicalSize, PhysicalPosition } from "@tauri-apps/api/window";
import { RadarPanel, type RadarState, RADAR_MAP_ALPHA_KEY, RADAR_MINI_SIZE_KEY, RADAR_PIP_POS_KEY, loadMapAlpha, loadMiniSize } from "./Radar";
import { T, type Lang } from "./i18n";
import { snapToWorkArea } from "./miniSnap";
import { useStorageSync } from "./storageSync";

export const MINI_LABEL = "minimap";

/** 본 창 → 미니맵 창 */
export type MiniPayload = {
  data: RadarState | null;
  lang: Lang;
  showScav: boolean;
  snap: boolean; // 자석(설정 '미니맵을 화면 모서리에 붙이기')
  fontSize: number;
  opacity: number; // %
  bgOpacity: number; // %
  peek?: boolean; // 12-04 잠깐 가리기 — 지금 가려진 상태
};

export function MiniWindow() {
  const [p, setP] = useState<MiniPayload | null>(null);
  const [miniSize, setMiniSize] = useState<number>(loadMiniSize);
  const [mapAlpha, setMapAlpha] = useState<number>(loadMapAlpha);
  // 12-05 본 창 설정에서 바꾼 지도 투명도를 바로 따른다 · 12-06 점검: 미니맵 크기도
  useStorageSync({ [RADAR_MAP_ALPHA_KEY]: () => setMapAlpha(loadMapAlpha()), [RADAR_MINI_SIZE_KEY]: () => setMiniSize(loadMiniSize()) });
  const [peek, setPeek] = useState(false);
  const peekRef = useRef(false);
  peekRef.current = peek;
  const snapRef = useRef(true);
  snapRef.current = p?.snap ?? true;

  useEffect(() => {
    const un = listen<MiniPayload>("mini-data", (e) => {
      setP(e.payload);
      setPeek(!!e.payload.peek);
    });
    const unPeek = listen<boolean>("mini-peek-state", (e) => setPeek(e.payload)); // 지도 자료 없이 가림 여부만(바로 반응하게)
    void emitTo("main", "mini-ready"); // 본 창이 지금 데이터를 다시 보낸다(창이 늦게 뜬 경우)
    return () => {
      un.then((f) => f());
      unPeek.then((f) => f());
    };
  }, []);

  // 창 크기 = 지도 크기(본 창 미니맵과 같은 정사각형)
  useEffect(() => {
    getCurrentWindow().setSize(new LogicalSize(miniSize, miniSize)).catch(() => {});
  }, [miniSize]);

  // 끌기가 멈추면(0.25초, 버튼을 놓은 뒤) 자리 저장 + 자석 — 본 창 미니맵과 같은 자리 키(RADAR_PIP_POS_KEY)
  useEffect(() => {
    const win = getCurrentWindow();
    let timer = 0;
    let armedAt = 0;
    const settle = async () => {
      try {
        const cur = await invoke<{ left?: boolean }>("get_cursor_position").catch(() => ({ left: false }));
        if (cur.left) {
          timer = window.setTimeout(() => void settle(), 250);
          return;
        }
        const [pos, size] = await Promise.all([win.outerPosition(), win.outerSize()]);
        const at = snapRef.current ? snapToWorkArea(pos, size, await availableMonitors()) : { x: pos.x, y: pos.y };
        if (at.x !== pos.x || at.y !== pos.y) {
          armedAt = Date.now() + 400;
          await win.setPosition(new PhysicalPosition(at.x, at.y));
          void emitTo("main", "mini-snapped"); // 계측(하루 요약 msn)은 본 창이 센다
        }
        localStorage.setItem(RADAR_PIP_POS_KEY, JSON.stringify(at));
      } catch {}
    };
    const un = win.onMoved(() => {
      if (Date.now() < armedAt) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => void settle(), 250);
    });
    return () => {
      window.clearTimeout(timer);
      un.then((f) => f());
    };
  }, []);

  // 클릭 투과 — 커서가 이 창 위일 때만 마우스를 받는다(0.1초마다 커서·창 자리 비교, 값이 바뀔 때 + 0.5초마다 다시 맞춤)
  // 12-19 미니맵 창은 미리 만들어 숨겨 두므로 미니맵을 안 켜도 초당 약 32번 invoke 했다(쉴 때 웹뷰+앱 CPU 약 1.9%p, 다른 세션 실측).
  // → 1초마다 보이는지만 보고, 보일 때만 0.1초 감시. 숨을 때 클릭 투과를 켜 두어 다시 보일 때 첫 확인(최대 1초) 전에도 게임 클릭을 막지 않는다.
  useEffect(() => {
    const win = getCurrentWindow();
    let last: boolean | null = null;
    let since = 0;
    let shown = false;
    let tick = 0;
    const iv = window.setInterval(async () => {
      try {
        if (tick++ % 10 === 0) {
          const v = await win.isVisible();
          if (!v && shown) {
            last = true;
            since = 0;
            await invoke("set_click_through", { ignore: true, label: MINI_LABEL });
          }
          shown = v;
        }
        if (!shown) return;
        const [c, pos, size] = await Promise.all([invoke<{ x: number; y: number }>("get_cursor_position"), win.outerPosition(), win.outerSize()]);
        const ignore = peekRef.current || !(c.x >= pos.x && c.x < pos.x + size.width && c.y >= pos.y && c.y < pos.y + size.height);
        since++;
        if (ignore !== last || since >= 5) {
          last = ignore;
          since = 0;
          await invoke("set_click_through", { ignore, label: MINI_LABEL });
        }
      } catch {}
    }, 100);
    return () => window.clearInterval(iv);
  }, []);

  if (!p) return null;
  const t = T[p.lang];
  return (
    <div className={`overlay pip${peek ? " peeked" : ""}`}>
      <div
        className="card card-mini"
        style={
          {
            "--card-fs": `${p.fontSize}px`,
            width: `${miniSize}px`,
            ["--card-op" as string]: String(p.opacity / 100),
            ["--card-bg-alpha" as string]: String(p.bgOpacity / 100),
          } as React.CSSProperties
        }
      >
        <RadarPanel
          data={p.data}
          loading={false}
          t={t}
          lang={p.lang}
          showScav={p.showScav}
          onToggleScav={() => {}}
          onPickMap={(id) => void emitTo("main", "mini-pick-map", id)} // 12-14 미니맵에서 맵 바꾸기 — 본 창이 다시 읽어 보낸다
          onClose={() => {}}
          story=""
          onPickStory={() => {}}
          size={miniSize}
          onSize={() => {}}
          mini
          miniSize={miniSize}
          onMiniSize={(px) => {
            setMiniSize(px);
            try {
              localStorage.setItem(RADAR_MINI_SIZE_KEY, String(px));
            } catch {}
          }}
          mapAlpha={mapAlpha}
          onMapAlpha={(v) => {
            setMapAlpha(v);
            try {
              localStorage.setItem(RADAR_MAP_ALPHA_KEY, String(v));
            } catch {}
          }}
          dragRegion
          onMiniClose={() => void emitTo("main", "mini-close")}
        />
      </div>
    </div>
  );
}
