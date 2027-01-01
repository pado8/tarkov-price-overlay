import { createPortal } from "react-dom";
// 지도 패널(RadarMap + 대상 목록). 데이터는 사이드카 /radar(radar.py)가 계산한다 —
// 게임 스크린샷 파일명의 좌표·방향 + 게임 로그로 판정한 맵 + tarkov.dev 좌표.
import { getCurrentWindow } from "@tauri-apps/api/window";
import { PYTHON_API } from "./engine";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { openUrl } from "@tauri-apps/plugin-opener";
import type { Strings as LiteralStrings } from "./i18n";
import { RadarMap, loadJson, LAYER_KEY, DEFAULT_LAYERS } from "./RadarMap";
import { useStorageSync } from "./storageSync";
import { QUEST_IDS_RENAMED_EVT } from "./questIdRename";
import { SetupCheck, SafetyNote } from "./SetupCheck";
import type { Layers } from "./RadarMap";
import { Icon } from "./Icon";
import { type useParty, type Friend, normCode, validCode, defaultPartyName } from "./party";
import { friendAgo } from "./RadarMap";
import { stat } from "./statBus";

type PartyApi = ReturnType<typeof useParty>;

const GUIDE_URL = "https://tarkov.aquapado.com/guide/";
// 지도 아래 '설치 점검'·'이 앱이 읽는 것'은 설정 맨 위와 같은 화면이라 숨긴다(지도 사용법·출처는 그대로)
const MAP_SETUP_HELP_ON = false;
// 카드(App.tsx guideUrl)와 같은 규칙: UI 언어별 가이드 + src=app(GA4 앱발 방문 표식)
const QUEST_PINS_KEY = "tarkov.radar.questPins";
const OBJECTIVE_SORT_KEY = "tarkov.radar.objectiveSort";
type ObjectiveSort = "distance" | "name" | "trader";
const loadQuestPins = () => new Set(loadJson<string[]>(QUEST_PINS_KEY, []));
function loadObjectiveSort(): ObjectiveSort {
  const { value } = loadJson(OBJECTIVE_SORT_KEY, { value: "distance" });
  return value === "name" || value === "trader" ? value : "distance";
}

const guideQuestUrl = (lang: string, slug: string) =>
  `${GUIDE_URL}${lang === "ko" ? "" : `${lang}/`}quest/${slug}/?src=app&utm_source=overlay&utm_medium=app&utm_content=map_quest`;
