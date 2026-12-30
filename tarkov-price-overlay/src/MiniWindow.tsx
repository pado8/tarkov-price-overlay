// 나란히 보기와 함께 띄우는 미니맵 창(index.html?window=minimap) — 게임 위엔 작은 미니맵, 옆 모니터엔 큰 지도를 같이 본다
// 지도 데이터는 본 창(App.tsx)이 받아 이벤트로 넘겨 준다 — 이 창은 사이드카를 따로 부르지 않고 그리기·끌기·크기만 한다.
// 클릭 투과는 본 창과 같은 방식(set_click_through, 활성화 없이 스타일 비트만) — 커서가 올라와 있을 때만 마우스를 받는다.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { emitTo, listen } from "@tauri-apps/api/event";
import { availableMonitors, getCurrentWindow, LogicalSize, PhysicalPosition, PhysicalSize } from "@tauri-apps/api/window";
import type React from "react";
import { RadarPanel, type RadarState, RADAR_MAP_ALPHA_KEY, RADAR_MINI_SIZE_KEY, RADAR_PIP_POS_KEY, loadMapAlpha, loadMiniSize } from "./Radar";
import { T, type Lang } from "./i18n";
import { snapToWorkArea } from "./miniSnap";
import { Icon } from "./Icon";
import { portraitSideH, rectFillsMonitor } from "./wideLayout";
import { useStorageSync } from "./storageSync";

export const MINI_LABEL = "minimap";
// 이 창은 두 모양으로 쓴다: 작은 미니맵(나란히 보기와 함께) · 따로 뜬 큰 지도(시세 카드와 다른 모니터에 두는 전체 지도).
// 지금 어느 모양인지는 본 창이 적어 둔다 — 자료가 오기 전에도 크기·자리 저장을 맞는 쪽으로 하려고
export const MAPWIN_ON_KEY = "tarkov.radar.mapWindow.on"; // "1" = 따로 뜬 큰 지도
export const MAPWIN_RECT_KEY = "tarkov.radar.mapWindow.rect"; // 따로 뜬 큰 지도의 자리·크기(물리 px)
const MAPWIN_PREV_KEY = "tarkov.radar.mapWindow.prevRect"; // '화면 채우기' 전의 자리·크기 — 다시 누르면 여기로
const MAPWIN_CAP_KEYS: [string, string] = ["tarkov.radar.mapWindow.mapCap", "tarkov.radar.mapWindow.mapCapW"]; // 이 창에서 줄인 지도 높이·가로(나란히 보기 것과 따로)
const MAPWIN_MIN_OPACITY = 90; // 본 창의 지도 칸과 같은 하한(%)

type PanelProps = Parameters<typeof RadarPanel>[0];
/** 따로 뜬 큰 지도 창 → 본 창: 그 창에서 누른 것(상태는 본 창이 가진다) */
export type MapWinAct =
  | { k: "scav"; v: boolean }
  | { k: "story"; v: string }
  | { k: "unpin"; id: string }
  | { k: "pickkey"; id: string; name: string }
  | { k: "alpha"; v: number }
  | { k: "text"; v: number }
  | { k: "fill" };

/** 본 창 → 미니맵 창 */
export type MiniPayload = {
  data: RadarState | null;
  lang: Lang;
  showScav: boolean;
  snap: boolean; // 자석(설정 '미니맵을 화면 모서리에 붙이기')
  fontSize: number;
  opacity: number; // %
  bgOpacity: number; // %
  peek?: boolean; // 잠깐 가리기 — 지금 가려진 상태
  // 있으면 따로 뜬 큰 지도 모양 — 전체 지도 칸이 쓰는 값
  big?: { loading: boolean; story: string; mapAlpha: number; textScale: number } & Pick<PanelProps, "highlightKey" | "keySpawns" | "pinnedSpawns" | "keyPins" | "focusPin" | "friends">;
};
const mapWinOn = () => {
  try {
    return localStorage.getItem(MAPWIN_ON_KEY) === "1";
  } catch {
    return false;
  }
};