// 하루 요약: 지도를 열었는데 빈 상태(세션당 1번) — rnf 스크린샷 폴더 없음 · rns 스크린샷 없음 · rnm 맵 모름 · rde 지도 자료 오류
const emptySeen = new Set<string>();
function statEmpty(k: string): void {
  if (emptySeen.has(k)) return;
  emptySeen.add(k);
  stat(k);
}
const emptyKey = (d: RadarState) => (!d.folder ? "rnf" : !d.shot && !d.pre_raid ? "rns" : "rnm");
// 지도를 그릴 수 있나 — 직접 고른 맵(browse)은 스크린샷 폴더가 없어도 된다
const mapReady = (d: RadarState) => !!d.map && (!!d.browse || (!!d.folder && (!!d.shot || !!d.pre_raid)));
const HIDDEN_Q_KEY = "tarkov.radar.hiddenQuests"; // 사용자가 목록에서 ✕ 로 숨긴 퀘스트 [{id, name}] — 맵과 무관하게 유지, 복원 전까지
const DONE_OBJ_KEY = "tarkov.radar.doneObjectives"; // '모드:목표id' → 표시 이름
function loadDoneObjs(): Record<string, string> {
  try {
    const v = JSON.parse(localStorage.getItem(DONE_OBJ_KEY) ?? "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}
type HiddenQuest = { id: string; name: string };
function loadHidden(): HiddenQuest[] {
  try {
    const v = JSON.parse(localStorage.getItem(HIDDEN_Q_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => x && typeof x.id === "string") : [];
  } catch {
    return [];
  }
}

// i18n은 글자 값까지 고정된 타입이라 언어별 객체가 서로 대입되지 않는다 — 키만 맞으면 되게 넓힌다
type Strings = { [K in keyof LiteralStrings]: string };

export type RadarTarget = {
  kind: "extract" | "transit" | "quest";
  name: string;
  en?: string; // 탈출구의 게임 표기(영어 원문) — 한국어 화면에선 name 이 우리 한국어 이름
  dist: number | null; // 레이드 시작 전(pre_raid, 내 위치 모름)엔 null
  rel: number | null; // 0 = 정면, +90 = 오른쪽, -90 = 왼쪽
  dy: number | null; // 대상 높이 - 내 높이 (m) — 레이드 시작 전엔 null
  faction?: string; // 탈출구: pmc | scav | shared
  switch?: boolean;
  paid?: boolean;
  cond?: string[]; // 탈출구 조건 태그(python-core/extract_conditions.py, 위키 기준)
  dest?: string | null; // 트랜짓 목적지
  objective?: string;
  obj?: string; // 목표 id — 목표별 '했음' 표시용
  objs?: string[]; // 같은 자리로 합쳐진 점의 목표 id 전부
  optional?: boolean;
  task?: string;
  trader_name?: string;
  slug?: string; // 가이드 퀘스트 페이지 slug(tarkov.dev normalizedName)
  keys?: string[]; // 목표에 필요한 열쇠(대체 열쇠는 ' / ')
  key_alts?: { id: string; name: string }[]; // 같은 열쇠들의 id — 목록에서 누르면 나오는 곳을 지도에 고정
  story?: string; // 스토리(메인 퀘스트) 목표면 챕터 id — 사용자가 고른 챕터만 온다
  cand?: number; // 퀘스트 아이템이 n곳 중 하나에 있다(후보 자리를 모두 찍는다)
  alt?: boolean; // 그 후보 중 가장 가까운 곳이 아님 — 목록에는 안 넣고 지도에 작게
  party?: number; // 나는 진행 중이 아니고 파티원이 하는 퀘스트 — 그 파티원 수
  stale?: boolean; // 스토리 자동: 지금 단계의 목표 자료가 없어 앞 단계 목표를 낸 것(흐리게·'이전 단계일 수 있음')
  // 전체 지도용 게임 좌표(2단계)
  x?: number;
  y?: number;
  z?: number;
};

export type RadarState = {
  site?: Record<string, number> | null; // 사이트 연동 횟수(App takeSiteCounts)
  folder: string | null;
  shot: { id: string; ts: number; age: number; x: number; y: number; z: number; heading: number | null } | null;
  map: { id: string; name: string; rot?: number } | null; // rot = tarkov.dev 지도 기준 기본 회전
  map_source: "log" | "manual" | null;
  unknown_preset?: string | null; // 로그에 찍힌 맵 이름을 앱이 모름(새 맵일 수 있음)
  targets: RadarTarget[];
  maps: { id: string; name: string }[];
  light?: boolean;
  error?: string;
  active_quests?: number;
  active_quests_other?: Record<string, number>;
  party_quests?: number; // 이 맵에 얹힌 파티원 퀘스트 수
  party_sig?: string; // 사이드카가 기억 중인 파티원 퀘스트 목록의 표식(없으면 안 옴)
  quest_mode?: string; // 지도 퀘스트를 센 모드(regular·pve·pvp-season) — 지금 하는 게임 모드(로그)를 따른다
  quest_mode_source?: "log" | "setting";
  setting_mode?: string;
  manual_started?: string[]; // 손으로 '진행 중' 표시해 지도에 더한 퀘스트
  quest_keys?: string[]; // 진행 중 퀘스트에 필요한 열쇠 id — '내 열쇠'에 자동(퀘스트가 끝나면 빠짐)
  quest_keys_optional?: { key: string; task: string; why: string }[]; // 자동에서 뺀 '필수 아님' 열쇠(optional_keys.json)와 이유
  manual_resolved?: Record<string, string[]>; // 로그에 완료·실패가 와 손 표시를 지울 퀘스트(모드별) // 진행 중 퀘스트가 0개일 때 다른 모드(pvp·pve·season)의 진행 중 수
  pmc_scav_exits?: string[]; // 이번 판에 PMC 도 쓸 수 있는 스캐브 탈출구(시즌 특성, 영어 원문)
  my_exits?: string[]; // 이번 레이드 내 탈출구(탈출구 목록 사진 OCR, 영어 원문)
  raid_side?: "pmc" | "scav"; // 이번 레이드 진영(로그의 레이드 프로필 = 본 프로필이면 PMC)
  raid_ts?: number; // 이번 레이드 맵 로딩 시각 — 레이드가 바뀌었는지 알 때
  pre_raid?: boolean; // 새 레이드 로딩 중·첫 스크린샷 전 — 맵은 로그로 알지만 내 위치(shot)는 없다
  browse?: boolean; // 맵을 직접 골라 내 위치 없이 보는 중(pre_raid 와 같이 온다) — 스크린샷·폴더가 없어도 지도는 보인다
  loading?: { map: string; ts: number }; // 마지막 스크린샷 뒤에 시작한 맵 로딩 — 가벼운 응답에도 실려 앱이 지도를 미리 받는다
  raid?: { state: "raid" | "out" | "menu"; ts: number | null }; // 지금 게임 세션의 레이드 상태(out = 레이드가 끝나 은신처·메뉴)
  raid_clock?: { end: number; total?: number; btr_dep?: number[] }; // 레이드 시계(btr_dep = BTR 출발 신호 epoch 초) — 게임 output 로그 GameTimer 의 끝 시각(epoch 초). 늦게 들어간 스캐브 판도 맞다
  story_chapters?: { id: string; name: string }[]; // 스토리 챕터 선택 목록(스토리 순)
  story_auto?: string[]; // '자동' 일 때 로그로 추정한 진행 중 챕터 id 들(없으면 빈 배열)
  story_site_hidden?: number; // 가이드 사이트에서 체크해 지도에서 뺀 스토리 목표 수(POST /progress/story)
};

// 지도 높이(px). 사용자가 슬라이더로 바꾸고 App 이 카드 폭을 여기에 맞춘다(창 폭 800 안에서 카드 최대 760).
export const RADAR_SIZE_KEY = "tarkov.radar.size";
export const RADAR_SIZE_MIN = 160;
export const RADAR_SIZE_MAX = 600;
export const RADAR_SIZE_DEFAULT = 240;
const WIDE_MAP_CAP_KEY = "tarkov.wideMode.mapCap"; // 나란히 보기에서 − 로 줄인 지도 높이(0·없음 = 패널에 맞춰 최대)
const WIDE_MAP_CAP_MIN = 200;
// 미니맵 모드 — 게임 위에 띄우는 정사각형 지도만. 크기·켜짐·지도 불투명도는 따로 저장
export const RADAR_MINI_KEY = "tarkov.radar.mini";
export const RADAR_MINI_SIZE_KEY = "tarkov.radar.miniSize";
export const RADAR_MAP_ALPHA_KEY = "tarkov.radar.mapAlpha"; // 0~100, 지도 그림·바탕만(표식은 그대로)
export const RADAR_PIP_POS_KEY = "tarkov.radar.pipPos"; // 미니맵(작은 지도 창)을 끌어 옮긴 위치(물리 px) — 키 이름은 옛 PiP 때 그대로
export const RADAR_MINI_MIN = 100;
export const RADAR_MINI_MAX = 600;
export const RADAR_MINI_DEFAULT = 220;
function loadNum(key: string, lo: number, hi: number, dflt: number): number {
  try {
    const n = parseInt(localStorage.getItem(key) ?? "", 10);
    if (Number.isFinite(n)) return Math.max(lo, Math.min(hi, n));
  } catch {}
  return dflt;
}
export const loadMiniSize = () => loadNum(RADAR_MINI_SIZE_KEY, RADAR_MINI_MIN, RADAR_MINI_MAX, RADAR_MINI_DEFAULT);
export const loadMapAlpha = () => loadNum(RADAR_MAP_ALPHA_KEY, 0, 100, 100);
export function loadRadarSize(): number {
  try {
    const n = parseInt(localStorage.getItem(RADAR_SIZE_KEY) ?? "", 10);
    if (Number.isFinite(n)) return Math.max(RADAR_SIZE_MIN, Math.min(RADAR_SIZE_MAX, n));
  } catch {}
  return RADAR_SIZE_DEFAULT;
}

// 카드 지도 가로(px). 0·없음 = 카드 폭을 꽉 채움(예전 그대로). 카드는 지도 가로 + 30 까지 넓어진다
export const RADAR_WIDTH_KEY = "tarkov.radar.width";
export const RADAR_WIDTH_MIN = 200;
export const RADAR_WIDTH_MAX = 730; // 카드 최대 폭(760) − 여백
export function loadRadarWidth(): number {
  try {
    const n = parseInt(localStorage.getItem(RADAR_WIDTH_KEY) ?? "", 10);
    if (Number.isFinite(n) && n > 0) return Math.max(RADAR_WIDTH_MIN, Math.min(RADAR_WIDTH_MAX, n));
  } catch {}
  return 0;
}
const WIDE_MAP_CAPW_KEY = "tarkov.wideMode.mapCapW"; // 나란히 보기에서 줄인 지도 가로(0·없음 = 목록 열을 뺀 나머지 전부)
const WIDE_MAP_CAPW_MIN = 240;
// 넓은 화면에서 오른쪽 목록·지도 아래 줄 접기(지도를 넓게).
const HIDE_SIDE_KEY = "tarkov.radar.hideSide";
const HIDE_UNDER_KEY = "tarkov.radar.hideBottom";
const WIDE_SIDE_W = 300 + 12; // 오른쪽 목록 열 기본 폭 + 간격(App.css .radar-side·.radar-maprow)

const STALE_SEC = 15 * 60;
const COLORS: Record<string, string> = {
  extract: "var(--success)",
  scav: "#f0f0f0", // RadarMap.SCAV_COLOR 와 같게 — 회색은 묻힌다
  transit: "#6fa8dc",
  quest: "var(--gold-bright)",
  story: "#d6a6ff", // RadarMap 의 스토리 점과 같은 보라
  party: "#58d8e0", // RadarMap.PARTY_Q_COLOR 와 같게 — 파티원만 하는 퀘스트
};

const colorOf = (t: RadarTarget) =>
  t.kind === "extract" ? (t.faction === "scav" ? COLORS.scav : COLORS.extract)
    : t.kind === "quest" && t.story ? COLORS.story : t.kind === "quest" && t.party ? COLORS.party : COLORS[t.kind];

function ago(sec: number, t: Strings): string {
  if (sec < 60) return t.radarAgoNow;
  if (sec < 3600) return t.radarAgoMin.replace("{n}", String(Math.floor(sec / 60)));
  return t.radarAgoHour.replace("{n}", String(Math.floor(sec / 3600)));
}

// 탈출구 조건 태그 → 짧은 표시. vex(차량)는 유료와 겹쳐 따로 안 쓴다. 옛 사이드카(cond 없음)는 switch/paid로
const COND_KEYS: [string, keyof Strings][] = [
  ["lever", "radarSwitch"], ["key", "radarKey"], ["flare", "radarFlare"], ["item", "radarItem"], ["paid", "radarPaid"],
  ["coop", "radarCoop"], ["nobag", "radarNoBag"], ["climb", "radarClimb"], ["time", "radarTime"], ["sometimes", "radarSometimes"],
];
function condLabels(x: RadarTarget, t: Strings): string[] {
  const tags = x.cond ?? [...(x.switch ? ["lever"] : []), ...(x.paid ? ["paid"] : [])];
  return COND_KEYS.filter(([k]) => tags.includes(k)).map(([, s]) => t[s]);
}

type Props = {
  data: RadarState | null;
  loading: boolean;
  t: Strings;
  lang: string;
  showScav: boolean;
  onToggleScav: (v: boolean) => void;
  onPickMap: (id: string | null) => void;
  onClose: () => void;
  size: number; // 지도 높이(px)
  onSize: (px: number) => void;
  width?: number; // 카드 지도 가로(px, 0 = 카드 폭)
  onWidth?: (px: number) => void;
  fill?: boolean; // 패널이 크기를 정한다 — 크기 슬라이더 숨김
  highlightKey?: string | null; // 시세로 조회한 열쇠 — 지도에서 여는 문 강조
  keySpawns?: { map: string; pts: [number, number, number][]; floors?: (string | null)[]; fit?: boolean } | null; // 시세로 조회한 열쇠가 나올 수 있는 자리
  pinnedSpawns?: { map: string; ids?: string[]; away?: Record<string, { others: { name: string; n: number }[]; pile: boolean }>; groups: { id: string; name: string; short: string; color: string; pts: [number, number, number][]; floors?: (string | null)[] }[] } | null; // 지도에 고정한 열쇠들의 자리(지금 맵)
  keyPins?: { id: string; name: string; short?: string | null }[];
  onUnpinKey?: (id: string) => void;
  onPickKey?: (id: string, name: string) => void; // 목록의 열쇠를 누름 → 나오는 곳을 지도에 고정/풀기
  focusPin?: { id: string; n: number } | null;
  story: string; // 지도에 띄울 스토리 챕터 id("" = 안 띄움)
  onPickStory: (id: string) => void;
  mini?: boolean; // 미니맵 모드(카드 안에서만 — 나란히 패널은 안 씀)
  onMini?: (v: boolean) => void;
  miniSize?: number;
  onMiniSize?: (px: number) => void;
  mapAlpha?: number; // 0~100
  onMapAlpha?: (v: number) => void;
  textScale?: number; // 지도 글자 크기 80~200(%)
  onTextScale?: (v: number) => void;
  dragRegion?: boolean; // 미니맵 옮기기 손잡이를 창 끌기 영역으로(고정 모드면 false)
  onMiniClose?: () => void; // 나란히 보기와 함께 띄운 미니맵 창(MiniWindow.tsx) — '펼치기' 대신 ✕(큰 지도는 이미 옆에 있다)
  party?: PartyApi; // 파티 방(친구 위치 공유) — 없으면 버튼도 없음
  friends?: Friend[]; // 파티 방 없이 친구 위치만 그릴 때(따로 뜬 지도 창 — 파티 방 조작은 본 창에서)
  onSideWant?: (px: number | null) => void; // fill: 대상 목록 열의 내용 높이(열이 없으면 null) — 세로 배치에서 목록 띠 높이를 여기에 맞춘다
  mapOnly?: boolean;
  objectiveHost?: HTMLDivElement | null;
  headExtra?: ReactNode; // 머리줄 닫기 단추 앞에 놓을 단추(따로 뜬 지도 창의 '화면 채우기')
  capKeys?: [string, string]; // fill 일 때 줄인 지도 높이·가로를 기억하는 키(기본 = 나란히 보기 것). 따로 뜬 지도 창은 제 키를 쓴다
};

const BIGME_KEY = "tarkov.radar.bigMe"; // "1" = 내 위치 크게
const FIXED_KEY = "tarkov.radar.fixed"; // "1" = 지도 고정(내 화살표가 돈다) · "0" = 바라보는 쪽이 위. 기본 고정

// 레이드 진영 자동: 이 레이드(raid_ts)에 칩을 이미 맞췄는가 — 지도를 다시 열면 패널이 새로 만들어지므로 모듈에 둔다
let sideAppliedFor: string | null = null;

export const KEY_PINS_MAX = 8; // 지도에 고정하는 열쇠 수(색 8가지) — 넘기면 가장 먼저 고정한 것이 풀린다
export function RadarPanel({ data, loading, t, lang, showScav, onToggleScav, onPickMap, onClose, size, onSize, width = 0, onWidth, fill, highlightKey, keySpawns, pinnedSpawns, keyPins, onUnpinKey, onPickKey, focusPin, story, onPickStory, mini, onMini, miniSize = RADAR_MINI_DEFAULT, onMiniSize, mapAlpha = 100, onMapAlpha, textScale = 100, onTextScale, dragRegion, party, friends, capKeys, onMiniClose, onSideWant, headExtra, objectiveHost, mapOnly }: Props) {
  const [capKey, capWKey] = capKeys ?? [WIDE_MAP_CAP_KEY, objectiveHost !== undefined ? "tarkov.wideMode.combinedCapW" : WIDE_MAP_CAPW_KEY];
  const openedAt = useRef(Date.now()); // 지도를 연 시각(10초 안에 닫으면 mcq)
  const [showParty, setShowParty] = useState(false);
  const partyButtonRef = useRef<HTMLButtonElement>(null);
  const [showHelp, setShowHelp] = useState(false); // 지도 사용법 — 나란히에선 파티 창과 같은 자리에 떠서 하나를 열면 다른 하나를 닫는다
  const closeParty = useCallback(() => {
    setShowParty(false);
    requestAnimationFrame(() => partyButtonRef.current?.focus());
  }, []);
  useEffect(() => {
    if (!showParty) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      event.preventDefault();
      closeParty();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [showParty, closeParty]);
  // 파티 창을 열면 그 창이 다 보이게 카드를 필요한 만큼만 스크롤(작은 창·안내 상자가 있으면 아래가 걸친다).
  // 나란히 모드에선 이미 보이는 자리라 그대로
  useEffect(() => {
    if (!showParty) return;
    const id = requestAnimationFrame(() => (radarRef.current?.querySelector(".party") as HTMLElement | null)?.scrollIntoView({ block: "nearest" }));
    return () => cancelAnimationFrame(id);
  }, [showParty]);
  // 나란히(fill): 지도 높이를 '패널 − 고정값'이 아니라 실제로 그려진 나머지(머리글·경고·칩·아래 조작부·세로면 목록 열) 높이를
  // 재서 정한다 — 파티 패널을 열거나 경고 줄이 생겨도 패널 밖으로 넘치지 않게(고정값이라 아래가 잘렸다)
  const radarRef = useRef<HTMLDivElement>(null);
  const siteSeen = useRef(false); // 사이트 스토리 체크 줄 노출 지표(ssh)는 패널을 연 동안 한 번만
  const [fitSize, setFitSize] = useState<number | null>(null);
  // 나란히 보기 지도 크기 −/＋: 패널에 맞는 크기(fitSize)가 최대, 사용자가 줄인 높이(px)를 따로 기억한다(0 = 최대)
  const [wideCap, setWideCap] = useState<number>(() => {
    try {
      const n = parseInt(localStorage.getItem(capKey) ?? "", 10);
      return Number.isFinite(n) && n > 0 ? n : 0;
    } catch {
      return 0;
    }
  });
  const pickWideCap = (px: number) => {
    const max = fitSize ?? px;
    const v = px >= max - 9 ? 0 : Math.max(WIDE_MAP_CAP_MIN, px); // 막대는 10px 단위라 최대값에 딱 닿지 않는다 — 한 칸 안이면 최대(0)
    setWideCap(v);
    try {
      localStorage.setItem(capKey, String(v));
    } catch {}
  };
  const wideSize = Math.min(fitSize ?? size, wideCap > 0 ? wideCap : Infinity);
  // 나란히 보기 지도 가로: 최대 = 목록 열(300)을 뺀 나머지(fitW), 줄이면 그만큼 목록 열이 넓어진다
  const [fitW, setFitW] = useState<number | null>(null);
  const [wideCapW, setWideCapW] = useState<number>(() => {
    try {
      const n = parseInt(localStorage.getItem(capWKey) ?? "", 10);
      return Number.isFinite(n) && n > 0 ? n : 0;
    } catch {
      return 0;
    }
  });
  const pickWideCapW = (px: number) => {
    const max = fitW ?? px;
    const v = px >= max - 4 ? 0 : Math.max(WIDE_MAP_CAPW_MIN, px);
    setWideCapW(v);
    try {
      localStorage.setItem(capWKey, String(v));
    } catch {}
  };
  const resetWideMap = () => {
    setWideCap(0);
    setWideCapW(0);
    try {
      localStorage.setItem(capKey, "0");
      localStorage.setItem(capWKey, "0");
    } catch {}
  };
  const leftW = wideCapW > 0 ? Math.min(wideCapW, fitW ?? wideCapW) : null;
  // 통계: 지도를 열 때 파티 버튼이 창 안에 보였나(pbv) / 화면 밖이었나(pbo), 누름(pbc)
  useEffect(() => {
    const id = window.setTimeout(() => {
      const btn = radarRef.current?.querySelector(".radar-party-btn") as HTMLElement | null;
      if (!btn) return;
      const r = btn.getBoundingClientRect();
      const inView = r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth;
      stat(inView ? "pbv" : "pbo");
    }, 400); // 첫 그리기·높이 맞춤이 끝난 뒤
    return () => window.clearTimeout(id);
  }, []);
  const sideKey = mapOnly ? "tarkov.mapOnly.hideSide" : HIDE_SIDE_KEY;
  const [hideSide, setHideSide] = useState(() => (localStorage.getItem(sideKey) ?? (mapOnly ? "1" : "0")) === "1");
  const [hideUnder, setHideUnder] = useState<boolean>(() => localStorage.getItem(HIDE_UNDER_KEY) === "1");
  const togglePanel = (key: string, set: (f: (o: boolean) => boolean) => void, statKey: string) =>
    set((o) => {
      if (!o) stat(statKey); // 하루 요약 mfs(오른쪽 목록 접음) · mhu(지도 아래 줄 접음)
      try {
        localStorage.setItem(key, o ? "0" : "1");
      } catch {}
      return !o;
    });
  const sideWantRef = useRef<number | null | undefined>(undefined);
  const measureFit = () => {
    const el = radarRef.current;
    if (!fill || !el) return;
    const wrap = el.querySelector(".radar-mapwrap") as HTMLElement | null;
    if (!wrap) return;
    const top = el.getBoundingClientRect().top;
    // 지도 아래 줄(도구·칩·상자 묶음·층)·계획/준비 패널·아래 버튼 줄은 왼쪽 열 안에 있다 — el 의 바로 아래 자식만 재면
    // 열이 넘쳐도(높이가 정해진 줄 상자 밖으로) 모르고, 지도 아래 버튼 줄이 패널 밖으로 잘린다.
    let bottom = top;
    const parts = [...Array.from(el.children), ...Array.from(el.querySelectorAll(".radar-leftcol > *, .radar-mapblock > *, .radar-side"))];
    for (const c of parts) bottom = Math.max(bottom, (c as HTMLElement).getBoundingClientRect().bottom);
    const extra = bottom - top - wrap.offsetHeight; // 지도 칸을 뺀 나머지 내용 높이
    // 쓸 수 있는 높이 = 패널 안쪽 아래 끝까지(el 이 패널보다 길게 잡혀도 패널 밖은 안 보인다)
    let avail = el.clientHeight;
    const pane = el.closest(".wide-pane") as HTMLElement | null;
    if (pane) {
      const cs = getComputedStyle(pane);
      const inner = pane.getBoundingClientRect().bottom - parseFloat(cs.paddingBottom || "0") - parseFloat(cs.borderBottomWidth || "0");
      avail = Math.min(avail, inner - top);
    }
    const want = Math.max(160, Math.floor(avail - extra - 2));
    setFitSize((cur) => (cur != null && Math.abs(cur - want) <= 1 ? cur : want));
    // 지도 가로 최대: 가로 배치면 줄 폭 − 목록 열, 세로 배치(목록이 지도 밑)면 줄 폭 전부
    const row = el.querySelector(".radar-maprow") as HTMLElement | null;
    if (row) {
      const vertical = getComputedStyle(row).flexDirection === "column";
      const wMax = Math.max(WIDE_MAP_CAPW_MIN, Math.floor(row.clientWidth - (vertical || hideSide || objectiveHost ? 0 : WIDE_SIDE_W))); // 목록을 접으면 그 폭까지 지도
      setFitW((cur) => (cur != null && Math.abs(cur - wMax) <= 1 ? cur : wMax));
    }
    if (onSideWant) {
      const sin = el.querySelector(".radar-side-in") as HTMLElement | null;
      let wantH: number | null = null;
      if (sin) {
        let h = 0;
        const kids = Array.from(sin.children) as HTMLElement[];
        for (const c of kids) h += c.classList.contains("radar-list")
          ? Array.from(c.children).reduce((sum, row) => sum + (row as HTMLElement).offsetHeight, 0)
          : c.offsetHeight;
        wantH = Math.ceil(h + Math.max(0, kids.length - 1) * 6 + 4); // 6 = 열 안 간격(.radar-side-in gap)
      }
      if (sideWantRef.current !== wantH) {
        sideWantRef.current = wantH;
        onSideWant(wantH);
      }
    }
  };
  useLayoutEffect(measureFit);
  useEffect(() => {
    const el = radarRef.current;
    if (!fill || !el) return;
    const ro = new ResizeObserver(() => measureFit());
    ro.observe(el);
    const under = el.querySelector(".radar-under");
    if (under) ro.observe(under);
    // 계획·준비 패널·상자 묶음 줄을 열고 닫으면 지도 블록 높이가 바뀐다 — 그때도 다시 잰다
    const block = el.querySelector(".radar-mapblock");
    if (block) ro.observe(block);
    return () => ro.disconnect();
  });
  // 이 맵에 있는 친구(위치가 있는 사람만) — 지도에 그린다. 다른 맵 친구는 파티 패널 목록에만
  const mapId = data?.map?.id ?? null;
  const friendsHere: Friend[] = mapId ? (party ? party.friends : friends ?? []).filter((f) => f.map === mapId && f.x != null) : [];
  const [fixed, setFixed] = useState<boolean>(() => localStorage.getItem(FIXED_KEY) !== "0");
  const [bigMe, setBigMe] = useState<boolean>(() => localStorage.getItem(BIGME_KEY) === "1");
  // 표시 필터(PMC 탈출구·트랜짓·퀘스트 + 스캐브는 showScav) — 지도 칩과 목록이 한 상태를 쓴다
  const [layers, setLayers] = useState<Layers>(() => {
    const L = loadJson(LAYER_KEY, DEFAULT_LAYERS);
    // 지뢰·저격 구역은 지도 그림의 표시를 숨기고 우리 위험 구역 표시 하나로만 그린다 → 예전에 이 칩이 꺼진 채
    // 저장된 사람은 위험 구역이 아예 안 보이게 되므로 한 번만 켜 준다(그 뒤 직접 끈 것은 그대로).
    try {
      if (localStorage.getItem("tarkov.radar.hz138") !== "1") {
        localStorage.setItem("tarkov.radar.hz138", "1");
        if (!L.hazards) {
          const n = { ...L, hazards: true };
          localStorage.setItem(LAYER_KEY, JSON.stringify(n));
          return n;
        }
      }
    } catch {}
    return L;
  });
  const toggleLayer = (k: keyof Layers) =>
    setLayers((L) => {
      const n = { ...L, [k]: !L[k] };
      try {
        localStorage.setItem(LAYER_KEY, JSON.stringify(n));
      } catch {}
      return n;
    });
  // 레이드 진영 자동(PMC/스캐브): 레이드가 바뀌거나 같은 레이드에서 진영 판정이 바뀔 때(로그엔 없다가 내 탈출구로
  // 정해짐 등) PMC 탈출구·스캐브 탈출구 칩을 그 진영에 맞춘다. 판정이 안 바뀌는 동안 직접 바꾼 칩은 그대로(지도를 다시 열어도).
  useEffect(() => {
    const side = data?.raid_side;
    // 열쇠에 진영도 — 같은 레이드에서 진영 판정이 나중에 바뀌면(로그엔 없다가 내 탈출구로 정해짐 등) 다시 맞춘다
    const key = data?.raid_ts != null && side ? `${data.raid_ts}|${side}` : null;
    if (!side || !key || sideAppliedFor === key) return;
    sideAppliedFor = key;
    const scav = side === "scav";
    setLayers((L) => {
      if (L.pmc === !scav) return L;
      const n = { ...L, pmc: !scav };
      try {
        localStorage.setItem(LAYER_KEY, JSON.stringify(n));
      } catch {}
      return n;
    });
    if (showScav !== scav) onToggleScav(scav);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.raid_side, data?.raid_ts]);
  // 퀘스트 개별 숨김: 목록의 ✕ 로 숨기고, '숨긴 퀘스트 n개' 줄에서 하나씩·전부 복원
  const [hiddenQ, setHiddenQ] = useState<HiddenQuest[]>(loadHidden);
  const [showHidden, setShowHidden] = useState(false);
  const saveHidden = (list: HiddenQuest[]) => {
    setHiddenQ(list);
    try {
      localStorage.setItem(HIDDEN_Q_KEY, JSON.stringify(list));
    } catch {}
  };
  const questKey = (x: RadarTarget) => x.task ?? x.name;
  const hiddenSet = new Set(hiddenQ.map((h) => h.id));
  // 목표별 '했음' — 게임 로그엔 퀘스트 시작·완료·실패만 있고 목표 진행은 없다. 목록의 '했음'으로 찍은 목표 점을 지도·목록에서 뺀다
  // (게임 모드별, 퀘스트를 끝내면 어차피 사라짐). 같은 자리로 합쳐진 점(objs 2개 이상)은 목표 id 전부를 한꺼번에.
  const doneScope = data?.quest_mode ?? data?.setting_mode ?? "";
  const [objectiveSort, setObjectiveSort] = useState(loadObjectiveSort);
  const listRef = useRef<HTMLDivElement>(null);
  const [questPins, setQuestPins] = useState(loadQuestPins);
  const pinKey = (x: RadarTarget) => `${doneScope}:${questKey(x)}`;
  const isPinned = (x: RadarTarget) => questPins.has(pinKey(x));
  const toggleQuestPin = (x: RadarTarget) => {
    const next = new Set(questPins);
    if (!next.delete(pinKey(x))) {
      next.add(pinKey(x));
      listRef.current?.scrollTo(0, 0);
    }
    setPreview(null);
    setQuestPins(next);
    try { localStorage.setItem(QUEST_PINS_KEY, JSON.stringify([...next])); } catch {}
  };
  const [doneObjs, setDoneObjs] = useState<Record<string, string>>(loadDoneObjs);
  const objKeys = (x: RadarTarget): string[] =>
    x.kind !== "quest" ? [] : (x.objs?.length ? x.objs : x.obj ? [x.obj] : []).map((o) => `${doneScope}:${o}`);
  const saveDoneObjs = (n: Record<string, string>) => {
    setDoneObjs(n);
    try {
      localStorage.setItem(DONE_OBJ_KEY, JSON.stringify(n));
    } catch {}
  };
  const markObjDone = (x: RadarTarget) => {
    const ks = objKeys(x);
    if (!ks.length) return;
    stat("qdn");
    const label = x.objective ? `${x.name} · ${x.objective}` : x.name;
    saveDoneObjs({ ...doneObjs, ...Object.fromEntries(ks.map((k) => [k, label])) });
  };
  const undoObj = (ks: string[]) => {
    const n = { ...doneObjs };
    for (const k of ks) delete n[k];
    saveDoneObjs(n);
  };
  // 같은 이름(합쳐진 점 하나를 기록한 것)은 한 줄로 — 되돌리기는 묶인 기록 전부
  const doneHere = Array.from(
    Object.entries(doneObjs)
      .filter(([k]) => k.startsWith(`${doneScope}:`))
      .reduce((m, [k, name]) => m.set(name, [...(m.get(name) ?? []), k]), new Map<string, string[]>()),
  );
  const [showDone, setShowDone] = useState(false);
  const dataView: RadarState | null = data
    ? { ...data, targets: (data.targets ?? []).filter((x) => { const ks = objKeys(x); return !ks.length || !ks.every((k) => doneObjs[k]); }) }
    : data;
  const hideQuest = (x: RadarTarget) => {
    const id = questKey(x);
    if (!hiddenSet.has(id)) saveHidden([...hiddenQ, { id, name: x.story && x.objective ? `${x.name} · ${x.objective}` : x.name }]);
  };
  const restoreQuest = (id: string) => saveHidden(hiddenQ.filter((h) => h.id !== id));
  const pickBigMe = (v: boolean) => {
    setBigMe(v);
    try {
      localStorage.setItem(BIGME_KEY, v ? "1" : "0");
    } catch {}
  };
  const pickFixed = (v: boolean) => {
    setFixed(v);
    try {
      localStorage.setItem(FIXED_KEY, v ? "1" : "0");
    } catch {}
  };
  // 숨긴 퀘스트의 번호가 새 번호로 옮겨지면 저장값을 다시 읽는다(옛 번호로 다시 저장하지 않게)
  useEffect(() => {
    const h = () => setHiddenQ(loadHidden());
    window.addEventListener(QUEST_IDS_RENAMED_EVT, h);
    return () => window.removeEventListener(QUEST_IDS_RENAMED_EVT, h);
  }, []);
  // 다른 창(미니맵 창 ↔ 본 창)이 바꾼 칩·숨긴 퀘스트·표시 방식을 바로 따른다
  useStorageSync({
    [QUEST_PINS_KEY]: () => setQuestPins(loadQuestPins()),
    [OBJECTIVE_SORT_KEY]: () => setObjectiveSort(loadObjectiveSort()),
    [LAYER_KEY]: () => setLayers(loadJson(LAYER_KEY, DEFAULT_LAYERS)),
    [HIDDEN_Q_KEY]: () => setHiddenQ(loadHidden()),
    [BIGME_KEY]: () => setBigMe(localStorage.getItem(BIGME_KEY) === "1"),
    [FIXED_KEY]: () => setFixed(localStorage.getItem(FIXED_KEY) !== "0"),
    [DONE_OBJ_KEY]: () => setDoneObjs(loadDoneObjs()),
  });
  const partyPanel = data && party && showParty && <PartyPanel party={party} t={t} maps={data.maps} mapId={mapId} onPickMap={onPickMap} onFold={() => { stat("pfd"); closeParty(); }} />;
  const partyBtn = party && (
    <button ref={partyButtonRef} type="button" className={`radar-mini-btn radar-party-btn${showParty || party.code ? " on" : ""}`} onClick={() => {
      if (showParty) {
        closeParty();
        return;
      }
      stat("pbc");
      if (fill) setShowHelp(false);
      setShowParty(true);
    }} aria-expanded={showParty} data-tool="party">
      <Icon name="users" /> {t.partyBtn}
      {party.code ? ` · ${party.friends.filter((f) => f.online).length + 1}` : ""}
    </button>
  );
  const stale = (data?.shot?.age ?? 0) > STALE_SEC;
  const [preview, setPreview] = useState<RadarTarget | null>(null);
  const header = (
    <div className="radar-head">
      <span className="radar-title">
        <Icon name="map" />{" "}
        {/* 맵 이름이 곧 맵 고르는 칸 — 지도 아래 칸은 조작부를 접으면 같이 사라져 못 찾는다는 건의. 맨 위 항목 = 로그로 감지로 되돌리기 */}
        {data && data.maps.length > 0 ? (
          <select
            className="radar-head-pick"
            value={data.map ? data.map.id : ""}
            onChange={(e) => {
              if (e.target.value) stat("mpk");
              onPickMap(e.target.value || null);
            }}
            title={t.radarPickMap}
            aria-label={t.radarPickMap}
          >
            <option value="">{data.map ? `↺ ${t.radarFromLog}` : t.radarPickMap}</option>
            {data.maps.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
            {/* 목록에 없는 맵(자료가 아직 없는 새 맵)도 이름은 보이게 */}
            {data.map && !data.maps.some((m) => m.id === data.map!.id) && <option value={data.map.id}>{data.map.name}</option>}
          </select>
        ) : (
          data?.map ? data.map.name : t.radarTitle
        )}
        {fill && data?.map_source === "log" && <span className="radar-src" title={t.radarFromLog}>{t.radarFromLog}</span>}
        {data?.map_source === "manual" && <span className="radar-src"> · {t.radarManual}</span>}
      </span>
      {data?.shot && (
        <span className={`radar-age${stale ? " stale" : ""}`} title={stale ? t.radarStale : undefined}>
          {fill && stale && <span className="radar-position-note">{t.radarStale}</span>}
          {ago(data.shot.age, t)}
        </span>
      )}
      {fill && data?.raid_side && <span className="radar-raid-side" title={t.radarSideHint}>{data.raid_side === "scav" ? t.radarSideScav : t.radarSidePmc}</span>}
      {fill && data && partyBtn}
      {fill && partyPanel}
      {headExtra}
      <button className="settings-btn" onClick={() => { if (Date.now() - openedAt.current < 10_000) stat("mcq"); onClose(); }} title={t.radarClose}>{/* mcq = 연 뒤 10초 안에 닫음(불편 신호) */}
        <Icon name="back" />
      </button>
    </div>
  );

  if (mini) {
    // 지도만 남긴 미니맵 — 상태 안내도 지도 자리 안에서 한 줄로. 도구(옮기기·작게·크게·펼치기)는 마우스를 올렸을 때만(CSS)
    const ready = !!(data && mapReady(data));
    const msg = !data ? (loading ? t.hintLoading : t.radarNoShot) : !data.folder ? t.radarNoFolder : !data.shot && !data.pre_raid ? t.radarNoShot : data.unknown_preset ? t.radarNewMap : t.radarNoMap;
    if (data && !ready) statEmpty(emptyKey(data));
    const step = (d: number) => onMiniSize?.(Math.max(RADAR_MINI_MIN, Math.min(RADAR_MINI_MAX, miniSize + d)));
    return (
      <div className="radar radar-mini" style={{ width: miniSize }}>
        {ready ? (
          <RadarMap focusPin={focusPin} data={dataView!} lang={lang} t={t} showScav={showScav} onToggleScav={onToggleScav} layers={layers} onToggleLayer={toggleLayer} hiddenQuests={hiddenSet} size={miniSize} fixed={fixed} highlightKey={highlightKey} keySpawns={keySpawns} pinnedSpawns={pinnedSpawns} bigMe={bigMe} mini mapAlpha={mapAlpha / 100} friends={friendsHere} />
        ) : (
          <div className="radar-mini-msg" style={{ width: miniSize, height: Math.round(miniSize * 0.5) }}>{msg}</div>
        )}
        {ready && data!.shot && data!.shot.age > STALE_SEC && <div className="radar-mini-stale" title={t.radarStale}>{ago(data!.shot.age, t)}</div>}
        {ready && !data!.shot && <div className="radar-mini-stale" title={data!.browse ? t.radarBrowse : t.radarPreRaid}>{t.radarPreRaidShort}</div>}
        <div className="radar-mini-tools">
          {/* data-tauri-drag-region 대신 직접 끌기 — 그 속성은 더블클릭에 창 최대화를 건다(App.tsx onHeaderDown 과 같은 이유) */}
          <span
            className="radar-mini-grip"
            title={t.radarMiniDrag}
            onMouseDown={(e) => {
              if (!dragRegion || e.button !== 0 || e.detail !== 1) return;
              getCurrentWindow().startDragging().catch(() => {});
            }}
          >
            ⠿
          </span>
          {/* 미니맵에서 맵 바꾸기 — 큰 지도 아래 칸과 같은 선택(빈 값 = 로그로 감지). 맵을 아직 모를 때도 고를 수 있게 ready 와 상관없이 */}
          {data && data.maps.length > 0 && (
            <select
              className="radar-mini-map"
              value={data.map_source === "manual" && data.map ? data.map.id : ""}
              onChange={(e) => {
                if (e.target.value) stat("mmk"); // 미니맵에서 맵을 직접 고른 횟수
                onPickMap(e.target.value || null);
              }}
              title={t.radarPickMap}
              aria-label={t.radarPickMap}
            >
              <option value="">{/* 미니맵은 작아서 '로그로 감지:' 없이 지금 보이는 맵 이름만(큰 지도 아래 칸은 그대로) */}{data.map_source === "log" && data.map ? data.map.name : t.radarPickMap}</option>
              {data.maps.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          )}
          <button type="button" onClick={() => step(-20)} disabled={miniSize <= RADAR_MINI_MIN} title={t.radarMiniSmaller} aria-label={t.radarMiniSmaller}>−</button>
          <button type="button" onClick={() => step(20)} disabled={miniSize >= RADAR_MINI_MAX} title={t.radarMiniBigger} aria-label={t.radarMiniBigger}>+</button>
          {onMiniClose ? (
            <button type="button" onClick={onMiniClose} title={t.radarMiniWithWideOff} aria-label={t.radarMiniWithWideOff}>✕</button>
          ) : (
            <button type="button" onClick={() => onMini?.(false)} title={t.radarMiniExpand}>{t.radarMiniExpand}</button>
          )}
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="radar">
        {header}
        <div className="hint">{loading ? t.hintLoading : t.radarNoShot}</div>
      </div>
    );
  }

  const fixedCtl = (
    <label className="radar-chk" title={t.radarFixedHint}>
      <input type="checkbox" checked={fixed} onChange={(e) => pickFixed(e.target.checked)} /> {t.radarFixed}
    </label>
  );
  const bigMeCtl = (
    <label className="radar-chk" title={t.radarBigMeHint}>
      <input type="checkbox" checked={bigMe} onChange={(e) => pickBigMe(e.target.checked)} /> {t.radarBigMe}
    </label>
  );

  // 목록은 퀘스트 목표만(퀘스트 칩·개별 숨김을 따른다). 탈출구까지 넣으면 목록이 너무 길어 가려지는 게 많다
  // → 탈출구·트랜짓은 지도 위 표시로만. 퀘스트가 없을 때 이유는 지도 칩 아래 안내 줄(RadarMap questNote)이 알려 준다.
  const visible = (dataView!.targets ?? []).filter((x) => x.kind === "quest" && !x.alt && layers.quests && !hiddenSet.has(questKey(x)));
  const hasTraders = visible.some((x) => x.trader_name);
  const sortBy = objectiveSort === "trader" && !hasTraders ? "distance" : objectiveSort;
  const collator = new Intl.Collator(lang, { numeric: true, sensitivity: "base" });
  // Stable ties retain the radar's nearest-first order. Only sort the filtered list.
  visible.sort((a, b) => {
    const pinned = Number(isPinned(b)) - Number(isPinned(a));
    if (pinned || sortBy === "distance") return pinned;
    if (sortBy === "trader") {
      const byTrader = Number(!!b.trader_name) - Number(!!a.trader_name)
        || collator.compare(a.trader_name || "", b.trader_name || "");
      if (byTrader) return byTrader;
    }
    return collator.compare(a.name, b.name);
  });
  // 대상 목록(진행 중 퀘스트 목표 요약 — 탈출구·트랜짓은 지도에만) — 카드는 지도 아래, 나란히 패널은 지도 오른쪽 열
  const heading = data.shot?.heading ?? null;
  // 목표에 필요한 열쇠 — id 를 알면 누를 수 있게(📌 = 지금 지도에 고정됨), 모르면 글자만
  const pinnedIds = new Set((keyPins ?? []).map((p) => p.id));
  // 고정한 열쇠가 이 맵에 몇 곳 나오는지, 없으면 어디에 나오는지 — 아래 줄을 접어 두어도 누른 칩에서 바로 보이게
  const pinWhere = (id: string) => {
    const n = pinnedSpawns?.groups.find((x) => x.id === id)?.pts.length ?? 0;
    if (n) return ` ${n}`;
    const aw = pinnedSpawns?.away?.[id];
    if (!aw) return "";
    return ` → ${aw.others.length ? aw.others.slice(0, 2).map((o) => `${o.name} ${o.n}`).join("·") : t.keyPinNoFloor}`;
  };
  const keyChips =(names: string[] | undefined, alts: { id: string; name: string }[] | undefined) => {
    if (alts?.length && onPickKey) {
      return alts.map((k) => {
        const on = pinnedIds.has(k.id);
        return (
          <button
            type="button"
            className={`radar-flag radar-key radar-keybtn${on ? " on" : ""}`}
            key={k.id}
            title={on ? t.radarKeyUnpin : t.radarKeyShow}
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (!on) stat("qkp"); // 하루 요약: 퀘스트 목록에서 열쇠를 눌러 고정한 횟수
              onPickKey(k.id, k.name);
            }}
          >
            {" "}
            <Icon name="key" /> {k.name}
            {on ? ` 📌${pinWhere(k.id)}` : ""}
          </button>
        );
      });
    }
    return (names ?? []).map((k) => (
      <span className="radar-flag radar-key" key={k} title={t.radarKeyNeeded}>
        {" "}
        <Icon name="key" /> {k}
      </span>
    ));
  };
  // 가이드 열기·'했음' — 목록 줄과 지도에서 누른 퀘스트 줄(RadarMap)이 같은 버튼을 쓴다. onDone = 표시한 뒤 지도의 선택을 푸는 일
  const questBtns = (x: RadarTarget, onDone?: () => void) => x.kind !== "quest" ? null : (
    <>
      {x.slug && (
        <button
          type="button"
          className="radar-hide radar-guide"
          onClick={() => {
            stat("gq");
            void openUrl(guideQuestUrl(lang, x.slug!)).catch(() => {});
          }}
          title={t.radarOpenGuide}
          aria-label={t.radarOpenGuide}
        >
          <Icon name="book" />
        </button>
      )}
      {(x.obj || x.objs?.length) && (
        <button type="button" className="radar-hide radar-done radar-done-chip" onClick={() => { markObjDone(x); onDone?.(); }} title={t.radarObjDone} aria-label={t.radarObjDone}>
          {fill && <Icon name="check" />} {t.radarObjDoneShort}
        </button>
      )}
    </>
  );
  const previewTarget = preview && !hideSide ? visible.find((x) =>
    x.x === preview.x && x.z === preview.z && questKey(x) === questKey(preview) && x.objective === preview.objective
  ) : undefined;
  const rows = visible.map((x, i) => (
        <div className={isPinned(x) ? "radar-row is-pinned" : "radar-row"} key={`${x.kind}-${x.name}-${i}`}
          onMouseEnter={fill ? () => setPreview(x) : undefined}
          onMouseLeave={fill ? () => setPreview(null) : undefined}
        >
          <span className="radar-dot" style={{ background: colorOf(x) }} />
          <span className="radar-name" title={x.kind === "extract" && x.en && x.en !== x.name ? x.en : undefined}>
            {(!fill || x.story) && <span className="radar-kind">{x.story ? t.radarStory : t.radarQuest} </span>}
            {fill ? <strong>{x.name}</strong> : x.name}
            {sortBy === "trader" && x.trader_name && <span className="radar-kind"> · {x.trader_name}</span>}
            {x.kind === "quest" && x.party ? <span className="radar-flag radar-partyq">{t.partyQTag}</span> : null}
            {x.kind === "quest" && x.objective && <span className="radar-sub">{x.objective}</span>}
            {x.cand != null && <span className="radar-flag">{t.radarCand.replace("{n}", String(x.cand))}</span>}
            {x.kind === "quest" && keyChips(x.keys, x.key_alts)}
            {condLabels(x, t).map((c) => (
              <span className="radar-flag" key={c}>
                {" "}
                {c}
              </span>
            ))}
            <span className="radar-actions">
              <button type="button" className="radar-hide radar-pin" aria-pressed={isPinned(x)}
                title={isPinned(x) ? t.radarUnpinQuest : t.radarPinQuest}
                aria-label={isPinned(x) ? t.radarUnpinQuest : t.radarPinQuest}
                onClick={() => toggleQuestPin(x)}>
                <Icon name="pin" />
              </button>
              {questBtns(x)}
              {x.kind === "quest" && (
                <button type="button" className="radar-hide" onClick={() => hideQuest(x)} title={t.radarHideQuest} aria-label={t.radarHideQuest}>
                  <Icon name="x" />
                </button>
              )}
            </span>
          </span>
          <span className="radar-metrics">
            {x.dist != null && <span className="radar-dist" title={t.radarColDistHint}>{Math.round(x.dist)}m</span>}
            {x.rel != null && heading != null && (
              <span className="radar-arrow" style={{ transform: `rotate(${x.rel}deg)` }} title={t.radarColDirHint} aria-hidden="true">
                ↑
              </span>
            )}
            {x.dy != null && Math.abs(x.dy) >= 2.5 && (
              <span className={`radar-dy ${x.dy > 0 ? "up" : "down"}`} title={t.radarColDyHint}>
                {x.dy > 0 ? "▲" : "▼"}
                {Math.round(Math.abs(x.dy))}m
              </span>
            )}
          </span>
        </div>
      ));
  // 목록 오른쪽 '60m ↘ ▲5m' 세 칸이 무엇인지 알 수 있게 목록 위에 '남은 거리 · 방향 · 높이'(보이는 칸만)
  const colNames = [
    visible.some((x) => x.dist != null) && t.radarColDist,
    heading != null && visible.some((x) => x.rel != null) && t.radarColDir,
    visible.some((x) => x.dy != null && Math.abs(x.dy) >= 2.5) && t.radarColDy,
  ].filter(Boolean) as string[];
  const sortControl = visible.length > 0 && (
    <select className="radar-sort" value={sortBy} title={t.radarSort} aria-label={t.radarSort}
      onChange={(e) => {
        const value = e.currentTarget.value as ObjectiveSort;
        setObjectiveSort(value);
        listRef.current?.scrollTo(0, 0);
        try { localStorage.setItem(OBJECTIVE_SORT_KEY, JSON.stringify({ value })); } catch {}
      }}>
      <option value="distance">{t.radarColDist}</option>
      <option value="name">{t.radarSortName}</option>
      <option value="trader" disabled={!hasTraders}>{t.trader}</option>
    </select>
  );
  const colLegend = colNames.length > 0 && (
    <div className="radar-cols" title={[t.radarColDistHint, t.radarColDirHint, t.radarColDyHint].join("\n")}>
      {colNames.join(" · ")}
    </div>
  );
  const doneBlock = doneHere.length > 0 && (
        <div className="radar-hidden">
          <button type="button" className="radar-link" onClick={() => setShowDone((v) => !v)} aria-expanded={showDone}>
            {t.radarDoneObjs.replace("{n}", String(doneHere.length))} {showDone ? "▴" : "▾"}
          </button>
          {showDone &&
            doneHere.map(([name, ks]) => (
              <div className="radar-hidden-row" key={ks[0]}>
                <span className="radar-name">{name}</span>
                <button type="button" className="radar-link" onClick={() => undoObj(ks)}>{t.radarRestore}</button>
              </div>
            ))}
        </div>
      );
  const hiddenBlock0 = hiddenQ.length > 0 && (
        <div className="radar-hidden">
          <button type="button" className="radar-link" onClick={() => setShowHidden((v) => !v)} aria-expanded={showHidden}>
            {t.radarHiddenQuests.replace("{n}", String(hiddenQ.length))} {showHidden ? "▴" : "▾"}
          </button>
          {showHidden && (
            <>
              {hiddenQ.map((h) => (
                <div className="radar-hidden-row" key={h.id}>
                  <span className="radar-name">{h.name}</span>
                  <button type="button" className="radar-link" onClick={() => restoreQuest(h.id)}>{t.radarRestore}</button>
                </div>
              ))}
              <button type="button" className="radar-link" onClick={() => saveHidden([])}>{t.radarRestoreAll}</button>
            </>
          )}
        </div>
      );
  const hiddenBlock = (
    <>
      {doneBlock}
      {hiddenBlock0}
    </>
  );
  const emptyHint = null; // 퀘스트가 없을 때 이유는 지도 칩 아래 한 줄(questNote)이 이미 보여 준다 — 같은 말을 두 번 하지 않게
  const objectives = (
    <div className="radar-side">
      <div className="radar-side-in">
        {visible.length > 0 && (
          <div className="radar-side-heading">
            <b title={[t.radarColDistHint, t.radarColDirHint, t.radarColDyHint].join("\n")}>{t.radarObjectives} · {visible.length}</b>
            {sortControl}
          </div>
        )}
        <div ref={listRef} className="radar-list" tabIndex={0} aria-label={t.radarObjectives}>{rows}</div>
        {hiddenBlock}
      </div>
    </div>
  );
  const targetList = (
    <div className="radar-list">
      {emptyHint}
      {visible.length > 0 && <div className="radar-side-heading">{sortControl}{colLegend}</div>}
      <div ref={listRef} className="radar-list radar-compact-scroll" tabIndex={0} aria-label={t.radarObjectives}>{rows}</div>
      {hiddenBlock}
    </div>
  );
  // 맵 선택·스토리·크기·고정·내 위치 크게·지도 불투명도·파티·미니맵·사용법 — 카드는 지도 아래, 나란히는 오른쪽 열 위
  // (나란히 패널은 지도 높이를 '패널 − 210px'로 잡아서, 아래에 붙이면 파티 패널 등이 잘린다)
  // 목표 목록과 위아래로 쌓인 조작부가 길어 파티 버튼이 창 밖(카드 안 스크롤)으로 밀리지 않게:
  // 자주 쓰는 도구(맵·스토리·크기·파티·미니맵)는 한 줄로 지도 바로 아래(파티 창도 그 바로 밑), 목록은 그다음, 덜 만지는 것은 맨 아래
  const miniBtn = onMini && (!fill || mapOnly) && (
    <button type="button" className="radar-mini-btn" onClick={() => onMini(true)} title={t.radarMiniHint} data-tool="mini">
      <Icon name="map" /> {t.radarMini}
    </button>
  );
  const panelBtns = fill && (
    <>
      <button type="button" className={`radar-mini-btn${hideUnder ? " on" : ""}`} aria-expanded={!hideUnder} data-tool="hide-under"
        title={(hideUnder ? t.radarPanelShow : t.radarPanelHide).replace("{name}", t.radarPanelUnder)}
        onClick={() => togglePanel(HIDE_UNDER_KEY, setHideUnder, "mhu")}>
        <Icon name={hideUnder ? "eyeOff" : "eye"} /> {t.radarPanelUnder}
      </button>
      <button type="button" className={`radar-mini-btn${hideSide ? " on" : ""}`} aria-expanded={!hideSide} data-tool="hide-side"
        title={(hideSide ? t.radarPanelShow : t.radarPanelHide).replace("{name}", t.radarPanelList)}
        onClick={() => togglePanel(sideKey, setHideSide, "mfs")}>
        <Icon name={hideSide ? "eyeOff" : "eye"} /> {t.radarPanelList}
      </button>
    </>
  );
  const sideBtns = (
    <>
      {!fill && partyBtn}
      {miniBtn}
      {panelBtns}
    </>
  );
  const toolbarOf = (withBtns: boolean) => (
    <>
      {/* 지도에 고정한 열쇠 — 이 맵에 나오는 자리 수(없으면 흐리게), ✕ 로 풀기 */}
      {keyPins && keyPins.length > 0 && (
        <div className="radar-layers key-pins">
          <span className="key-pins-h" title={keyPins.length >= KEY_PINS_MAX ? t.keyPinsFull : undefined}>
            📌 {t.keyPinsTitle}
            {keyPins.length >= KEY_PINS_MAX ? ` ${keyPins.length}/${KEY_PINS_MAX}` : ""}
          </span>
          {keyPins.map((p) => {
            const g = pinnedSpawns?.groups.find((x) => x.id === p.id);
            const n = g?.pts.length ?? 0;
            // 이 맵에 자리가 없으면 어디에 나오는지 바로 적는다(눌렀는데 지도에 아무것도 안 뜨는 이유)
            const aw = pinnedSpawns?.away?.[p.id];
            const where = n || !aw ? "" : aw.others.length ? aw.others.slice(0, 2).map((o) => `${o.name} ${o.n}`).join("·") : t.keyPinNoFloor;
            const tip = n ? t.keyPinHere.replace("{n}", String(n)) : where && aw?.others.length ? t.keySpawnsOther.replace("{list}", aw.others.map((o) => `${o.name} ${o.n}`).join(" · ")) : where || t.keyPinNotHere;
            return (
              <span
                key={p.id}
                className={`radar-chip${n ? " on" : ""}`}
                title={`${p.name} — ${tip}${aw?.pile ? ` (${t.keyPinPile})` : ""}`}
                style={g && n ? { borderColor: g.color, color: g.color } : undefined}
              >
                {g?.short || p.short || p.name.replace(/\s*\([^)]*\)\s*$/, "")}
                {n ? ` ${n}` : ""}
                {where ? ` → ${where}` : ""}
                <button className="key-pin-x" aria-label={t.keyPinRemove} title={t.keyPinRemove} onClick={() => onUnpinKey?.(p.id)}>
                  ✕
                </button>
              </span>
            );
          })}
        </div>
      )}
      <div className="radar-foot">
          {/* 스토리(메인 퀘스트) 챕터 — 게임이 스토리 진행을 로그에 안 남겨 자동 감지가 안 된다 → 진행 중인 챕터를 직접 고른다 */}
          {(data.story_chapters?.length ?? 0) > 0 && (
            <select className="radar-map" value={story === "all" || story === "auto" || data.story_chapters!.some((c) => c.id === story) ? story : ""} onChange={(e) => { stat("stc"); onPickStory(e.target.value); }} aria-label={t.radarStoryPick} title={t.radarStoryHint}>
              <option value="">{t.radarStoryOff}</option>
              <option value="auto">{t.radarStoryAuto}</option>
              {data.story_chapters!.map((c) => (
                <option key={c.id} value={c.id}>
                  {t.radarStory}: {c.name}
                </option>
              ))}
              <option value="all">{t.radarStoryAll}</option>
            </select>
          )}
          {withBtns && sideBtns}
        </div>
        {!fill && partyPanel}
      </>
  );
  const toolbar = toolbarOf(false); // 지도가 있는 화면 — 버튼은 도구 줄에
  // 덜 만지는 것 — 카드에선 목표 목록 아래 맨 끝
  const moreControls = (
    <>
        <div className="radar-view-options">
          {fixedCtl}
          {bigMeCtl}
        </div>
        {onMapAlpha && (
          <label className="radar-size" title={t.radarMapOpacityHint}>
            <span>{t.radarMapOpacity}</span>
            <input type="range" min={0} max={100} step={5} value={mapAlpha} onChange={(e) => onMapAlpha(Number(e.target.value))} aria-label={t.radarMapOpacity} />
            <span className="radar-size-val">{mapAlpha}%</span>
          </label>
        )}
        {onTextScale && (
          <label className="radar-size" title={t.radarTextScaleHint}>
            <span>{t.radarTextScale}</span>
            <input type="range" min={80} max={200} step={10} value={textScale} onChange={(e) => onTextScale(Number(e.target.value))} aria-label={t.radarTextScale} />
            <span className="radar-size-val">{textScale}%</span>
          </label>
        )}
        {/* 긴 사용법 안내는 접어 둔다 — 칩·슬라이더·맵 선택과 함께 한 화면에 있으면 하단이 복잡하다 */}
        {/* 안내 문단은 상자 하나(radar-help-body)에 — 나란히에선 이 상자가 지도 위에 뜨는데, 문단마다 띄우면 같은 자리에서 서로 덮는다 */}
        <details className="radar-help" open={showHelp}>
          <summary onClick={(e) => {
            e.preventDefault();
            if (!showHelp && fill) setShowParty(false);
            setShowHelp(!showHelp);
          }}>{t.radarHelp}</summary>
          <div className="radar-help-body">
            <div className="radar-note">{t.radarMapNote}</div>
            <div className="radar-note">{t.radarMyExitsNote}</div>
          </div>
        </details>
        {MAP_SETUP_HELP_ON && (<>
        <details className="radar-help">
          <summary>{t.setupTitle}</summary>
          <SetupCheck t={t} />
        </details>
        <details className="radar-help">
          <summary>{t.safetyTitle}</summary>
          <SafetyNote t={t} />
        </details>
        </>)}
      </>
  );
  const controls = (
    <>
      {toolbar}
      {moreControls}
    </>
  );
  const controlsNoMap = (
    <>
      {toolbarOf(true)}
      {moreControls}
    </>
  );
  // 하루 요약(세션당 1번): 스토리 '자동'인데 로그로 추정한 챕터가 없음 sa0 · 있음 sau — 게임 패치로 스토리 경고 줄이
  // 없어지면(story_progress 가 읽는 신호) sa0 만 늘어 조용한 고장을 다음 날 알 수 있다
  if (story === "auto" && data.story_auto) statEmpty(data.story_auto.length ? "sau" : "sa0");
  // 스크린샷 폴더·스크린샷·맵이 아직 없어도 안내 문구 아래에
  // 맵 선택·크기·고정·내 위치 크게·불투명도·파티·미니맵을 그대로 보여 준다(레이드 전에 파티 방부터 들어가는 경우 등).
  const noMapHint = mapReady(data) ? null : !data.folder ? t.radarNoFolder : !data.shot && !data.pre_raid ? t.radarNoShot : !data.map ? (data.unknown_preset ? t.radarNewMap : t.radarNoMap) : null;
  if (noMapHint) {
    statEmpty(emptyKey(data));
    return (
      <div className="radar" ref={radarRef}>
        {header}
        {error(data, t)}
        <div className="hint">{noMapHint}</div>
        {controlsNoMap}
      </div>
    );
  }
  return (
    <div className="radar" ref={radarRef}>
      {header}
      {error(data, t)}
      {!fill && stale && <div className="radar-warn">{t.radarStale}</div>}
      {/* 레이드 로딩 화면에서 맵을 미리 띄운 상태 — 위치·방향은 첫 스크린샷부터 */}
      {!data.shot && data.pre_raid && <div className="hint">{data.browse ? t.radarBrowse : t.radarPreRaid}</div>}
      {data.shot && heading == null && <div className="hint">{t.radarDirUnknown}</div>}
      {story === "auto" && data.story_auto && data.story_auto.length === 0 && <div className="hint">{t.radarStoryAutoNone}</div>}
      {/* 사이트에서 체크한 스토리 목표는 지도에서 뺀다 — 몇 개 뺐는지 + 다시 보이기(지표 ssh 노출·ssc 다시 보이기) */}
      {story && (data.story_site_hidden ?? 0) > 0 && (
        <div className="hint" ref={(el) => { if (el && !siteSeen.current) { siteSeen.current = true; stat("ssh"); } }}>
          {t.radarStorySite.replace("{n}", String(data.story_site_hidden))}{" "}
          <button type="button" className="radar-link" onClick={() => {
            stat("ssc");
            fetch(`${PYTHON_API}/progress/story`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ v: 1, clear: true }) }).catch(() => {});
          }}>{t.radarStorySiteShow}</button>
        </div>
      )}
      {fill ? (
        <div className={`radar-maprow${leftW != null ? " capw" : ""}`}>
          <div className="radar-leftcol" style={leftW != null ? { flex: "0 0 auto", width: leftW } : undefined}>
            <RadarMap questBtns={questBtns} focusPin={focusPin} data={dataView!} lang={lang} t={t} showScav={showScav} onToggleScav={onToggleScav} layers={layers} onToggleLayer={toggleLayer} hiddenQuests={hiddenSet} size={wideSize} fixed={fixed} highlightKey={highlightKey} keySpawns={keySpawns} pinnedSpawns={pinnedSpawns} isQuestPinned={isPinned} onToggleQuestPin={toggleQuestPin} bigMe={bigMe} mapAlpha={mapAlpha / 100} friends={friendsHere}
              previewTarget={previewTarget} onSize={pickWideCap} sizeRange={[WIDE_MAP_CAP_MIN, fitSize ?? wideSize]} onWidth={pickWideCapW} widthRange={[WIDE_MAP_CAPW_MIN, fitW ?? WIDE_MAP_CAPW_MIN]} onSizeReset={resetWideMap} extraTools={sideBtns} />
            {!hideUnder && <div className="radar-under">{controls}</div>}
          </div>
          {!hideSide && (objectiveHost ? createPortal(objectives, objectiveHost) : objectives)}
        </div>
      ) : (
        <>
          <RadarMap questBtns={questBtns} focusPin={focusPin} data={dataView!} lang={lang} t={t} showScav={showScav} onToggleScav={onToggleScav} layers={layers} onToggleLayer={toggleLayer} hiddenQuests={hiddenSet} size={size} fixed={fixed} highlightKey={highlightKey} keySpawns={keySpawns} pinnedSpawns={pinnedSpawns} isQuestPinned={isPinned} onToggleQuestPin={toggleQuestPin} bigMe={bigMe} mapAlpha={mapAlpha / 100} friends={friendsHere}
            onSize={(px) => { const v = Math.max(RADAR_SIZE_MIN, Math.min(RADAR_SIZE_MAX, px)); if (v !== size) onSize(v); }} sizeRange={[RADAR_SIZE_MIN, RADAR_SIZE_MAX]}
            width={width || undefined} widthRange={[RADAR_WIDTH_MIN, RADAR_WIDTH_MAX]}
            onWidth={onWidth ? (px) => { const v = Math.max(RADAR_WIDTH_MIN, Math.min(RADAR_WIDTH_MAX, px)); if (v !== width) onWidth(v); } : undefined}
            onSizeReset={() => { onWidth?.(0); onSize(RADAR_SIZE_DEFAULT); }} extraTools={sideBtns} />
          {toolbar}
          {targetList}
          {moreControls}
        </>
      )}
    </div>
  );
}

function error(data: RadarState, t: Strings) {
  if (data.error) statEmpty("rde");
  return data.error ? <div className="radar-warn">{t.radarDataError}</div> : null;
}

function PartyPanel({ party, t, maps, mapId, onPickMap, onFold }: { party: PartyApi; t: Strings; maps: { id: string; name: string }[]; mapId: string | null; onPickMap?: (id: string | null) => void; onFold: () => void }) {
  const titleId = useId();
  const recSeen = useRef(false); // 추천 줄 노출 지표(pq)는 패널을 연 동안 한 번만
  const [codeIn, setCodeIn] = useState("");
  const [copied, setCopied] = useState(false);
  const [bad, setBad] = useState(false);
  const [editMid, setEditMid] = useState<string | null>(null); // 별명 고치는 중인 파티원
  const [editVal, setEditVal] = useState("");
  const [, tick] = useState(0);
  // 목록의 '12초 전'을 갱신
  useEffect(() => {
    const iv = window.setInterval(() => tick((n) => n + 1), 5000);
    return () => window.clearInterval(iv);
  }, []);
  const mapName = (id?: string) => maps.find((m) => m.id === id)?.name ?? id ?? "?";
  const now = Date.now();
  const copy = () => {
    if (!party.code) return;
    void navigator.clipboard?.writeText(party.code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }).catch(() => {});
  };
  const doJoin = () => {
    const c = normCode(codeIn);
    if (!validCode(c)) {
      setBad(true);
      return;
    }
    setBad(false);
    party.join(c);
    setCodeIn("");
  };
  return (
    <div className="party" role="region" aria-labelledby={titleId}>
      <div className="party-head">
        <b id={titleId}>{t.partyTitle}</b>
        <button type="button" className="party-close" data-tool="party-fold" onClick={onFold} aria-label={t.partyClose} title={t.partyFoldHint}>
          <Icon name="x" />
        </button>
      </div>
      <div className="party-row">
        {/* 내 닉네임을 어디서 바꾸는지 알 수 있게 라벨 + 방 안에선 안내 한 줄 */}
        <span className="party-name-lbl">{t.partyMyName}</span>
        <input
          type="text"
          value={party.name}
          placeholder={defaultPartyName()}
          maxLength={16}
          onChange={(e) => party.setName(e.target.value)}
          onBlur={() => party.applyName()}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              party.applyName();
              (e.target as HTMLInputElement).blur();
            }
          }}
          aria-label={t.partyMyName}
          title={party.code ? t.partyNameLiveHint : t.partyNamePh}
        />
      </div>
      {party.code && <div className="party-hint">{t.partyNameLiveShort}</div>}
      {!party.code ? (
        <div className="party-row">
          <button type="button" onClick={() => party.create()}>{t.partyCreate}</button>
          <input type="text" className="code" value={codeIn} placeholder={t.partyCodePh} maxLength={8} onChange={(e) => setCodeIn(normCode(e.target.value))} onKeyDown={(e) => e.key === "Enter" && doJoin()} aria-label={t.partyCodePh} />
          <button type="button" onClick={doJoin}>{t.partyJoin}</button>
          {bad && <span className="party-warn">{t.partyBadCode}</span>}
          {party.status === "full" && <span className="party-warn">{t.partyFull}</span>}
        </div>
      ) : (
        <>
          <div className="party-row">
            <span className="party-note">{t.partyRoom}</span>
            <span className="party-code">{party.code}</span>
            <button type="button" onClick={() => { stat("pcc"); copy(); }}>{copied ? t.partyCopied : t.partyCopy}</button>
            <button type="button" onClick={() => { stat("plv"); party.leave(); }}>{t.partyLeave}</button>
            {party.status === "connecting" && <span className="party-warn">{t.partyConnecting}</span>}
            {party.status === "error" && <span className="party-warn">{t.partyError}</span>}
            {party.status === "paused" && (
              <>
                <span className="party-warn">{party.pauseWhy === "server" ? t.partyPausedServer : party.pauseWhy === "idle" ? t.partyPausedIdle : t.partyPausedFail}</span>
                <button type="button" onClick={() => party.resume()}>{t.partyRetry}</button>
              </>
            )}
          </div>
          <label className="radar-chk">
            <input type="checkbox" checked={party.share} onChange={(e) => party.setShare(e.target.checked)} /> {t.partyShare}
          </label>
          {/* 진행 퀘스트 공유 → 같이 할 맵 추천 */}
          {party.questsOn && (
            <>
              <label className="radar-chk" title={t.partyShareQHint}>
                <input type="checkbox" checked={party.shareQuests} onChange={(e) => party.setShareQuests(e.target.checked)} /> {t.partyShareQ}
              </label>
              <label className="radar-chk" title={t.partyShowQHint}>
                <input type="checkbox" checked={party.showQuests} onChange={(e) => { if (!e.target.checked) stat("pqo"); party.setShowQuests(e.target.checked); }} /> {t.partyShowQ}
              </label>
              <div className="party-rec" ref={(el) => { if (el && party.rec?.maps.length && !recSeen.current) { recSeen.current = true; stat("pq"); } }}>
                <span className="party-note">{t.partyRecTitle}</span>{" "}
                {!party.rec ? (
                  <span className="party-note">{t.partyRecWait}</span>
                ) : party.rec.maps.length === 0 ? (
                  <span className="party-note">{t.partyRecNone}</span>
                ) : (
                  party.rec.maps.map((m) => (
                    <button key={m.id} type="button" className={`radar-chip${m.id === mapId ? " on" : ""}`} title={m.quests.join(" · ")}
                      onClick={() => { stat("pqm"); onPickMap?.(m.id); }}>
                      {t.partyRecRow.replace("{map}", m.name).replace("{n}", String(m.shared))}
                      {party.rec!.members > 2 && m.full > 0 ? t.partyRecAll.replace("{n}", String(m.full)) : ""}
                    </button>
                  ))
                )}
              </div>
            </>
          )}
          {party.me && (
            <div className="party-mem">
              <span className="party-dot" style={{ background: party.me.color }} /> {party.name.trim() || defaultPartyName()} ({t.partyMe})
            </div>
          )}
          {party.friends.length === 0 && party.status === "on" && <div className="party-note">{t.partyNoMembers}</div>}
          {party.friends.map((f) => (
            <div className="party-mem" key={f.mid}>
              <span className="party-dot" style={{ background: f.color, opacity: f.online ? 1 : 0.4 }} />{" "}
              {editMid === f.mid ? (
                <input
                  type="text"
                  className="party-alias"
                  autoFocus
                  value={editVal}
                  maxLength={16}
                  placeholder={f.orig ?? f.name}
                  onChange={(e) => setEditVal(e.target.value)}
                  onBlur={() => {
                    party.setAlias(f.mid, editVal);
                    setEditMid(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                    if (e.key === "Escape") {
                      e.stopPropagation();
                      setEditMid(null);
                    }
                  }}
                  aria-label={t.partyAlias}
                />
              ) : (
                <>
                  <span title={f.orig ? `${t.partyAliasOrig}: ${f.orig}` : undefined}>{f.name}</span>
                  <button
                    type="button"
                    className="party-alias-btn"
                    title={t.partyAliasHint}
                    aria-label={t.partyAlias}
                    onClick={() => {
                      setEditMid(f.mid);
                      setEditVal(f.orig ? f.name : "");
                    }}
                  >
                    ✎
                  </button>
                </>
              )}
              <span className="st">
                {!f.online ? t.partyOffline : f.at == null ? t.partyNoPos : f.map !== mapId ? t.partyOtherMap.replace("{map}", mapName(f.map)) : friendAgo(now - f.at, t)}
              </span>
            </div>
          ))}
        </>
      )}
      <div className="party-note">{t.partyNote}</div>
    </div>
  );
}