export function MiniWindow() {
  const [p, setP] = useState<MiniPayload | null>(null);
  const [miniSize, setMiniSize] = useState<number>(loadMiniSize);
  const [mapAlpha, setMapAlpha] = useState<number>(loadMapAlpha);
  // 본 창 설정에서 바꾼 지도 투명도·미니맵 크기를 바로 따른다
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

  const big = !!p?.big;
  // 창 크기 = 지도 크기(본 창 미니맵과 같은 정사각형). 따로 뜬 큰 지도일 땐 본 창이 저장한 크기로 맞춘다
  useEffect(() => {
    if (mapWinOn()) return;
    getCurrentWindow().setSize(new LogicalSize(miniSize, miniSize)).catch(() => {});
  }, [miniSize, big]);
  // 따로 뜬 큰 지도: 창이 세로로 길면 목록을 지도 밑으로(나란히 보기와 같은 기준)
  const [portrait, setPortrait] = useState(false);
  const [paneSize, setPaneSize] = useState(400);
  const [sideWant, setSideWant] = useState<number | null>(null);
  const paneRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = paneRef.current;
    if (!big || !el) return;
    const read = () => {
      const v = window.innerHeight > window.innerWidth * 1.05;
      const side = v ? portraitSideH(window.innerHeight, sideWant) : 0;
      setPortrait(v);
      el.style.setProperty("--side-h", side ? `${side}px` : "");
      setPaneSize(Math.max(200, el.clientHeight - 150 - (v ? side + 12 : 0)));
    };
    const ro = new ResizeObserver(read);
    ro.observe(el);
    read();
    return () => ro.disconnect();
  }, [big, sideWant]);

  // 끌기가 멈추면(0.25초, 버튼을 놓은 뒤) 자리 저장 + 자석 — 본 창 미니맵과 같은 자리 키(RADAR_PIP_POS_KEY)
  useEffect(() => {
    const win = getCurrentWindow();
    let timer = 0;
    let armedAt = 0;
    let armedBig = false; // 끌기 시작할 때의 모양 — 멈추기 전에 모양이 바뀌면(나란히 보기 전환) 그 자리는 저장하지 않는다
    const settle = async () => {
      try {
        if (mapWinOn() !== armedBig) return;
        const cur = await invoke<{ left?: boolean }>("get_cursor_position").catch(() => ({ left: false }));
        if (cur.left) {
          timer = window.setTimeout(() => void settle(), 250);
          return;
        }
        const [pos, size] = await Promise.all([win.outerPosition(), win.outerSize()]);
        if (mapWinOn()) {
          // 따로 뜬 큰 지도: 자석 없이 자리·크기만 기억(미니맵 자리와 따로)
          if (pos.x > -30000 && pos.y > -30000 && (await win.isVisible())) localStorage.setItem(MAPWIN_RECT_KEY, JSON.stringify({ x: pos.x, y: pos.y, w: size.width, h: size.height }));
          return;
        }
        const at = snapRef.current ? snapToWorkArea(pos, size, await availableMonitors()) : { x: pos.x, y: pos.y };
        if (at.x !== pos.x || at.y !== pos.y) {
          armedAt = Date.now() + 400;
          await win.setPosition(new PhysicalPosition(at.x, at.y));
          void emitTo("main", "mini-snapped"); // 계측(하루 요약 msn)은 본 창이 센다
        }
        localStorage.setItem(RADAR_PIP_POS_KEY, JSON.stringify(at));
      } catch {}
    };
    const arm = () => {
      if (Date.now() < armedAt) return;
      window.clearTimeout(timer);
      armedBig = mapWinOn();
      timer = window.setTimeout(() => void settle(), 250);
    };
    const un = win.onMoved(arm);
    const unSize = win.onResized(() => {
      if (mapWinOn()) arm(); // 크기는 따로 뜬 큰 지도만 기억한다(미니맵 크기는 − ＋ 단추가 저장)
    });
    return () => {
      window.clearTimeout(timer);
      un.then((f) => f());
      unSize.then((f) => f());
    };
  }, []);

  // 클릭 투과 — 커서가 이 창 위일 때만 마우스를 받는다(0.1초마다 커서·창 자리 비교, 값이 바뀔 때 + 0.5초마다 다시 맞춤)
  // 미니맵 창은 미리 만들어 숨겨 두므로, 숨어 있는 동안에도 0.1초 감시를 돌리면 쉴 때 CPU 를 쓴다.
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
        const [c, pos, size] = await Promise.all([invoke<{ x: number; y: number; left?: boolean }>("get_cursor_position"), win.outerPosition(), win.outerSize()]);
        let ignore = peekRef.current || !(c.x >= pos.x && c.x < pos.x + size.width && c.y >= pos.y && c.y < pos.y + size.height);
        // 따로 뜬 큰 지도를 끌어 옮기거나 크기를 바꾸는 중(누른 채 커서가 잠깐 창 밖으로 나감)에는 그대로 둔다
        if (ignore && last === false && c.left && !peekRef.current && mapWinOn()) ignore = false;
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
  if (p.big) {
    const b = p.big;
    const act = (a: MapWinAct) => void emitTo("main", "mapwin-act", a);
    // 화면 채우기: 창이 놓인 모니터의 작업 영역(작업 표시줄 제외)에 꽉 맞춘다. 이미 꽉 차 있으면 누르기 전 자리·크기로.
    // 테두리 없는 창이라 모서리 손잡이를 못 찾으면 크기를 못 바꾸는 것처럼 보인다
    const toggleFill = async () => {
      try {
        const win = getCurrentWindow();
        const [pos, size, mons] = await Promise.all([win.outerPosition(), win.outerSize(), availableMonitors()]);
        const cx = pos.x + size.width / 2, cy = pos.y + size.height / 2;
        const m = mons.find((a) => cx >= a.position.x && cx < a.position.x + a.size.width && cy >= a.position.y && cy < a.position.y + a.size.height) ?? mons[0];
        if (!m) return;
        const wa = m.workArea ?? { position: m.position, size: m.size };
        const area = { x: wa.position.x, y: wa.position.y, w: wa.size.width, h: wa.size.height };
        const cur = { x: pos.x, y: pos.y, w: size.width, h: size.height };
        if (rectFillsMonitor(cur, [area], 8)) {
          let prev: typeof cur | null = null;
          try {
            prev = JSON.parse(localStorage.getItem(MAPWIN_PREV_KEY) || "null");
          } catch {}
          const ok = !!prev && [prev.x, prev.y, prev.w, prev.h].every((n) => Number.isFinite(n)) && prev.w >= 200 && prev.h >= 200 && prev.x + prev.w > area.x && prev.x < area.x + area.w && prev.y + prev.h > area.y && prev.y < area.y + area.h;
          const to = ok ? prev! : { w: Math.round(area.w * 0.8), h: Math.round(area.h * 0.8), x: area.x + Math.round(area.w * 0.1), y: area.y + Math.round(area.h * 0.1) };
          await win.setPosition(new PhysicalPosition(to.x, to.y));
          await win.setSize(new PhysicalSize(to.w, to.h));
          return;
        }
        localStorage.setItem(MAPWIN_PREV_KEY, JSON.stringify(cur));
        await win.setPosition(new PhysicalPosition(area.x, area.y));
        await win.setSize(new PhysicalSize(area.w, area.h));
        act({ k: "fill" });
      } catch {}
    };
    return (
      <div
        className={`overlay wide mapwin${portrait ? " portrait" : ""}${peek ? " peeked" : ""}`}
        // 지도 이름 줄을 끌어 창을 옮긴다(단추는 그대로 눌린다) — data-tauri-drag-region 은 두 번 누르면 창을 최대화해서 안 쓴다
        onMouseDown={(e) => {
          const el = e.target as HTMLElement;
          if (e.button !== 0 || e.detail !== 1 || !el.closest(".radar-head") || el.closest("button, select, input, a")) return;
          getCurrentWindow().startDragging().catch(() => {});
        }}
      >
        <div
          ref={paneRef}
          className="card wide-pane"
          style={
            {
              "--card-fs": `${p.fontSize}px`,
              opacity: Math.max(p.opacity, MAPWIN_MIN_OPACITY) / 100,
              ["--card-bg-alpha" as string]: String(p.bgOpacity / 100),
            } as React.CSSProperties
          }
        >
          <RadarPanel
            data={p.data}
            loading={b.loading}
            t={{ ...t, radarClose: t.mapWindowClose }}
            lang={p.lang}
            showScav={p.showScav}
            onToggleScav={(v) => act({ k: "scav", v })}
            onPickMap={(id) => void emitTo("main", "mini-pick-map", id)}
            onClose={() => void emitTo("main", "mini-close")}
            story={b.story}
            onPickStory={(id) => act({ k: "story", v: id })}
            size={paneSize}
            onSize={() => {}}
            mapAlpha={b.mapAlpha}
            onMapAlpha={(v) => act({ k: "alpha", v })}
            textScale={b.textScale}
            onTextScale={(v) => act({ k: "text", v })}
            highlightKey={b.highlightKey}
            keySpawns={b.keySpawns}
            pinnedSpawns={b.pinnedSpawns}
            keyPins={b.keyPins}
            onUnpinKey={(id) => act({ k: "unpin", id })}
            onPickKey={(id, name) => act({ k: "pickkey", id, name })}
            focusPin={b.focusPin}
            friends={b.friends}
            capKeys={MAPWIN_CAP_KEYS}
            fill
            onSideWant={setSideWant}
            headExtra={<button type="button" className="settings-btn" onClick={() => void toggleFill()} title={t.mapWindowFill} aria-label={t.mapWindowFill} data-tool="mapwin-fill"><Icon name="expand" /></button>}
          />
        </div>
        <div
          className="card-resize-handle wide-resize-handle"
          title={t.mapWindowResize}
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            e.preventDefault();
            getCurrentWindow().startResizeDragging("SouthEast").catch(() => {});
          }}
        />
      </div>
    );
  }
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
          onPickMap={(id) => void emitTo("main", "mini-pick-map", id)} // 미니맵에서 맵 바꾸기 — 본 창이 다시 읽어 보낸다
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
