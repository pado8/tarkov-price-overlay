// 전체 지도(미니맵). SVG 지도 그림(CC BY-NC-SA·치트 금지 조항)은 쓰지 않고
// 사이드카 /radar/map 이 tarkov.dev API 좌표로 추린 점·윤곽만 찍는다.
// 미니맵이라 PMC 탈출구·스캐브 탈출구·트랜짓·퀘스트 위치만(각각 켜고 끔). 잠긴 문·위험·상자·스폰은 데이터만 받아 두고 아직 안 그린다.
// 미니맵 동작: 새 스크린샷이 오면 내 위치로 돌아오고(확대 배율은 유지), 확대 배율은 기억한다. 🔒 화면 잠금이면 보던 화면에 머문다.
// 좌표계: 게임 x → 오른쪽, 게임 z → 위. 북쪽이 어디인지는 보장하지 않으므로(맵마다 다름) 사용자가 90°씩 돌릴 수 있고,
// '고정' 을 끄면 바라보는 쪽이 위가 되게 지도가 돈다.
import { useEffect, useMemo, useRef, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { loadManualStarted, toggleManualStarted, pruneManualStarted, onManualStartedChange, questModeKey } from "./manualStarted";
import { PYTHON_API } from "./engine";
import type { RadarState, RadarTarget } from "./Radar";
import type { Friend } from "./party";
import { Icon } from "./Icon";
import { stat } from "./statBus";
import { btrGuesses, btrRange, guessRoute, mmss, syncRoutes, type BtrModel, type BtrSync } from "./btrModel";
import { startSpan } from "./mapSpan";
import { bpDocsForMap, type BpDocKind } from "./battlePassDocs";

// 지도 글자 크기 배율(%) — 4K 같은 고해상도 모니터에서 글자가 작을 때 키운다. 이름표·지역명·파티원 이름에만 곱한다(점·아이콘은 그대로).
// 본 창·미니맵 창이 같은 값을 쓰도록 localStorage 에 두고, 다른 창은 storage 이벤트, 같은 창은 아래 이벤트로 바로 따라온다.
export const MAP_TEXT_SCALE_KEY = "tarkov.radar.textScale";
const MAP_TEXT_SCALE_EVENT = "tarkov-map-text-scale";
export const loadMapTextScale = (): number => {
  try {
    const n = Number(localStorage.getItem(MAP_TEXT_SCALE_KEY));
    return Number.isFinite(n) && n >= 80 && n <= 200 ? Math.round(n) : 100;
  } catch {
    return 100;
  }
};
export const saveMapTextScale = (v: number) => {
  try {
    localStorage.setItem(MAP_TEXT_SCALE_KEY, String(Math.min(200, Math.max(80, Math.round(v)))));
  } catch {}
  window.dispatchEvent(new Event(MAP_TEXT_SCALE_EVENT));
};
function useMapTextScale(): number {
  const [v, setV] = useState(loadMapTextScale);
  useEffect(() => {
    const on = (e: Event) => {
      if (e instanceof StorageEvent && e.key !== MAP_TEXT_SCALE_KEY) return;
      setV(loadMapTextScale());
    };
    window.addEventListener("storage", on);
    window.addEventListener(MAP_TEXT_SCALE_EVENT, on);
    return () => {
      window.removeEventListener("storage", on);
      window.removeEventListener(MAP_TEXT_SCALE_EVENT, on);
    };
  }, []);
  return v / 100;
}
import { RaidPrep } from "./RaidPrep";
import { PlanOverlay, PlanPanel, loadPlans, savePlans, newPlanId, nearestGroup, planExit, planWarnings, PLAN_REACH_M, type LootPlan, type SpawnGroup } from "./LootPlan";
import { remapDone } from "./planDone";
import { PLAN_KEY } from "./LootPlan";
import { useStorageSync } from "./storageSync";
import { LOOT_GROUP_ICON, LOOT_ICON_PATH, lootBadgeSize, lootIconOf, lootInDrawOrder, type LootRow } from "./lootIcons";
import { lootKindName } from "./lootKindNames";
import { exTags } from "./exTags";

const ROT_KEY = "tarkov.radar.mapRot.v2"; // {[slug]: 0|90|180|270} — v2: 기본 회전이 tarkov.dev 지도 방향으로 바뀌어 옛 수동 회전은 버린다
export const LAYER_KEY = "tarkov.radar.mapLayers";
const IMG_KEY = "tarkov.radar.mapImg"; // "0" = 지도 그림 끔
const HOLD_KEY = "tarkov.radar.mapHold"; // "1" = 화면 잠금(새 스크린샷이 와도 보던 화면 유지)
// tarkov.dev 층 이름(영어) → 화면 언어. 없는 이름은 원문
const FLOOR_NAMES: Partial<Record<string, Record<string, string>>> = {
  ko: {
    "2nd Floor": "2층", "3rd Floor": "3층", "4th Floor": "4층", "5th Floor": "5층", "Second Level": "2층",
    Underground: "지하", Tunnels: "터널", Bunkers: "벙커", Garage: "주차장", Technical: "기술층",
  },
  ru: {
    "2nd Floor": "2-й этаж", "3rd Floor": "3-й этаж", "4th Floor": "4-й этаж", "5th Floor": "5-й этаж", "Second Level": "2-й уровень",
    Underground: "Подземный", Tunnels: "Тоннели", Bunkers: "Бункеры", Garage: "Гараж", Technical: "Технический",
  },
  zh: {
    "2nd Floor": "2层", "3rd Floor": "3层", "4th Floor": "4层", "5th Floor": "5层", "Second Level": "2层",
    Underground: "地下", Tunnels: "隧道", Bunkers: "地堡", Garage: "车库", Technical: "技术层",
  },
};

/** 내 높이·위치로 층 고르기 — extents 의 높이 범위 안이고(구역이 있으면 그 사각형 안) 처음 맞는 층. 없으면 null(지상) */
function autoFloor(layers: NonNullable<MapDoc["img"]>["layers"], x: number, y: number, z: number): string | null {
  for (const l of layers) {
    for (const e of l.ext) {
      if (y < e.h[0] || y > e.h[1]) continue;
      if (!e.b.length) return l.g;
      for (const r of e.b) {
        const [x1, z1, x2, z2] = r;
        if (x >= Math.min(x1, x2) && x <= Math.max(x1, x2) && z >= Math.min(z1, z2) && z <= Math.max(z1, z2)) return l.g;
      }
    }
  }
  return null;
}
const SPAN_KEY = "tarkov.radar.mapSpan"; // 짧은 변이 몇 m 인지(확대 배율). 휠로 바꾸면 기억 — 큰 지도가 처음 여는 맵의 시작 배율
const SPAN_DEFAULT = 300;
// 미니맵이 처음 여는 맵의 시작 배율을 큰 지도와 따로 기억한다.
// SPAN_KEY 하나를 같이 쓰면 큰 지도를 넓게 본 만큼 미니맵도 축소된 채 시작한다.
const SPAN_MINI_KEY = "tarkov.radar.mapSpanMini";
const SPAN_MINI_DEFAULT = 120; // 미니맵은 내 주변을 크게(전엔 큰 지도와 같은 300m)
const SPAN_MIN = 30;
const SPAN_MAX = 4000;
const FLOOR_M = 5; // 층 구역이 다르고 높이 차도 이보다 크면 다른 층으로 보고 흐리게
const DIM = 0.45;
const Q_OTHER_FLOOR = 0.3; // 보고 있는 층이 아닌 표식 — 많이 흐리게(퀘스트 점은 흐리지 않고 옆에 층 이름)
export const PARTY_Q_COLOR = "#58d8e0"; // 파티원만 하는 퀘스트 점 — 내 퀘스트(금색)·스토리(보라)와 구별
export const SCAV_COLOR = "#f0f0f0"; // 스캐브 탈출구 — 회색(#9a9a9a)은 어두운 지도 그림 위에서 묻혀 밝은 흰색으로

type Pt = [number, number, number]; // x, y, z
export type SwitchStep = { id: string; kind: string; p: Pt }; // kind = lever·power·button·console·urinal·pump
export type MapDoc = {
  slug: string;
  name: string;
  rot: number | null;
  bounds: { minx: number; maxx: number; minz: number; maxz: number } | null;
  // 지도 그림(tarkov.dev SVG, CC BY-NC-SA 4.0): 좌표 변환은 tarkov.dev 사이트(maps.json·getCRS)와 같은 식
  img?: {
    url: string; rot: number; bounds: [number, number][]; transform: number[]; credit: string;
    base: string | null; // SVG 바탕 그룹 id(지상)
    layers: { name: string; g: string; ext: { h: [number, number]; b: number[][] }[] }[]; // 층: 그룹 id + 높이·구역(x1,z1,x2,z2)
  } | null;
  extracts: { name: string; en?: string; p: Pt; faction: string; switch: boolean; outline: [number, number][]; sw?: SwitchStep[]; rules?: ExRules }[]; // rules = 탈출 조건(시즌 조건 · 요금 · 필요 물건) · en = 영어 원문(내 탈출구 맞춤) · sw = 열려면 눌러야 하는 스위치(순서대로)
  transits: { name: string; p: Pt; outline: [number, number][]; cond?: number }[]; // cond = 게임 자료에 조건이 있는 환승
  hazards: { name: string; type: string; p: Pt | null; outline: [number, number][]; nomark?: boolean; holes?: [number, number][][] }[]; // holes = 붓으로 칠한 영역의 구멍 // nomark = 가장자리 띠로 줄이며 나뉜 조각 — 영역만 그리고 아이콘·이름표는 없음
  locks: { p: Pt; type: string; key?: string | null; kn?: string; loot?: Record<string, number> }[]; // key = 여는 열쇠 아이템 id
  containers: Pt[];
  zones?: { name: string; p: Pt }[]; // 구역 이름표
  raid_min?: number | null; // 이 맵 레이드 길이(분)
  spawn_groups?: SpawnGroup[]; // 플레이어 스폰 무리(루팅 계획을 붙이는 단위)
  loot?: LootRow[]; // 루팅 상자: 묶음(w 무기·탄 t 기술 m 의료 v 금고·현금 j 재킷 s 캐리어 f 서랍 c 은닉처 b 가방·상자 d 시체) + 종류
  loot_names?: Record<string, string>; // 상자 종류 → 지금 언어의 이름
  spawns: [number, number, number, string][]; // 마지막 = p(PMC) s(스캐브) b(보스) n(스나이퍼) o
  bosses?: BossZone[]; // 보스 스폰 구역(구역별 합침, 마을 단위 무리마다 하나). anywhere = 맵 전역(아무 스캐브 스폰·돌아다니는 파르티잔) → 상자 없이 표식 하나 · main = 배지·이름표를 다는 무리
  cultists?: BossZone[]; // 광신도(사제) — 보스와 따로, '광신도' 층·두건 표식
  weapons: Pt[];
  switches: { id: string; p: Pt; name?: string; ex?: number }[]; // name = tarkov.dev 이름(영어 원문) · ex = 이 스위치로 여는 탈출구(extracts 번호)
  btr?: { name: string; p: Pt }[]; // BTR 정류장(삼림·시내) — 내리는 자리와 이름
  btr_model?: BtrModel | null; // BTR 노선 모델(삼림·시내·등대) — 레이드 시계로 예상 위치 계산(btrModel.ts)
};

// poly = 사용자가 찍은 점을 그대로 이은 다각형(없으면 점 둘레를 감싼 윤곽) · round = 그 다각형 모서리 둥글기(m) · at = 아이콘 자리(없으면 점들의 가운데) — data/boss_user.json
// 시즌 모드 탈출구 조건(엔진 자료에 적힌 것만 온다)
export type ExRules = { closed?: boolean; untar?: boolean; late_min?: number | string; solo?: boolean | "unsure"; skill?: { name: string; level: number }; late?: boolean; unsure?: boolean; gear?: string; pay?: { cur: string; amount: number }; need?: { name: string; n: number } };
export function exRulesText(r: ExRules, t: { [k: string]: string }): string {
  const out: string[] = [];
  if (r.closed) out.push(t.exRuleClosed); // 이번 시즌에는 막힌 협동 탈출구
  if (r.untar) out.push(t.exRuleUntar);
  if (r.late_min != null) out.push(typeof r.late_min === "number" ? t.exRuleLate.replace("{n}", String(r.late_min)) : r.late_min);
  else if (r.late) out.push(t.exRuleLateAny);
  if (r.solo) out.push(r.solo === "unsure" ? `${t.exRuleSolo} (${t.exRuleUnsure})` : t.exRuleSolo); // 솔로 여부만 확인 못 한 줄
  if (r.skill?.name) out.push(t.exRuleSkill.replace("{name}", t[`exSkill${r.skill.name}`] ?? r.skill.name).replace("{n}", String(r.skill.level)));
  if (r.gear) out.push(r.gear === "nopack" ? t.exRuleNoPack : r.gear === "gps" ? t.exRuleGps : r.gear === "climb" ? t.exRuleClimb : r.gear);
  if (r.pay?.amount) out.push(t.exRulePay.replace("{n}", `${r.pay.cur === "EUR" ? "€" : r.pay.cur === "USD" ? "$" : r.pay.cur === "RUB" ? "₽" : ""}${r.pay.amount.toLocaleString()}`));
  if (r.need?.name) out.push(t.exRuleNeed.replace("{name}", r.need.n > 1 ? `${r.need.name} ×${r.need.n}` : r.need.name));
  const text = out.join(" · ");
  return r.unsure && text ? `${text} (${t.exRuleUnsure})` : text;
}
type BossZone = { name: string; pts: [number, number][]; bosses: { name: string; chance: number }[]; anywhere?: boolean; main?: boolean; poly?: boolean; round?: number; at?: [number, number]; note?: string; floor?: string }; // floor = 이 구역이 있는 층(그림 층 id, "base" = 지상) — 다른 층을 볼 땐 흐리게(예: 리저브 벙커 글루하) // note "night" = 야간 맵에서만 나옴(예: 공장의 광신도)
export type Layers = { pmc: boolean; transits: boolean; quests: boolean; hazards: boolean; spawns: boolean; cult: boolean; locks: boolean; trail: boolean; names: boolean; btr: boolean; bpdocs: boolean; switches: boolean; btrGuess: boolean }; // 스캐브 탈출구는 showScav 로 켜고 끈다. 상태는 RadarPanel 이 갖고(목록·지도가 같은 필터) 여기엔 props 로 온다
export const DEFAULT_LAYERS: Layers = { pmc: true, transits: true, quests: true, hazards: true, spawns: false, cult: false, locks: false, trail: true, names: true, btr: false, bpdocs: false, switches: true, btrGuess: true }; // btrGuess = BTR 예상 위치(레이드 시계가 있을 때만 그림) // switches = 맵에 있는 스위치 표시(수가 적어 기본 켬) // 추가 3종은 기본 끔

type Strings = { [k: string]: string };
type Props = {
  data: RadarState;
  lang: string;
  t: Strings;
  showScav: boolean;
  onToggleScav: (v: boolean) => void;
  layers: Layers;
  onToggleLayer: (k: keyof Layers) => void;
  hiddenQuests: Set<string>; // 사용자가 숨긴 퀘스트(task id) — 지도 점·이름표에서 뺀다
  size: number; // 지도 높이(px). 폭은 카드 폭을 따라간다
  fixed: boolean; // true = 지도 고정(↻ 90° 회전만) · false = 바라보는 쪽이 위
  keySpawns?: { map: string; pts: Pt[]; floors?: (string | null)[]; fit?: boolean } | null; // 시세로 조회한 열쇠가 바닥에 나올 수 있는 자리(청록 동그라미, 그 맵일 때만)
  focusPin?: { id: string; n: number } | null; // 목록에서 방금 고정한 열쇠 — 그 자리들이 보이게 한 번 맞춘다
  isQuestPinned?: (quest: RadarTarget) => boolean;
  onToggleQuestPin?: (quest: RadarTarget) => void;
  pinnedSpawns?: { map: string; ids?: string[]; groups: { id: string; name: string; short: string; color: string; pts: Pt[]; floors?: (string | null)[] }[] } | null; // 지도에 고정한 열쇠들(열쇠별 색 점선 동그라미 + 아이콘 글자)
  highlightKey?: string | null; // 시세로 조회한 열쇠 아이템 id — 이 열쇠로 여는 문을 금색으로 강조(잠긴 문 레이어와 무관)
  bigMe?: boolean; // 내 위치 크게(1.4배·흰 테두리) — 다른 표시와 헷갈리지 않게
  mini?: boolean; // 미니맵 모드 — 정사각형 지도만(칩·층·안내 줄 없음), 도구 버튼은 마우스를 올렸을 때만(CSS)
  mapAlpha?: number; // 지도 그림·바탕 불투명도 0~1(표식은 그대로)
  friends?: Friend[]; // 파티 방 친구 중 이 맵에 있는 사람(위치 있는 것만)
  // 지도 크기 조절 — 아래 도구 줄 '지도 크기'를 누르면 지도에 점선 테두리와 손잡이(오른쪽·아래·오른쪽 아래 모서리)가 나오고,
  // 끄는 대로 바로 바뀐다(OBS·Figma 의 크기 손잡이 방식).
  // 범위 자르기·저장은 부르는 쪽(Radar.tsx)이 한다. 미니맵에는 없다.
  onSize?: (px: number) => void; // 세로(지도 높이)
  sizeRange?: [number, number];
  width?: number; // 지도 가로(px) — 없거나 0 이면 담긴 칸 폭을 꽉 채운다
  onWidth?: (px: number) => void;
  widthRange?: [number, number];
  onSizeReset?: () => void; // '원래대로' — 카드 폭·패널에 맞춤
  previewTarget?: RadarTarget;
  questBtns?: (q: RadarTarget, onDone?: () => void) => React.ReactNode; // 누른 퀘스트 줄에 붙일 버튼(가이드·했음)
  extraTools?: React.ReactNode; // 도구 줄 끝에 붙일 버튼(파티·미니맵 모드)
};

// 루팅 계획은 꺼 둔다 — 버튼·지도 위 경로·스폰 자동 표시·'계획에 추가'·레이드 준비의 계획 칸을 숨긴다.
// 코드와 이 PC 에 저장된 계획은 그대로 — true 로 바꾸면 돌아온다.
const PLAN_ON = false;
// 내 라벨(지도에 내가 다는 이름표)도 꺼 둔다 — 버튼을 숨기고 저장된 라벨을 읽지 않는다(지우지는 않음).
// 구역 이름표(한·영·러)는 그대로. true 로 바꾸면 돌아온다.
const LABEL_ON = false;
// 루팅 상자 층 스위치 — 끄면 층 버튼·묶음 줄·지도 위 아이콘을 숨긴다.
// 이 PC 에 저장된 묶음 선택은 지우지 않는다.
const LOOT_ON = true; // 상자 층은 켬(잠긴 문 근처 상자 수 LOCK_LOOT_ON 은 꺼짐)
// 잠긴 문의 '문 근처 상자' 수는 방 안 파밍 종류를 정확히 가릴 근거가 생기기 전까지 내지 않는다. 열쇠 이름은 그대로.
const LOCK_LOOT_ON = false;
// 레이드 준비는 사이트의 레이드 준비(할 퀘스트 고르기·챙길 것)와 달라 헷갈리므로 꺼 둔다.
const PREP_ON = false;
// 통계: 지도 표시 칩을 켠 횟수를 칩마다(하루 요약). 합계 mly 는 예전 값과 비교하려고 그대로 둔다
const CHIP_STAT: Record<string, string> = {
  pmc: "mlp", scav: "mls", transit: "mlt", quest: "mlq", hazard: "mlh", spawn: "mlb",
  lock: "mlk", mykeys: "mlm", trail: "mlr", names: "mln", img: "mli", btr: "mlv", bpdocs: "bpo", // bpo = 배틀 패스 문서 층을 켬
  switch: "mlw", // 스위치 층을 켬
  btrguess: "mlg", // BTR 예상 층을 켬
  cult: "mlc", // 컬티스트 층을 켬
};
const mapGestureSeen = { wheel: false, drag: false }; // 지도 휠 확대·끌기를 쓰는지(세션당 1번 mwz·mdr)
const FLOOR_HINT_KEY = "tarkov.floorKeyHint"; // 층 단축키 안내를 이 PC 에서 이미 띄움
const floorHintMemo = { key: "", n: 0 }; // 이번 레이드에 층 칩을 바꾼 횟수
const SWITCH_COLOR = "#4dd0e1"; // 스위치 층(위험 구역 주황·퀘스트 노랑과 겹치지 않게 청록)
const FRIEND_DIM_MS = 5 * 60 * 1000; // 5분 넘으면 흐리게
const FRIEND_HIDE_MS = 30 * 60 * 1000; // 30분 넘으면 숨김
const FRIEND_FLASH_MS = 2000; // 새 위치는 2초 반짝임
export function friendAgo(ms: number, t: Strings): string {
  const sec = Math.max(0, Math.floor(ms / 1000));
  if (sec < 60) return (t.partyAgoSec ?? "{n}s").replace("{n}", String(sec));
  if (sec < 3600) return (t.radarAgoMin ?? "{n}m").replace("{n}", String(Math.floor(sec / 60)));
  return (t.radarAgoHour ?? "{n}h").replace("{n}", String(Math.floor(sec / 3600)));
}

const cache = new Map<string, MapDoc>();
// 맵별 층 선택(그 레이드 동안). 손으로 고른 층이 다음 레이드에도 굳지 않게 —
// 안내('다음 레이드엔 다시 자동이에요')대로 고른 레이드(raid_ts)가 바뀌면 '자동'
const floorMemo: Record<string, { f: string; raid: number | null }> = {};
const floorFor = (slug: string | null | undefined, raid: number | null | undefined): string => {
  const m = slug ? floorMemo[slug] : undefined;
  return m && m.raid === (raid ?? null) ? m.f : "auto";
};

// 레이드 로딩 화면에서 맵을 알면(로그) 지도 문서를 캐시에 넣고 배경 그림을 받아 디코드해 둔다 — 첫 스크린샷·지도 열기 때
// 바로 그리게. 그림은 사이드카가 Cache-Control 1일로 주므로 <image href> 가 같은 주소를 다시 받지 않는다.
let warmImg: HTMLImageElement | null = null; // 디코드가 끝나기 전에 GC 되지 않게 붙잡아 둔다
// '내 탈출구만'을 새로 읽은 목록마다 한 번 켠다(아래 RadarMap) — 패널이 다시 만들어져도 같은 목록엔 다시 켜지 않게 모듈에 둔다
let exitsAppliedFor: string | null = null;
// 맵 문서를 모드별로 따로 받는 열쇠 — PVE·시즌은 보스 목록(시즌은 그 모드에만 있는 탈출구도)이 다를 수 있다
const mapModeKey = (mode: string): string => (mode === "pve" || mode === "pvp-season" ? mode : "");
export function prefetchMap(slug: string, lang: string, mode = "regular"): void {
  const warm = (d: MapDoc) => {
    if (!d.img) return;
    const url = `${PYTHON_API}${d.img.url}`;
    if (warmImg?.src === url) return; // 같은 맵을 이미 데워 둠
    const im = new Image();
    im.src = url;
    warmImg = im;
    im.decode?.().catch(() => {});
  };
  const key = `${slug}|${lang}|${mapModeKey(mode)}`;
  const hit = cache.get(key);
  if (hit) {
    warm(hit);
    return;
  }
  fetch(`${PYTHON_API}/radar/map?map=${encodeURIComponent(slug)}&lang=${encodeURIComponent(lang === "zh" ? "en" : lang)}&game_mode=${mapModeKey(mode) || "regular"}`)
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((d: MapDoc) => {
      cache.set(key, d);
      warm(d);
    })
    .catch(() => {});
}

/** 맵 전체(지도 그림 포함)가 보이는 보기 — '전체 보기' 버튼과, 내 위치를 모를 때(레이드 시작 전)의 기본 보기 */
function fitViewOf(doc: MapDoc | null, showImg: boolean, box: { w: number; h: number }): { cx: number; cz: number; s: number } | null {
  if (!doc?.bounds) return null;
  const b = { ...doc.bounds };
  if (doc.img && showImg) {
    // 지도 그림까지 다 보이게
    for (const [bx, bz] of doc.img.bounds) {
      b.minx = Math.min(b.minx, bx); b.maxx = Math.max(b.maxx, bx);
      b.minz = Math.min(b.minz, bz); b.maxz = Math.max(b.maxz, bz);
    }
  }
  const spanM = Math.max(b.maxx - b.minx, b.maxz - b.minz, 50) * 1.08;
  return { cx: (b.minx + b.maxx) / 2, cz: (b.minz + b.maxz) / 2, s: Math.min(box.w, box.h) / spanM };
}

/** 스위치 종류 → 짧은 이름(레버·전원 탈출구) */
function swKind(kind: string, t: { [k: string]: string }): string {
  return kind === "power" ? t.radarSwPower : kind === "button" ? t.radarSwButton : kind === "console" ? t.radarSwConsole : kind === "urinal" ? t.radarSwUrinal : kind === "pump" ? t.radarSwPump : t.radarSwLever;
}

/** 맵별 90° 회전 설정(↻로 돌린 값) */
function loadMapRot(slug: string | null | undefined, fallback = 0): number {
  if (!slug) return fallback;
  try {
    const v = localStorage.getItem(ROT_KEY);
    const all = v ? (JSON.parse(v) as Record<string, number>) : {};
    return all[slug] ?? fallback;
  } catch {
    return fallback;
  }
}

// 루팅 상자 층: 묶음별 켜고 끄기 — 기억은 LOOT_KEY
export const LOOT_KEY = "tarkov.radar.lootGroups";
// 묶음 안 종류(LootRow[4] = normalizedName)별 끄기 — 끈 종류만 false 로 저장해 새로 생긴 종류는 켜진 채로 보인다
export const LOOT_KIND_KEY = "tarkov.radar.lootKinds";
// 이번 레이드 이동 자취: 스크린샷을 찍을 때마다 내 위치를 쌓는다. 지도 패널을 닫았다 열어도 남게 모듈에 둔다(앱을 끄면 사라짐)
// 이름표 겹침 판정용 글자 폭 어림 — 한글·한자(U+2E80~)는 글자 크기만큼, 그 밖(영문·키릴)은 좁게(모두 좁게 치면 한글 이름표가 좁게 잡힌다)
const textW = (text: string, wide: number, narrow: number) => [...text].reduce((a, ch) => a + (ch.charCodeAt(0) >= 0x2e80 ? wide : narrow), 0);
const ZONE_NAME_MIN_S = 0.3; // 화면 1m 가 이 px 보다 작게 축소되면 구역 이름표를 숨긴다(작은 지도 전체 보기에서 글자가 겹침)
const TRAIL_MIN_M = 3;
const trailMemo: { key: string; pts: [number, number][] } = { key: "", pts: [] };
const PLAN_SEL_KEY = "tarkov.radar.planSel";
export const MY_LABELS_KEY = "tarkov.radar.myLabels"; // 내가 지도에 단 이름표 {맵: [{p: [x, z], text}]}
type MyLabel = { p: [number, number]; text: string };
// 진행 중 퀘스트에 필요한 열쇠는 자동으로 고정하고, 퀘스트가 끝나면 풀리며, 손으로 끌 수 있다:
// 내 열쇠 = 손으로 고른 것(MY_KEYS_KEY) + 진행 중 퀘스트 열쇠(QUEST_KEYS_KEY, 엔진 quest_keys 마지막 값) − 손으로 끈 퀘스트 열쇠(MY_KEYS_OFF_KEY).
// 퀘스트가 끝나 목록에서 빠지면 자동 표시도, 끈 기록도 같이 사라진다(다음에 다시 필요해지면 다시 자동).
export const MY_KEYS_OFF_KEY = "tarkov.radar.myKeysOff";
export const QUEST_KEYS_KEY = "tarkov.radar.questKeys";
const strList = (key: string): string[] => {
  const v = loadJson<unknown>(key, []);
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
};
export const MY_KEYS_KEY = "tarkov.radar.myKeys"; // 내가 가진 열쇠(아이템 id 목록) — 잠긴 문 층의 '내 열쇠만'·계획의 필요한 열쇠 표시
const lockLootText = (l: Record<string, number> | undefined, t: Strings): string =>
  l ? LOOT_ORDER.filter((g) => l[g]).map((g) => `${lootName(g, t)} ${l[g]}`).join(", ") : ""; // 마지막으로 띄운 루팅 계획 id
export const LOOT_ORDER = ["w", "t", "m", "v", "j", "s", "f", "c", "b", "d"] as const;
export const LOOT_COLOR: Record<string, string> = { w: "#ff8a65", t: "#20262e", m: "#81c784", v: "#ffd54f", j: "#f48fb1", s: "#4db6ac", f: "#d4e157", c: "#b39ddb", b: "#bcaaa4", d: "#90a4ae" };
const LOOT_DEFAULT: Record<string, boolean> = { w: true, t: true, m: true, v: true, j: true, s: true, f: true, c: true, b: true, d: true }; // 처음엔 전부 켬, 사용자가 고른 것은 LOOT_KEY 에 저장
const lootName = (g: string, t: Strings): string => t[`radarLoot_${g}`] ?? t.radarLayerLoot;
const LOOT_INK = "#11151b"; // 아이콘 안 그림 색(어두운 바탕인 '기술·공구'만 아래에서 따로)
// 기술·공구는 검은 바탕 + 흰 그림·흰 테두리 — 파란 배틀 패스 문서 표식과 헷갈리지 않게. 멀리서 찍는 점은 어두운 지도에서도 보이게 흰색
const LOOT_LIGHT = "#ffffff";
const lootInk = (g: string): string => (g === "t" ? LOOT_LIGHT : LOOT_INK);
const lootEdge = (g: string): string => (g === "t" ? LOOT_LIGHT : "#0b0e12");
const lootDot = (g: string): string => (g === "t" ? LOOT_LIGHT : LOOT_COLOR[g] ?? "#bbb");
// 배틀 패스 문서 표식: 다른 지도 배지와 같은 둥근 네모 틀 + 안에 문서 그림(모서리가 접힌 종이와 글줄)
const BP_DOC_COLOR = "#4f9bf0";
const BP_DOC_PATH = "M6 2h8l5 5v15H6zM13.4 3.6v4h4zM9 11h7v1.7H9zM9 14.4h7v1.7H9zM9 17.8h4.6v1.7H9z";
const BpDocChipIcon = () => (
  <svg className="radar-lootbadge" width={14} height={14} viewBox="0 0 24 24" aria-hidden="true">
    <rect width={24} height={24} rx={6} fill={BP_DOC_COLOR} />
    <path d={BP_DOC_PATH} transform="translate(3 3) scale(0.75)" fill={LOOT_INK} fillRule="evenodd" />
  </svg>
);
const LootChipIcon = ({ g, kind }: { g: string; kind?: string }) => (
  <svg className="radar-lootbadge" width={14} height={14} viewBox="0 0 24 24" aria-hidden="true">
    {g === "t" ? <rect x={1} y={1} width={22} height={22} rx={5} fill={LOOT_COLOR[g]} stroke={lootEdge(g)} strokeWidth={2} /> : <rect width={24} height={24} rx={6} fill={LOOT_COLOR[g]} />}
    <path d={LOOT_ICON_PATH[kind ? lootIconOf(kind, g) : LOOT_GROUP_ICON[g]]} transform="translate(3 3) scale(0.75)" fill={lootInk(g)} fillRule="evenodd" />
  </svg>
);

export function loadJson<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    if (!v) return fallback;
    const p: unknown = JSON.parse(v);
    // 배열은 펼쳐 합치지 않는다 — { ...[], ...["a"] } 가 {0:"a"} 객체가 되어 strList(퀘스트 열쇠·'끔' 기록)가
    // 늘 빈 목록을 읽는다(끈 열쇠가 다시 켜지고 레이드 밖 자동 열쇠가 사라짐)
    if (Array.isArray(fallback)) return (Array.isArray(p) ? p : fallback) as T;
    if (p && typeof p === "object" && !Array.isArray(p) && fallback && typeof fallback === "object") return { ...fallback, ...(p as object) } as T;
    return fallback;
  } catch {
    return fallback;
  }
}

function loadSpan(mini: boolean): number {
  try {
    const n = Number(localStorage.getItem(mini ? SPAN_MINI_KEY : SPAN_KEY));
    if (Number.isFinite(n) && n > 0) return Math.max(SPAN_MIN, Math.min(SPAN_MAX, n));
  } catch {}
  return mini ? SPAN_MINI_DEFAULT : SPAN_DEFAULT;
}
// 배율을 '맵 + 미니맵/큰 지도'마다 따로 기억 — 맵마다 크기가 다르고 미니맵은 작아서 한 값으로는
// 레이드마다 휠로 다시 맞춰야 한다. 키 = "m:<맵>"(미니맵)·"b:<맵>"(큰 지도). 저장된 값이 없으면 큰 지도는 마지막 배율(SPAN_KEY),
// 미니맵은 기본 120m(다른 맵의 배율을 물려받으면 주변이 안 보인다)
const SPANS_KEY = "tarkov.radar.mapSpans";
const spanKeyOf = (slug: string | null, mini: boolean) => (slug ? `${mini ? "m" : "b"}:${slug}` : "");
function loadSpans(): Record<string, number> {
  try {
    const v = JSON.parse(localStorage.getItem(SPANS_KEY) || "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}
/** 그 맵·화면(미니/큰)에 기억한 배율 — [배율, 맵별로 기억한 값인가] */
function loadSpanFor(slug: string | null, mini: boolean): [number, boolean] {
  // 미니맵은 맵별 값이 없으면 마지막 배율이 아니라 기본 120m(mapSpan.ts) — 큰 지도는 마지막 배율
  return startSpan(loadSpans()[spanKeyOf(slug, mini)], !!slug, mini, mini ? SPAN_MINI_DEFAULT : loadSpan(false), SPAN_MIN, SPAN_MAX, SPAN_MINI_DEFAULT);
}
function saveSpanFor(slug: string | null, mini: boolean, sp: number): void {
  try {
    localStorage.setItem(mini ? SPAN_MINI_KEY : SPAN_KEY, String(sp)); // 그 화면(미니/큰)의 마지막 배율 — 처음 여는 맵의 시작 배율
    const k = spanKeyOf(slug, mini);
    if (!k) return;
    const all = loadSpans();
    all[k] = sp;
    localStorage.setItem(SPANS_KEY, JSON.stringify(all));
  } catch {}
}

/** 맵 문서(좌표·그림 메타) 받기 — 맵·언어별 캐시 */
// mode: 보스·광신도는 PVE 자료가 따로 있다(예: 시내 콜론타이) — pve 면 그 자료로 받은 문서를 따로 캐시
function useMapDoc(slug: string | null, lang: string, mode = "regular"): { doc: MapDoc | null; err: boolean | "nomap" } {
  const mk = mapModeKey(mode);
  const [doc, setDoc] = useState<MapDoc | null>(slug ? cache.get(`${slug}|${lang}|${mk}`) ?? null : null);
  const [err, setErr] = useState<false | true | "nomap">(false); // "nomap" = 엔진이 이 맵의 지도 자료를 모름(새 맵)
  useEffect(() => {
    if (!slug) return;
    const key = `${slug}|${lang}|${mk}`;
    const hit = cache.get(key);
    if (hit) {
      setDoc(hit);
      return;
    }
    let dead = false;
    setErr(false);
    // 다른 맵 문서가 남아 있으면 비운다 — 안 비우면 받는 동안·실패했을 때 옛 맵 그림·탈출구 위에 새 맵 좌표로 내 위치가 찍힌다
    // (오류 문구도 !doc 일 때만 보인다). 같은 맵의 다른 언어 문서는 받는 동안 그대로 둔다
    setDoc((d) => (d && d.slug === slug ? d : null));
    fetch(`${PYTHON_API}/radar/map?map=${encodeURIComponent(slug)}&lang=${encodeURIComponent(lang === "zh" ? "en" : lang)}&game_mode=${mk || "regular"}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: MapDoc) => {
        cache.set(key, d);
        if (!dead) setDoc(d);
      })
      .catch((e) => {
        if (!dead) setErr(e instanceof Error && e.message === "404" ? "nomap" : true);
      });
    return () => {
      dead = true;
    };
  }, [slug, lang, mk]);
  return { doc, err };
}

/** 지도 그림(tarkov.dev SVG)을 화면에 놓는 아핀 행렬. tarkov.dev 사이트와 같은 식 — (x, z)를 coordinateRotation 만큼 돌린 뒤
 * px = t0·rx + t1, py = −t2·rz + t3. 그림은 bounds 두 모서리의 투영 사각형을 꽉 채우므로 그림 픽셀 (u, v) → 투영 (pxmin+u, pymin+v)
 * → 역변환 → 게임 좌표 → 화면(toScreen). 전부 아핀이라 <image transform="matrix(…)"> 하나로 놓을 수 있다. */
function imageMatrix(im: NonNullable<MapDoc["img"]>, toScreen: (gx: number, gz: number) => { x: number; y: number }): { W: number; H: number; matrix: string } | null {
  const [t0, t1, t2, t3] = im.transform;
  const a = (im.rot * Math.PI) / 180;
  const ca = Math.cos(a), sa = Math.sin(a);
  const proj = (gx: number, gz: number) => ({ x: t0 * (gx * ca - gz * sa) + t1, y: -t2 * (gx * sa + gz * ca) + t3 });
  const p1 = proj(im.bounds[0][0], im.bounds[0][1]);
  const p2 = proj(im.bounds[1][0], im.bounds[1][1]);
  const pxmin = Math.min(p1.x, p2.x), pymin = Math.min(p1.y, p2.y);
  const W = Math.abs(p2.x - p1.x), H = Math.abs(p2.y - p1.y);
  if (!(W > 0 && H > 0) || !t0 || !t2) return null;
  const game = (u: number, w: number) => {
    const rx = (pxmin + u - t1) / t0;
    const rz = (pymin + w - t3) / -t2;
    return { gx: rx * ca + rz * sa, gz: -rx * sa + rz * ca };
  };
  const scr = (u: number, w: number) => { const g = game(u, w); return toScreen(g.gx, g.gz); };
  const s0 = scr(0, 0), sx = scr(1, 0), sy = scr(0, 1);
  return { W, H, matrix: [sx.x - s0.x, sx.y - s0.y, sy.x - s0.x, sy.y - s0.y, s0.x, s0.y].map((n) => n.toFixed(4)).join(" ") };
}

// 보스 구역 윤곽(사각형 대신 지형처럼, 구역을 모르면 아이콘만).
// 점마다 반경 BOSS_PAD 원을 두고 그 전체를 감싸는 볼록 껍질 = 점 2개면 캡슐, 여러 개면 모서리가 둥근 다각형.
// 지도 변환(toScreen)은 회전·확대·뒤집기뿐이라 게임 좌표에서 감싼 모양이 화면에서도 그대로 감싼 모양이다.
const BOSS_PAD = 14; // 윤곽 여유(m)
const BOSS_ARC = 14; // 점마다 원을 몇 조각으로 근사할지
function bossCenter(pts: [number, number][]): [number, number] {
  return [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length];
}
const bossAt = (z: BossZone): [number, number] => z.at ?? bossCenter(z.pts);
const bossShape = (z: BossZone): [number, number][] => (z.poly && z.pts.length >= 3 ? (z.round ? roundPoly(z.pts, z.round) : z.pts) : bossHull(z.pts));
/** 다각형 모서리를 반경 r(m)로 둥글게 — CSS border-radius 처럼 꼭짓점만 깎는다(변의 절반을 넘지 않게). 모서리마다 곡선을 6조각으로 근사한 점 목록 */
function roundPoly(pts: [number, number][], r: number): [number, number][] {
  const n = pts.length;
  if (n < 3 || r <= 0) return pts;
  const out: [number, number][] = [];
  for (let i = 0; i < n; i++) {
    const p = pts[i], a = pts[(i + n - 1) % n], b = pts[(i + 1) % n];
    const la = Math.hypot(a[0] - p[0], a[1] - p[1]), lb = Math.hypot(b[0] - p[0], b[1] - p[1]);
    const d = Math.min(r, la / 2, lb / 2);
    if (!(d > 0)) { out.push(p); continue; }
    const s: [number, number] = [p[0] + ((a[0] - p[0]) / la) * d, p[1] + ((a[1] - p[1]) / la) * d];
    const e: [number, number] = [p[0] + ((b[0] - p[0]) / lb) * d, p[1] + ((b[1] - p[1]) / lb) * d];
    for (let k = 0; k <= 6; k++) { const t = k / 6, u = 1 - t; out.push([u * u * s[0] + 2 * u * t * p[0] + t * t * e[0], u * u * s[1] + 2 * u * t * p[1] + t * t * e[1]]); }
  }
  return out;
}
function bossHull(pts: [number, number][]): [number, number][] {
  const ring: [number, number][] = [];
  for (const [x, z] of pts)
    for (let k = 0; k < BOSS_ARC; k++) {
      const a = (k / BOSS_ARC) * Math.PI * 2;
      ring.push([x + Math.cos(a) * BOSS_PAD, z + Math.sin(a) * BOSS_PAD]);
    }
  // 모노톤 체인 볼록 껍질
  ring.sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const cross = (o: [number, number], a: [number, number], b: [number, number]) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower: [number, number][] = [], upper: [number, number][] = [];
  for (const p of ring) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop();
    lower.push(p);
  }
  for (let i = ring.length - 1; i >= 0; i--) {
    const p = ring[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop();
    upper.push(p);
  }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}
function bossText(z: NonNullable<MapDoc["bosses"]>[number], max = 9): string {
  return z.bosses.slice(0, max).map((b) => `${b.name} ${Math.round(b.chance * 100)}%`).join(", ");
}
// 이름표·팝업 문구: "구역 · 보스 n%" — 구역 이름이 없으면(내부 코드) 보스만, 맵 전역이면 '(맵 전역)' 덧붙임
// 광신도 표식: 뾰족한 두건(로브 후드)을 뒤집어쓴 머리 — 얼굴은 어둡고 눈 두 점
// 천 테두리는 얇게, 끝은 뾰족하게 한쪽으로, 아래는 어깨로 흘러내리게.
// HOOD_PATH = 두건 천, HOOD_FACE = 두건 안 그림자(얼굴), HOOD_NECK = 앞섶 트임
const HOOD_PATH = "M1.2 -9.4 C3.4 -7.2 4.9 -4 4.8 -0.8 C4.7 1.2 4.2 2.6 3.6 3.6 C5.6 4.6 7.2 6 7.8 8 L-7.8 8 C-7.2 6 -5.6 4.6 -3.6 3.6 C-4.2 2.6 -4.7 1.2 -4.8 -0.8 C-4.9 -4.4 -2.6 -7.6 1.2 -9.4 Z";
const HOOD_FACE = "M0.4 -7.6 C2.6 -5.6 3.9 -3 3.8 -0.6 C3.7 2 2.2 4.2 0 5.2 C-2.2 4.2 -3.7 2 -3.8 -0.6 C-3.9 -3.4 -2.2 -6 0.4 -7.6 Z";
const HOOD_NECK = "M0 5.2 L-1.5 8 L1.5 8 Z";
const CULT_COLOR = "#a97cf0";
function bossLabel(z: NonNullable<MapDoc["bosses"]>[number], t: Strings, max = 9): string {
  const body = `${z.name ? z.name + " · " : ""}${bossText(z, max)}`;
  const tail = [z.anywhere ? t.radarBossAnywhere : "", z.note === "night" ? t.radarNightOnly : z.note === "lv21" ? t.radarLv21Only : ""].filter(Boolean).join(" · ");
  return tail ? `${body} (${tail})` : body;
}

function hazardPt(h: MapDoc["hazards"][number]): Pt | null {
  if (h.p) return h.p;
  if (h.outline.length) {
    const x = h.outline.reduce((a, q) => a + q[0], 0) / h.outline.length;
    const z = h.outline.reduce((a, q) => a + q[1], 0) / h.outline.length;
    return [x, 0, z];
  }
  return null;
}

const CLOCK_MAX_SEC = 3 * 3600;
const clockStatMemo: { end: number | null } = { end: null };

/** 레이드 시계 — 남은 시간을 1초마다 줄여 그린다(이 부품만 다시 그림). exact=false 는 어림('~' 표시) */
function RaidClock({ end, exact, max, t }: { end: number; exact: boolean; max: number; t: Strings }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const iv = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(iv);
  }, []);
  const left = Math.floor(end - now);
  if (left <= 0 || left > max) return null;
  const txt = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  return (
    <span className={`radar-raidclock${left <= 600 ? " low" : ""}`} title={exact ? t.radarRaidClockHint : t.radarRaidLeftHint} data-tool="raid-clock">{/* 남은 시간이 10분 아래면 빨강 */}
      ⏱ {exact ? "" : "~"}{txt}
    </span>
  );
}

const btrSyncStat = { key: "" }; // 신호 맞춤 하루 요약(bsy) — 레이드마다 한 번

/** BTR 예상 위치 — 노선마다(같은 자리는 묶음) 지금 있을 자리. 1초마다 이 층만 다시 그린다.
 * 게임 로그 출발 신호(deps, epoch 초)가 있으면 노선 시간표를 맞추고(안 맞는 노선은 뺌), 오차만큼 앞뒤 길을 흐리게 그린다 */
function BtrGuessLayer({ m, end, total, deps, toScreen, t, mini, onPick }: { m: BtrModel; end: number; total: number; deps?: number[]; toScreen: (x: number, z: number) => { x: number; y: number }; t: Strings; mini: boolean; onPick: (name: string, x: number, z: number) => void }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const iv = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(iv);
  }, []);
  const depKey = (deps ?? []).join(",");
  const sync = useMemo(() => {
    // 신호 = 출발 직전(warn 초 앞) → 출발 시각(레이드 시작 뒤 초)
    const el = (deps ?? []).map((d) => total - (end - d) + m.warn).filter((e) => e > 0 && e <= total + 5);
    return syncRoutes(m, el);
  }, [m, end, total, depKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (sync && btrSyncStat.key !== String(end)) {
      btrSyncStat.key = String(end);
      stat("bsy"); // 하루 요약: BTR 예상을 출발 신호로 맞춘 판
    }
  }, [sync, end]);
  const elapsed = total - (end - now);
  if (elapsed < 0 || elapsed > total + 5) return null;
  const nm = (k?: string) => (k && m.stops[k]?.name) || t.radarBtrEdge;
  const nSig = (deps ?? []).length;
  // 범위 길 — 노선마다 오차(최대 4분)만큼 앞뒤로 있을 수 있는 자리
  const ranges = m.routes.map((r, i) => {
    if (sync && sync[i] === false) return null;
    const sy = sync ? (sync[i] as BtrSync) : null;
    const g = guessRoute(m, r, elapsed, sy);
    if (!g || g.state === "wait" || g.err < 8) return null;
    const pts = btrRange(m, r, elapsed, Math.min(240, g.err), sy).map(([x, z]) => toScreen(x, z));
    return pts.length > 1 ? pts : null;
  });
  return (
    <g className="radar-btrguess">
      {ranges.map((pts, i) =>
        pts ? (
          <g key={`rg${i}`} className="radar-btrguess-range" pointerEvents="none">
            <polyline points={pts.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" stroke="#ff7043" strokeOpacity={0.45} strokeWidth={mini ? 2 : 3} strokeDasharray="5 4" strokeLinecap="round" />
            <circle cx={pts[0].x} cy={pts[0].y} r={mini ? 2.5 : 3.5} fill="none" stroke="#ff7043" strokeOpacity={0.6} strokeWidth={1.2} />
            <circle cx={pts[pts.length - 1].x} cy={pts[pts.length - 1].y} r={mini ? 2.5 : 3.5} fill="none" stroke="#ff7043" strokeOpacity={0.6} strokeWidth={1.2} />
          </g>
        ) : null,
      )}
      {btrGuesses(m, elapsed, 12, sync).map((g) => {
        const s = toScreen(g.x, g.z);
        const rt = g.routes.join("·"); // '예상1' 식 — BTR 은 판마다 1대, 노선 1~4 중 무엇인지 몰라 후보 자리마다 번호(같은 자리 = 예상1·2·4)
        const base = g.state === "stop" ? t.radarBtrGuessStop.replace("{stop}", nm(g.at)) : g.state === "drive" ? t.radarBtrGuessDrive.replace("{from}", nm(g.from)).replace("{to}", nm(g.to)) : t.radarBtrGuessWait;
        const text = base.replace("{r}", rt).replace("{t}", mmss(g.next)) + t.radarBtrGuessErr.replace("{t}", mmss(g.err)) + (sync ? t.radarBtrGuessSynced.replace("{n}", String(nSig)) : "") + (m.chance < 100 ? t.radarBtrGuessChance.replace("{p}", String(m.chance)) : "");
        const wait = g.state === "wait";
        return (
          <g key={g.routes.join("-")} className={`radar-btrguess-mk ${g.state}`} data-routes={g.routes.join(",")} onClick={() => onPick(text, g.x, g.z)}>
            <title>{text}</title>
            <circle cx={s.x} cy={s.y} r={11} fill="transparent" />
            <rect x={s.x - 11} y={s.y - 6} width={22} height={12} rx={3} fill={wait ? "rgba(255,112,67,0.45)" : "#ff7043"} stroke="#000" strokeWidth={0.9} strokeDasharray={wait ? "2 2" : undefined} />
            <text x={s.x} y={s.y + 2.8} textAnchor="middle" fontSize={7.5} fontWeight={800} fill="#fff">BTR</text>
            {/* 오른쪽에 두면 BTR 정류장 이름표(같은 자리 오른쪽)와 겹친다 → 표식 바로 위 가운데 */}
            {!mini && <text x={s.x} y={s.y - 9} textAnchor="middle" className="radar-maplabel radar-btrguess-lbl">{t.radarBtrGuessTag}{g.routes.join("·")}{wait ? ` ${mmss(g.next)}` : ""}</text>}
          </g>
        );
      })}
    </g>
  );
}

let focusPinDone = 0; // 처리한 '목록 열쇠로 맞추기' 번호(창마다)

export function RadarMap({ focusPin, data, lang, t, showScav, onToggleScav, layers, onToggleLayer, hiddenQuests, size, fixed, highlightKey, keySpawns, pinnedSpawns, isQuestPinned, onToggleQuestPin, bigMe, mini, mapAlpha = 1, friends, onSize, sizeRange, width, onWidth, widthRange, onSizeReset, extraTools, previewTarget, questBtns }: Props) {
  const ts = useMapTextScale(); // 지도 글자 배율(1 = 100%)
  // 친구 경과 시간·반짝임·흐림 — 그릴 때마다 지금 시각으로 계산하고, 친구가 있으면 1초마다 다시 그린다
  // (시각을 상태로 들고 있으면 처음 그린 시각에 멈춘 채 시작해 경과 시간이 짧게 나온다)
  const [, setTick] = useState(0);
  const hasFriends = !!friends?.length;
  useEffect(() => {
    if (!hasFriends) return;
    const iv = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(iv);
  }, [hasFriends]);
  const nowMs = Date.now();
  const slug = data.map?.id ?? null;
  const { doc, err } = useMapDoc(slug, lang, data.quest_mode ?? data.setting_mode ?? "regular");
  const [showImg, setShowImg] = useState<boolean>(() => localStorage.getItem(IMG_KEY) !== "0");
  const [lootG, setLootG] = useState<Record<string, boolean>>(() => ({ ...LOOT_DEFAULT, ...loadJson(LOOT_KEY, LOOT_DEFAULT) })); // 새로 생긴 묶음은 기본값으로
  const [lootK, setLootK] = useState<Record<string, boolean>>(() => loadJson(LOOT_KIND_KEY, {} as Record<string, boolean>)); // 끈 종류만 false
  const [lootOpen, setLootOpen] = useState<string | null>(null); // 종류 칩을 펼친 묶음(한 번에 하나)
  // '알짜 상자만'(💰) 칩은 없다 — 고른 종류가 우리 자료로 잰 게 아니라서
  const lootShow = (x: LootRow): boolean => !!lootG[x[3]] && !(x[4] && lootK[x[4]] === false);
  // 이 맵의 묶음별 종류와 개수(많은 순) — 종류 칩·묶음 칩의 '보이는 수/전체'
  const lootKinds = useMemo(() => {
    const m: Record<string, Record<string, number>> = {};
    for (const x of doc?.loot ?? []) if (x[4]) (m[x[3]] ??= {})[x[4]] = ((m[x[3]] ?? {})[x[4]] ?? 0) + 1;
    return Object.fromEntries(Object.entries(m).map(([g, c]) => [g, Object.entries(c).sort((a, b) => b[1] - a[1])])) as Record<string, [string, number][]>;
  }, [doc]);
  const lootLabel = (kind: string | undefined, g: string) => lootKindName(kind, kind ? doc?.loot_names?.[kind] : undefined, lang, lootName(g, t));
  // 루팅 계획: 이 PC 에만 저장. planId = 지금 띄운 계획, planDone = 이번 레이드에 지난 지점
  const [plans, setPlans] = useState<LootPlan[]>(loadPlans);
  const [planOpen, setPlanOpen] = useState(false);
  const [prepOpen, setPrepOpen] = useState(false);
  // 내 라벨: 🏷 를 켜고 지도를 누르면 그 자리에 이름을 단다. 이 PC 에만 저장
  const [myLabels, setMyLabels] = useState<Record<string, MyLabel[]>>(() => (LABEL_ON ? loadJson<Record<string, MyLabel[]>>(MY_LABELS_KEY, {}) : {}));
  const [labelMode, setLabelMode] = useState(false);
  const [sizeEdit, setSizeEdit] = useState(false); // 지도 크기 손잡이를 띄운 중
  // 손잡이 끌기: 시작 위치·크기를 기억하고, 움직이는 동안 화면 그리기마다 한 번만 적용한다
  const resizeRef = useRef<{ edge: "r" | "b" | "rb"; x: number; y: number; w: number; h: number; raf: number; nx: number; ny: number } | null>(null);
  const [shownW, setShownW] = useState<number | null>(null); // 숫자 표시용(실제 지도 칸 폭)
  const clamp = (v: number, r?: [number, number]) => (r ? Math.round(Math.max(r[0], Math.min(Math.max(r[0], r[1]), v))) : Math.round(v));
  const onHandleDown = (edge: "r" | "b" | "rb") => (e: React.PointerEvent) => {
    e.stopPropagation();
    e.preventDefault();
    const box = wrapRef.current?.getBoundingClientRect();
    if (!box) return;
    resizeRef.current = { edge, x: e.clientX, y: e.clientY, w: box.width, h: box.height, raf: 0, nx: e.clientX, ny: e.clientY };
    (e.target as Element).setPointerCapture?.(e.pointerId);
  };
  const onHandleMove = (e: React.PointerEvent) => {
    const r = resizeRef.current;
    if (!r) return;
    e.stopPropagation();
    r.nx = e.clientX;
    r.ny = e.clientY;
    if (r.raf) return;
    r.raf = requestAnimationFrame(() => {
      const cur = resizeRef.current;
      if (!cur) return;
      cur.raf = 0;
      if (cur.edge !== "b" && onWidth) {
        const w = clamp(cur.w + (cur.nx - cur.x), widthRange);
        onWidth(w);
        setShownW(w);
      }
      if (cur.edge !== "r" && onSize) onSize(clamp(cur.h + (cur.ny - cur.y), sizeRange));
    });
  };
  const onHandleUp = (e: React.PointerEvent) => {
    const r = resizeRef.current;
    if (!r) return;
    e.stopPropagation();
    if (r.raf) cancelAnimationFrame(r.raf);
    resizeRef.current = null;
    setShownW(null);
  };
  const [labelDraft, setLabelDraft] = useState<{ p: [number, number]; text: string } | null>(null);
  const saveLabels = (n: Record<string, MyLabel[]>) => {
    setMyLabels(n);
    try {
      localStorage.setItem(MY_LABELS_KEY, JSON.stringify(n));
    } catch {
      /* 저장 실패는 무시 */
    }
  };
  const [myKeys, setMyKeys] = useState<string[]>(() => {
    try {
      const v = JSON.parse(localStorage.getItem(MY_KEYS_KEY) || "[]");
      return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
    } catch {
      return [];
    }
  });
  const [myKeysOnly, setMyKeysOnly] = useState(false);
  const [questKeys, setQuestKeys] = useState<string[]>(() => strList(QUEST_KEYS_KEY));
  // '끔' 기록을 게임 모드별로(항목 'pve:<id>' — 접두어 없는 옛 항목은 지금 모드로 본다). 모드를 안 나누면 PVP 에서 끈 열쇠가
  // PVE 한 판 뒤(그 모드 목록에 없어 지워짐) PVP 로 돌아올 때 다시 자동으로 켜진다. 저장 키는 그대로라 창 동기화·백업은 같다
  const qMode = data.quest_mode ?? data.setting_mode ?? "regular";
  const [offAll, setOffAll] = useState<string[]>(() => strList(MY_KEYS_OFF_KEY));
  const offModeOf = (e: string) => (e.includes(":") ? e.slice(0, e.indexOf(":")) : qMode);
  const offIdOf = (e: string) => (e.includes(":") ? e.slice(e.indexOf(":") + 1) : e);
  const myKeysOff = useMemo(() => offAll.filter((e) => offModeOf(e) === qMode).map(offIdOf), [offAll, qMode]); // eslint-disable-line react-hooks/exhaustive-deps
  const setMyKeysOff = (ids: string[]) => {
    const n = [...offAll.filter((e) => offModeOf(e) !== qMode), ...ids.map((id) => `${qMode}:${id}`)];
    saveList(MY_KEYS_OFF_KEY, n);
    setOffAll(n);
  };
  const saveList = (key: string, v: string[]) => {
    try {
      localStorage.setItem(key, JSON.stringify(v));
    } catch {
      /* 저장 실패는 무시 */
    }
  };
  // 엔진이 진행 중 퀘스트 열쇠를 보내면(레이드 중·로딩) 그 목록으로 바꾸고, 목록에서 빠진(퀘스트가 끝난) 열쇠의 '끔' 기록은 지운다
  const qkKey = data.quest_keys ? data.quest_keys.join(",") : null;
  useEffect(() => {
    if (qkKey == null) return;
    const next = qkKey ? qkKey.split(",") : [];
    setQuestKeys((o) => (o.join(",") === qkKey ? o : (saveList(QUEST_KEYS_KEY, next), next)));
    setOffAll((o) => {
      // 지금 모드의 '끔' 기록 중 목록에서 빠진(퀘스트가 끝난) 것만 지운다 — 다른 모드 기록은 그대로
      const kept = o.filter((e) => offModeOf(e) !== qMode || next.includes(offIdOf(e)));
      if (kept.length === o.length) return o;
      saveList(MY_KEYS_OFF_KEY, kept);
      return kept;
    });
  }, [qkKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const ownKeys = useMemo(() => new Set([...myKeys, ...questKeys.filter((k) => !myKeysOff.includes(k))]), [myKeys, questKeys, myKeysOff]);
  const isAutoKey = (id: string) => questKeys.includes(id) && !myKeys.includes(id);
  const toggleMyKey = (id: string) => {
    const auto = questKeys.includes(id);
    if (ownKeys.has(id)) {
      // 끄기 — 손으로 고른 것은 목록에서 빼고, 퀘스트로 자동 표시된 것은 '끔'으로 기억(퀘스트가 끝나면 기록도 사라짐)
      if (myKeys.includes(id)) {
        const n = myKeys.filter((x) => x !== id);
        saveList(MY_KEYS_KEY, n);
        setMyKeys(n);
      }
      if (auto && !myKeysOff.includes(id)) {
        setMyKeysOff([...myKeysOff, id]);
        stat("mko"); // 퀘스트로 자동 표시된 열쇠를 손으로 끔
      }
    } else if (auto && myKeysOff.includes(id)) {
      // 끈 퀘스트 열쇠를 다시 켬 — 자동으로 되돌린다(퀘스트가 끝나면 저절로 해제)
      setMyKeysOff(myKeysOff.filter((x) => x !== id));
    } else {
      const n = [...myKeys, id];
      saveList(MY_KEYS_KEY, n);
      setMyKeys(n);
    }
    stat("mky");
  };
  const [planId, setPlanIdState] = useState<string | null>(() => localStorage.getItem(PLAN_SEL_KEY) || null);
  const setPlanId = (id: string | null) => {
    if (id !== planId) setPlanDone(new Set()); // 다른 계획으로 바꾸면 '지남' 표시를 비운다 — 순번만 기억하므로 새 계획의 같은 순번이 지난 것으로 보인다
    setPlanIdState(id);
    try {
      localStorage.setItem(PLAN_SEL_KEY, id ?? "");
    } catch {
      /* 저장 실패는 무시 */
    }
  };
  const [planDone, setPlanDone] = useState<Set<number>>(() => new Set());
  const planAutoRef = useRef<string>("");
  const upPlans = (fn: (o: LootPlan[]) => LootPlan[]) =>
    setPlans((o) => {
      const n = fn(o);
      savePlans(n);
      return n;
    });
  // '아이템' 한 번에 켜고 끄기 — 끌 때 켜져 있던 묶음을 기억해 두고 다시 켤 때 그대로(기억이 없으면 전부)
  const lootPrevRef = useRef<Record<string, boolean> | null>(null);
  const toggleAllLoot = () =>
    setLootG((o) => {
      const anyOn = LOOT_ORDER.some((g) => o[g]);
      let n: Record<string, boolean>;
      if (anyOn) {
        lootPrevRef.current = o;
        n = Object.fromEntries(LOOT_ORDER.map((g) => [g, false]));
      } else {
        const prev = lootPrevRef.current;
        n = prev && LOOT_ORDER.some((g) => prev[g]) ? prev : Object.fromEntries(LOOT_ORDER.map((g) => [g, true]));
      }
      try {
        localStorage.setItem(LOOT_KEY, JSON.stringify(n));
      } catch {
        /* 저장 실패는 무시 */
      }
      return n;
    });
  const toggleLoot = (g: string) =>
    setLootG((o) => {
      const n = { ...o, [g]: !o[g] };
      try {
        localStorage.setItem(LOOT_KEY, JSON.stringify(n));
      } catch {
        /* 저장 실패는 무시 */
      }
      return n;
    });
  const saveLootK = (n: Record<string, boolean>) => {
    try {
      localStorage.setItem(LOOT_KIND_KEY, JSON.stringify(n));
    } catch {
      /* 저장 실패는 무시 */
    }
    return n;
  };
  // 묶음을 켤 때 이 맵에 있는 그 묶음 종류가 전부 꺼져 있으면 종류도 다시 다 켠다(켰는데 아무것도 안 보이는 일 없게)
  const toggleLootGroup = (g: string, kinds: string[]) => {
    if (!lootG[g] && kinds.length && kinds.every((k) => lootK[k] === false))
      setLootK((o) => saveLootK(Object.fromEntries(Object.entries(o).filter(([k]) => !kinds.includes(k)))));
    toggleLoot(g);
  };
  // 종류 칩: 묶음이 꺼져 있으면 묶음을 켜고 그 종류를 켠다. 켜져 있으면 그 종류만 켜고 끈다.
  // 마지막 남은 종류를 끄면 묶음도 끈다(묶음 칩이 '켜짐'인데 지도엔 아무것도 없는 상태를 만들지 않게)
  const toggleLootKind = (g: string, k: string, kinds: string[]) => {
    if (!lootG[g]) {
      setLootK((o) => { const n = { ...o }; delete n[k]; return saveLootK(n); });
      toggleLoot(g);
      return;
    }
    const off = lootK[k] !== false;
    setLootK((o) => { const n = { ...o }; if (off) n[k] = false; else delete n[k]; return saveLootK(n); });
    if (off && kinds.every((x) => x === k || lootK[x] === false)) toggleLoot(g);
  };
  const [myExitsOnly, setMyExitsOnly] = useState<boolean>(() => {
    try {
      return localStorage.getItem("tarkov.radar.myExitsOnly") !== "0";
    } catch {
      return true;
    }
  });
  const toggleMyExits = () =>
    setMyExitsOnly((v) => {
      try {
        localStorage.setItem("tarkov.radar.myExitsOnly", v ? "0" : "1");
      } catch {}
      return !v;
    });
  // 한 번 끈 칩이 저장돼 있으면(tarkov.radar.myExitsOnly=0)
  // 그 뒤 모든 레이드에서 읽은 목록이 걸러지지 않는다. 탈출구 목록을 찍는 것 자체가 '내 탈출구만 보기' 요청이므로, 목록을 새로 읽을 때마다
  // (레이드·목록이 바뀔 때) 칩을 켠다. 그 뒤 같은 목록에서 직접 끈 것은 그대로 둔다.
  const exitsKey = data.my_exits && data.my_exits.length ? `${data.raid_ts ?? ""}|${data.my_exits.join("|")}` : "";
  useEffect(() => {
    if (!exitsKey || exitsAppliedFor === exitsKey) return;
    exitsAppliedFor = exitsKey;
    setMyExitsOnly(true);
    try {
      localStorage.setItem("tarkov.radar.myExitsOnly", "1");
    } catch {}
  }, [exitsKey]);
  // "auto" | "base" | 층 그룹 id. 조회(F2) 뒤 지도를 다시 열면 패널이 새로 만들어지므로 맵별 선택을 모듈 메모리에 둔다(앱 켜 있는 동안)
  const [floor, setFloorState] = useState<string>(() => floorFor(slug, data.raid_ts));
  const setFloor = (f: string) => {
    setFloorState(f);
    if (slug) floorMemo[slug] = { f, raid: data.raid_ts ?? null };
  };
  useEffect(() => {
    setFloorState(floorFor(slug, data.raid_ts)); // 새 레이드 — 손으로 고른 층은 풀고 자동
  }, [data.raid_ts]); // eslint-disable-line react-hooks/exhaustive-deps
  // 층 칩을 마우스로 바꾼 횟수(하루 요약 mfc, '자동'↔손 선택 포함·이미 켜진 칩 다시 누름은 안 셈) — 단축키 mfk 와 비교 기준(사용 통계)
  const pickFloorChip = (f: string) => {
    if (f !== floor) {
      stat("mfc");
      // 단축키가 없는 채 한 레이드에 3번 넘게 바꾸면 층 단축키를 한 번 안내
      const rk = `${slug ?? ""}|${data.raid_ts ?? ""}`;
      if (floorHintMemo.key !== rk) floorHintMemo.key = rk, floorHintMemo.n = 0;
      floorHintMemo.n++;
      try {
        if (floorHintMemo.n > 3 && !localStorage.getItem("tarkov.floorHotkey") && localStorage.getItem(FLOOR_HINT_KEY) !== "1") {
          localStorage.setItem(FLOOR_HINT_KEY, "1");
          setFloorHint(true);
          stat("mfh");
        }
      } catch {}
    }
    setFloor(f);
  };
  const [floorHint, setFloorHint] = useState(false);
  const toggleImg = () => {
    setShowImg((v) => {
      try {
        localStorage.setItem(IMG_KEY, v ? "0" : "1");
      } catch {}
      return !v;
    });
  };
  // 기본 회전 = tarkov.dev 지도 그림 방향(coordinateRotation, /radar 의 map.rot) — 사용자가 ↻로 돌린 값이 있으면 그걸로
  const defRot = data.map?.rot ?? 0;
  const [rot, setRot] = useState<number>(() => loadMapRot(slug, defRot));
  const [span, setSpan] = useState<number>(() => loadSpanFor(slug, !!mini)[0]);
  const spanSlugRef = useRef(slug); // 휠 처리(한 번만 등록)가 지금 맵·화면을 알게
  spanSlugRef.current = slug;
  const wrapRef = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState({ w: 300, h: size });
  // 보기: null = 내 위치 중심(기억한 배율) · 값 = 끌거나 '전체'로 옮긴 중심과 축척(px/m)
  const [view, setView] = useState<{ cx: number; cz: number; s: number } | null>(null);
  // en = 탈출구의 게임 표기(영어) — 표시 이름이 한국어로 바뀐 것만(게임 한국어판은 탈출구 이름을 영어로 보여 줌)
  type MapSelection = { name: string; en?: string; p: Pt; keyId?: string; labelIdx?: number; sw?: SwitchStep[]; rules?: ExRules; questId?: string };
  const [sel, setSel] = useState<MapSelection | null>(null);
  const [hoverQuestId, setHoverQuestId] = useState<string | null>(null);
  const dragRef = useRef<{ x: number; y: number; cx: number; cz: number; moved: boolean } | null>(null);
  const movedRef = useRef(false); // 끌고 난 뒤 따라오는 click 은 선택으로 치지 않는다
  const [dragging, setDragging] = useState(false);
  // 화면 잠금: 퀘스트 목표 쪽을 보다가 스크린샷을 찍어도 화면이 내 위치로 튀지 않게
  const [hold, setHold] = useState<boolean>(() => localStorage.getItem(HOLD_KEY) === "1");
  const holdRef = useRef(hold);
  holdRef.current = hold;
  // 다른 창(미니맵 창 ↔ 본 창)에서 바꾼 지도 설정을 바로 따른다. 화면 잠금·확대 배율은 창마다 따로 쓰는 보기라 맞추지 않는다.
  useStorageSync({
    [IMG_KEY]: () => setShowImg(localStorage.getItem(IMG_KEY) !== "0"),
    [LOOT_KEY]: () => setLootG({ ...LOOT_DEFAULT, ...loadJson(LOOT_KEY, LOOT_DEFAULT) }),
    [LOOT_KIND_KEY]: () => setLootK(loadJson(LOOT_KIND_KEY, {} as Record<string, boolean>)), // 상자 종류 칩
    [PLAN_KEY]: () => setPlans(loadPlans()),
    [PLAN_SEL_KEY]: () => {
      const id = localStorage.getItem(PLAN_SEL_KEY) || null;
      if (id !== planId) setPlanDone(new Set());
      setPlanIdState(id);
    },
    [MY_LABELS_KEY]: () => {
      if (LABEL_ON) setMyLabels(loadJson<Record<string, MyLabel[]>>(MY_LABELS_KEY, {}));
    },
    [MY_KEYS_KEY]: () => {
      try {
        const v = JSON.parse(localStorage.getItem(MY_KEYS_KEY) || "[]");
        setMyKeys(Array.isArray(v) ? v.filter((x) => typeof x === "string") : []);
      } catch {}
    },
    [MY_KEYS_OFF_KEY]: () => setOffAll(strList(MY_KEYS_OFF_KEY)), // 다른 창(미니맵·나란히)과 맞춤
    [QUEST_KEYS_KEY]: () => setQuestKeys(strList(QUEST_KEYS_KEY)),
    [ROT_KEY]: () => setRot(loadMapRot(slug, defRot)),
    "tarkov.radar.myExitsOnly": () => setMyExitsOnly(localStorage.getItem("tarkov.radar.myExitsOnly") !== "0"), // '내 탈출구만' 칩도 다른 창과 맞춤
  });
  const toggleHold = () =>
    setHold((h) => {
      try {
        localStorage.setItem(HOLD_KEY, h ? "0" : "1");
      } catch {}
      return !h;
    });
  // 직전에 보이던 화면(맵 id 와 함께). 새 스크린샷 효과보다 늦게 갱신돼야 '바뀌기 전' 화면이 남는다 — 아래 v 계산 뒤 효과에서 갱신
  const lastVRef = useRef<{ slug: string | null; v: { cx: number; cz: number; s: number } | null } | null>(null);

  // 맵이 바뀌면 회전·보기 초기화
  useEffect(() => {
    setRot(loadMapRot(slug, defRot));
    setView(null);
    setSel(null);
    setHoverQuestId(null);
    setFloorState(floorFor(slug, data.raid_ts));
    const [sp, saved] = loadSpanFor(slug, !!mini);
    setSpan(sp);
    if (saved) stat("mzr"); // 하루 요약: 그 맵에 기억한 배율로 지도를 시작
  }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps

  const me = data.shot;
  const myY = me?.y ?? 0;
  const plan = PLAN_ON ? plans.find((p) => p.id === planId && p.map === slug) ?? null : null;
  const hereGroup = me && data.map_source === "log" ? nearestGroup(doc?.spawn_groups, me.x, me.z) : null;
  // 레이드가 바뀌면 지난 지점을 비우고, 그 레이드의 첫 위치가 스폰 무리 근처면 거기 붙여 둔 계획을 띄운다
  const raidKey = `${slug ?? ""}|${data.raid_ts ?? ""}`;
  if (trailMemo.key !== raidKey) {
    trailMemo.key = raidKey;
    trailMemo.pts = [];
  }
  if (me && data.map_source === "log") {
    const last = trailMemo.pts[trailMemo.pts.length - 1];
    if (!last || Math.hypot(last[0] - me.x, last[1] - me.z) >= TRAIL_MIN_M) trailMemo.pts.push([me.x, me.z]);
  }
  // 남은 레이드 시간(초). 게임 output 로그의 레이드 타이머 끝 시각(data.raid_clock — 스캐브 중간 투입도 맞다)이 있으면 그것,
  // 없으면 예전 어림(PMC 는 처음부터 들어가므로 '맵 로딩 시각 + 맵 레이드 길이', 스캐브는 null → 계획 패널에서 직접 입력)
  const clockExact = data.raid_clock?.end != null;
  // 어림은 레이드가 끝난(out) 뒤엔 쓰지 않는다 — 탈출 뒤 은신처에서 시계·BTR 예상 표식이 계속 돌지 않게
  const clockEnd = clockExact
    ? data.raid_clock!.end
    : data.raid_side === "pmc" && data.raid_ts && doc?.raid_min && data.raid?.state !== "out"
      ? data.raid_ts + doc.raid_min * 60
      : null;
  const clockMax = clockExact ? CLOCK_MAX_SEC : (doc?.raid_min ?? 0) * 60;
  const raidLeftSec = clockEnd != null ? Math.round(clockEnd - Date.now() / 1000) : null;
  const raidLeft = raidLeftSec != null && raidLeftSec > 0 && raidLeftSec <= clockMax ? raidLeftSec : null;
  useEffect(() => {
    // 통계: 로그 레이드 시계가 뜬 레이드 수(끝 시각마다 한 번 — 지도를 다시 열어도 같은 레이드는 안 셈)
    const e = data.raid_clock?.end;
    if (e == null || clockStatMemo.end === e) return;
    clockStatMemo.end = e;
    stat("rck");
  }, [data.raid_clock?.end]);
  useEffect(() => {
    setPlanDone(new Set());
  }, [raidKey]);
  useEffect(() => {
    if (!me || data.map_source !== "log" || !doc?.spawn_groups || planAutoRef.current === raidKey) return;
    planAutoRef.current = raidKey; // 레이드마다 한 번만(첫 위치 기준)
    const g = nearestGroup(doc.spawn_groups, me.x, me.z);
    const hit = g && plans.find((p) => p.map === slug && p.spawn === g.id);
    if (hit) {
      stat("plz"); // 스폰 자리로 계획이 자동으로 뜸
      setPlanId(hit.id);
    }
  }, [me?.id, doc, raidKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!me || !plan) return;
    const hit = plan.stops.map((s, i) => (Math.hypot(s.p[0] - me.x, s.p[2] - me.z) <= PLAN_REACH_M ? i : -1)).filter((i) => i >= 0 && !planDone.has(i));
    if (hit.length) setPlanDone((o) => new Set([...o, ...hit]));
  }, [me?.id, plan]); // eslint-disable-line react-hooks/exhaustive-deps
  const addStop = (p: Pt, name: string) => {
    if (!slug) return;
    stat("pla");
    if (plan) upPlans((o) => o.map((x) => (x.id === plan.id ? { ...x, stops: [...x.stops, { p, name }] } : x)));
    else {
      const np: LootPlan = { id: newPlanId(), map: slug, name: "", spawn: null, stops: [{ p, name }] };
      upPlans((o) => [...o, np]);
      setPlanId(np.id);
    }
  };
  const heading = me?.heading ?? null;

  // 새 스크린샷(위치가 바뀜) → 미니맵답게 내 위치로 돌아온다. 확대 배율(span)은 그대로.
  // 화면 잠금이면 보던 화면을 그대로 둔다 — 내 위치를 따라가던 중(view=null)이어도 바뀌기 전 화면에 고정. 맵이 바뀐 경우는 예외(옛 맵 좌표라 의미 없음)
  useEffect(() => {
    if (!holdRef.current) {
      setView(null);
      return;
    }
    const last = lastVRef.current;
    setView((cur) => cur ?? (last && last.slug === slug ? last.v : null));
  }, [me?.x, me?.z]); // eslint-disable-line react-hooks/exhaustive-deps

  // 열쇠 나오는 곳이 새로 들어오면 그 자리들이 다 보이게 맞춘다 — 직접 고른 때만(사이트 요청·'지도에서 보기', fit).
  // F2·기록 조회는 점만 찍는다: 다른 맵 문을 여는 열쇠도 이 맵 바닥에 나올 수 있어 화면을 맞추면 지도가 엉뚱한 곳으로 간다
  // 직접 고른 맵(레이드 밖에서 다른 맵을 보는 중)이면 내 위치는 다른 맵 좌표라 빼고, 로그로 감지한 맵이면 내 위치도 함께 보이게
  const ksSig = keySpawns && keySpawns.map === slug ? keySpawns.pts.map((p) => `${p[0]},${p[2]}`).join(";") : "";
  useEffect(() => {
    if (!ksSig || !keySpawns?.fit) return;
    const pts = keySpawns.pts.map((p) => [p[0], p[2]]);
    if (me && data.map_source !== "manual") pts.push([me.x, me.z]);
    const xs = pts.map((p) => p[0]);
    const zs = pts.map((p) => p[1]);
    const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
    const spanM = Math.max(x1 - x0, z1 - z0, 80) * 1.35;
    setView({ cx: (x0 + x1) / 2, cz: (z0 + z1) / 2, s: Math.min(box.w, box.h) / spanM });
  }, [ksSig]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const read = () => setBox({ w: el.clientWidth || 300, h: el.clientHeight || size });
    const ro = new ResizeObserver(read);
    ro.observe(el);
    read();
    return () => ro.disconnect();
  }, [size]);

  // 기본 보기: 내 위치 중심, 짧은 변이 span m. 내 위치를 모르면(레이드 로딩 중·첫 스크린샷 전) 맵 전체
  const baseView = useMemo(() => {
    if (!me) return fitViewOf(doc, showImg, box);
    return { cx: me.x, cz: me.z, s: Math.min(box.w, box.h) / span };
  }, [me?.x, me?.z, box.w, box.h, span, doc, showImg]); // eslint-disable-line react-hooks/exhaustive-deps
  const v = view ?? baseView;
  useEffect(() => {
    lastVRef.current = { slug, v };
  });

  // 실제 회전(세계를 반시계로 eff 만큼): 고정이면 맵별 90° 값, 아니면 바라보는 쪽이 위.
  // toScreen 은 방위 β 인 대상을 화면 각 β − eff(위에서 시계 방향)에 놓으므로, 바라보는 쪽(β = heading)이 위(0)가 되려면 eff = heading.
  // 내 화살표도 같은 식으로 heading − eff. (전엔 −heading / heading + eff 로 써서 바라보는 쪽 위 모드가 거울상, 90°·270° 회전에서 화살표가 반대였다)
  const headingUp = !fixed && heading != null;
  const eff = headingUp ? heading! : rot;
  const effRef = useRef(eff);
  effRef.current = eff;

  // 게임 좌표 → 화면. 회전은 중심 기준으로 먼저 돌린다.
  const toScreen = (gx: number, gz: number) => {
    if (!v) return { x: 0, y: 0 };
    const dx = gx - v.cx;
    const dz = gz - v.cz;
    const a = (eff * Math.PI) / 180;
    const rx = dx * Math.cos(a) - dz * Math.sin(a);
    const rz = dx * Math.sin(a) + dz * Math.cos(a);
    return { x: box.w / 2 + rx * v.s, y: box.h / 2 - rz * v.s };
  };

  const fit = () => {
    const f = fitViewOf(doc, showImg, box);
    if (f) setView(f);
  };
  const centerMe = () => setView(null);
  const rotate = () => {
    const r = (rot + 90) % 360;
    setRot(r);
    if (slug) {
      const all = loadJson<Record<string, number>>(ROT_KEY, {});
      all[slug] = r;
      try {
        localStorage.setItem(ROT_KEY, JSON.stringify(all));
      } catch {}
    }
  };
  // 휠 확대(커서 위치 고정). React 의 onWheel 은 passive 로 붙어 preventDefault 가 안 먹고 카드가 같이 스크롤되므로
  // 네이티브 리스너를 non-passive 로 단다.
  const vRef = useRef(v);
  vRef.current = v;
  const boxRef = useRef(box);
  boxRef.current = box;
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if ((e.target as Element | null)?.closest?.(".radar-sizeedit, .radar-rh, .radar-quest-card")) return; // 크기 표시·손잡이 위 휠은 지도 확대가 아니다
      const cur = vRef.current;
      if (!cur) return;
      e.preventDefault();
      if (!mapGestureSeen.wheel) {
        mapGestureSeen.wheel = true;
        stat("mwz");
      }
      const { w, h } = boxRef.current;
      const rect = el.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const f = e.deltaY < 0 ? 1.25 : 0.8;
      const short = Math.min(w, h);
      const ns = Math.min(short / SPAN_MIN, Math.max(short / SPAN_MAX, cur.s * f));
      // 커서 아래 게임 좌표가 그대로 있도록 중심을 보정(회전 역변환)
      const a = (effRef.current * Math.PI) / 180;
      const sx = (mx - w / 2) / cur.s;
      const sy = -(my - h / 2) / cur.s;
      const gx = cur.cx + sx * Math.cos(a) + sy * Math.sin(a);
      const gz = cur.cz - sx * Math.sin(a) + sy * Math.cos(a);
      const nsx = (mx - w / 2) / ns;
      const nsy = -(my - h / 2) / ns;
      setView({ cx: gx - (nsx * Math.cos(a) + nsy * Math.sin(a)), cz: gz - (-nsx * Math.sin(a) + nsy * Math.cos(a)), s: ns });
      const sp = Math.round(short / ns);
      setSpan(sp);
      saveSpanFor(spanSlugRef.current, !!mini, sp);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const onDown = (e: React.PointerEvent) => {
    if (!v) return;
    dragRef.current = { x: e.clientX, y: e.clientY, cx: v.cx, cz: v.cz, moved: false };
    movedRef.current = false;
    (e.target as Element).setPointerCapture?.(e.pointerId);
  };
  const onMove = (e: React.PointerEvent) => {
    const d = dragRef.current;
    if (!d || !v) return;
    // 아이콘을 잡고 끌다 지도 밖에서 놓으면 놓음(pointerup)이 여기로 안 온다 — 단추가 안 눌린 채 움직이면 끌기를 끝낸다
    if (e.buttons === 0) {
      dragRef.current = null;
      setDragging(false);
      return;
    }
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 3) return;
    d.moved = true;
    movedRef.current = true;
    if (!mapGestureSeen.drag) {
      mapGestureSeen.drag = true;
      stat("mdr");
    }
    setDragging(true);
    const a = (eff * Math.PI) / 180;
    const sx = -dx / v.s;
    const sy = dy / v.s;
    setView({ cx: d.cx + sx * Math.cos(a) + sy * Math.sin(a), cz: d.cz - sx * Math.sin(a) + sy * Math.cos(a), s: v.s });
  };
  const onUp = () => {
    dragRef.current = null;
    setDragging(false);
  };
  // 여러 점이 다 보이게 중심·축척 맞추기(스위치 탈출구). 로그 맵이면 내 위치도 함께
  const fitTo = (pts: [number, number][], withMe = true) => {
    const all = pts.slice();
    if (withMe && me && data.map_source !== "manual") all.push([me.x, me.z]);
    if (!all.length) return;
    const xs = all.map((p) => p[0]);
    const zs = all.map((p) => p[1]);
    const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
    const spanM = Math.max(x1 - x0, z1 - z0, 80) * 1.35;
    setView({ cx: (x0 + x1) / 2, cz: (z0 + z1) / 2, s: Math.min(box.w, box.h) / spanM });
  };
  // 조회한 열쇠로 여는 문이
  // 이 맵에 있으면 그 문(들)이 다 보이게 맞춘다(로그로 감지한 맵이면 내 위치도 함께). 이 맵에 문이 없으면 움직이지 않는다.
  // 같은 열쇠·같은 맵이면 한 번만(다시 그려지거나 창 크기를 바꿔도 다시 맞추지 않음) — 창 크기가 아직 0 이면 잡힌 뒤에 한 번
  const keyDoorSig = highlightKey && doc ? doc.locks.filter((x) => x.key === highlightKey).map((x) => `${x.p[0]},${x.p[2]}`).join(";") : "";
  const keyDoorDoneRef = useRef("");
  const boxReady = box.w > 0 && box.h > 0;
  useEffect(() => {
    if (!keyDoorSig) {
      keyDoorDoneRef.current = "";
      return;
    }
    const sig = `${slug}|${keyDoorSig}`;
    if (!boxReady || keyDoorDoneRef.current === sig) return;
    if (keySpawns?.fit && keySpawns.map === slug) return; // 바닥 자리를 직접 보러 온 것 — 그쪽 맞춤이 우선
    keyDoorDoneRef.current = sig;
    fitTo(keyDoorSig.split(";").map((s) => s.split(",").map(Number) as [number, number]));
  }, [keyDoorSig, slug, boxReady]); // eslint-disable-line react-hooks/exhaustive-deps
  const selectMapTarget = (s: MapSelection | null) => {
    if (sel?.questId && !s?.questId) {
      setFloor("auto");
      setHoverQuestId(null);
    }
    setSel(s);
  };
  const pick = (s: MapSelection | null) => {
    if (movedRef.current) return; // 끌기 끝의 click
    selectMapTarget(s);
    // 레버·전원 탈출구를 누르면 탈출구와 스위치가 한 화면에 들어오게(세관 ZB-1013 의 레버는 150m 넘게 떨어져 있다)
    if (s?.sw?.length) {
      stat("sws"); // 하루 요약: 스위치 탈출구를 눌러 스위치를 본 횟수
      fitTo([[s.p[0], s.p[2]], ...s.sw.map((w) => [w.p[0], w.p[2]] as [number, number])], false);
    }
  };
  // 목록에서 고정한 열쇠: 자리 목록이 도착하면 한 번 맞춘다. 처리한 번호는 모듈 변수 — ref 면 지도를 다시 열 때마다 보기가 열쇠 자리로 튄다
  useEffect(() => {
    if (!focusPin || focusPinDone === focusPin.n) return;
    if (!pinnedSpawns || pinnedSpawns.map !== slug) return;
    const g = pinnedSpawns.groups.find((x) => x.id === focusPin.id);
    if (!g) {
      // 받은 목록에 그 열쇠가 있는데 자리가 없으면 이 맵엔 안 나오는 열쇠 — 여기서 끝낸다(안 끝내면 나중에 다른 맵에서 보기가 열쇠 자리로 튄다)
      if (pinnedSpawns.ids?.includes(focusPin.id)) focusPinDone = focusPin.n;
      return; // 아직 못 받았으면 다음 목록을 기다린다(이 맵에 없으면 고정 줄이 흐리게 알려 준다)
    }
    focusPinDone = focusPin.n;
    if (g.pts.length) fitTo(g.pts.map((p) => [p[0], p[2]] as [number, number]));
  }, [focusPin?.n, pinnedSpawns]); // eslint-disable-line react-hooks/exhaustive-deps
  const onSvgClick = (e: React.MouseEvent) => {
    if (labelMode && v && !movedRef.current) {
      // 화면 → 게임 좌표(toScreen 의 역변환)
      const rect = (e.currentTarget as Element).getBoundingClientRect();
      const sx = ((e.clientX - rect.left) * (box.w / rect.width) - box.w / 2) / v.s;
      const sy = -((e.clientY - rect.top) * (box.h / rect.height) - box.h / 2) / v.s;
      const a = (eff * Math.PI) / 180;
      setLabelDraft({ p: [Math.round((v.cx + sx * Math.cos(a) + sy * Math.sin(a)) * 10) / 10, Math.round((v.cz - sx * Math.sin(a) + sy * Math.cos(a)) * 10) / 10], text: "" });
      return;
    }
    if (!(e.target as Element).closest("g")) pick(null); // 빈 곳 클릭 → 선택 해제
  };

  const dist = (p: Pt) => (me ? Math.hypot(p[0] - me.x, p[2] - me.z) : 0);
  // 다른 층 흐리게: 층 구역 정보가 있는 맵은 내 층과 대상의 층(autoFloor)이 다를 때만. 층 정보가 없는 맵은
  // 높이 차로 판단하면 야외 지형 고저차에도 걸려 멀쩡한 탈출구가 흐려지므로 아예 안 흐린다.
  const floorLayers = doc?.img?.layers ?? [];
  const myFloor = me && floorLayers.length ? autoFloor(floorLayers, me.x, me.y, me.z) : null;
  const op = (x: number, y: number, z: number) =>
    floorLayers.length && me && autoFloor(floorLayers, x, y, z) !== myFloor && Math.abs(y - myY) > FLOOR_M ? DIM : 1;
  // 퀘스트가 몇 층이든 똑같이 보이면 헷갈리므로, 퀘스트는 **보고 있는 층**(자동 = 내 층, 칩으로 고르면 그 층)
  // 기준: 그 층 것은 또렷이, 다른 층 것은 많이 흐리게 + 층 이름 표시, 누르면 그 층으로 바꾼다. 층 구역이 없는 맵은 그대로.
  const viewFloor = floor === "auto" ? myFloor : floor === "base" ? null : floor;
  // 배틀 패스 문서가 나온 자리(battlePassDocs.ts, szepiz CC0). 층은 자료에 적힌 지도 층 id(null = 지상)로 나눈다 —
  // 높이(y)가 없어 지도 층 범위로 다시 잴 수 없다. 보고 있는 층과 다르면 흐리게 + 층 이름.
  // 층 자료는 미니맵이라고 비우지 않는다 — 큰 지도에서 켠 층은 미니맵에도 그대로 나온다.
  const bpDocs = bpDocsForMap(slug);
  const bpSeenRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    // 하루 요약 bpv: 문서 자리가 있는 맵을 지도에서 봄(칩이 보임, 앱 한 번 켤 때 맵마다 1번) — 노출. 칩이 없는 미니맵은 세지 않는다
    if (mini || !slug || bpDocs.length === 0 || bpSeenRef.current.has(slug)) return;
    bpSeenRef.current.add(slug);
    stat("bpv");
  }, [mini, slug, bpDocs.length]);
  const qFloorOf = (q: RadarTarget) => (floorLayers.length ? autoFloor(floorLayers, q.x!, q.y ?? myY, q.z!) : null);
  const qOtherFloor = (q: RadarTarget) => floorLayers.length > 0 && qFloorOf(q) !== viewFloor;
  // 루팅 상자·잠긴 문·열쇠 문도 퀘스트처럼 **보고 있는 층** 기준으로 나눈다.
  // 다른 층 것은 많이 흐리게 + 누르면 이름에 층 이름. 층 구역이 없는 맵(삼림·등대 등)은 그대로
  // 열쇠 나오는 자리의 층 — 엔진이 직접 확인한 층(fixed: 그림 층 id, 'base' 아님)을 주면 그것, 없으면 지도 층 범위로.
  // 보고 있는 층과 다르면 흐리게 + 이름 옆에 층 이름(퀘스트 점과 같은 규칙). name = ' · 2층' 꼴(층이 없는 맵이면 빈 문자열)
  const spawnFloorTag = (p: Pt, fixed?: string | null): { other: boolean; name: string } => {
    if (!floorLayers.length) return { other: false, name: "" };
    const f = fixed ?? autoFloor(floorLayers, p[0], p[1], p[2]);
    return { other: f !== viewFloor, name: ` · ${floorName(f)}` };
  };
  const objFloorOf = (x: number, y: number, z: number) => (floorLayers.length ? autoFloor(floorLayers, x, y, z) : null);
  const objOther = (x: number, y: number, z: number) => floorLayers.length > 0 && objFloorOf(x, y, z) !== viewFloor;
  const objFloorTail = (x: number, y: number, z: number) => (objOther(x, y, z) ? ` · ${floorName(objFloorOf(x, y, z))}` : "");
  const questTargets: RadarTarget[] = (data.targets || []).filter((x) => x.kind === "quest" && x.x != null && x.z != null && !hiddenQuests.has(x.task ?? x.name));
  const questMarkerId = (q: RadarTarget) => JSON.stringify([q.task ?? q.name, q.objs ?? q.obj, q.x, q.y, q.z, !!q.party]);
  const interactiveQuests = layers.quests && !mini;
  const activeQuestId = interactiveQuests ? (sel?.questId ?? (!dragging ? hoverQuestId : null)) : null;
  const activeQuest = activeQuestId ? questTargets.find((q) => questMarkerId(q) === activeQuestId) : undefined;
  const questCardOpen = !!activeQuest && activeQuestId === sel?.questId;
  const activateQuest = (q: RadarTarget) => {
    if (movedRef.current || labelMode) return;
    if (qOtherFloor(q)) setFloor(qFloorOf(q) ?? "base");
    pick({ name: q.name, p: [q.x!, q.y ?? myY, q.z!], questId: questMarkerId(q) });
  };
  const dismissQuest = () => {
    selectMapTarget(null);
    setHoverQuestId(null);
  };

  // 퀘스트가 하나도 안 찍힐 때 이유 한 줄 — 지도 퀘스트는 게임 로그 추적기의
  // '진행 중'만 쓰고, 사이트 연동과는 별개라 0개면 왜인지 알 길이 없다. active_quests 는 좌표 스크린샷 + 맵 감지 때만 온다.
  const questAll = (data.targets || []).filter((x) => x.kind === "quest" && x.x != null && x.z != null).length;
  // 지금 모드엔 진행 중 퀘스트가 없지만 다른 모드에 있으면 그 모드를 짚는다(가장 많은 모드 하나)
  const otherModeNote = (): string | null => {
    const o = Object.entries(data.active_quests_other ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1])[0];
    if (!o) return null;
    const label = o[0] === "pve" ? t.gameModePve : o[0] === "season" ? t.gameModeSeason : t.gameModePvp;
    return t.radarQuestOtherMode.replace(/\{mode\}/g, label).replace("{n}", String(o[1]));
  };
  const questNote =
    !layers.quests || questTargets.length > 0 || data.active_quests == null
      ? null
      : questAll > 0
        ? t.radarQuestAllHidden
        : data.active_quests === 0
          ? otherModeNote() ?? t.radarQuestNoneActive
          : t.radarQuestNoneHere.replace("{n}", String(data.active_quests));

  // 지도 퀘스트가 설정과 다른 모드(게임 로그로 읽은 지금 하는 모드)를 따르면 한 줄로 알린다
  const qmLabel = (m?: string) => (m === "pve" ? t.gameModePve : m === "pvp-season" ? t.gameModeSeason : t.gameModePvp);
  const questModeNote =
    layers.quests && data.quest_mode_source === "log" && data.quest_mode && data.quest_mode !== data.setting_mode
      ? t.radarQuestModeFromLog.replace("{mode}", qmLabel(data.quest_mode))
      : null;
  // 하루 요약: 진행 중 0개 안내(qn0 진짜 0개 · qnm 다른 모드 안내) · 지도 퀘스트가 로그 모드를 따름(qml) — 맵·모드가 바뀔 때 한 번
  const qnKind = questNote ? (questNote === t.radarQuestNoneActive ? "qn0" : data.active_quests === 0 ? "qnm" : "") : "";
  // 미니맵은 이 안내를 그리지 않으므로 세지 않는다(점검: 본 창 지도와 미니맵이 같이 떠 있으면 두 번 셌다)
  useEffect(() => {
    if (qnKind && !mini) stat(qnKind);
  }, [qnKind, data.map?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (questModeNote && !mini) stat("qml");
  }, [!!questModeNote, data.quest_mode]); // eslint-disable-line react-hooks/exhaustive-deps

  // '직접 퀘스트 추가하기' — 안 끝냈고 게임 로그에 받은 기록도 없는
  // 퀘스트 전부(맵 상관없음, 반대 진영 전용은 뺌)에서 골라 '진행 중'에 더한다. 이 맵에 목표가 있는 것은 위로, 검색 칸으로 찾는다.
  // 로그에 완료·실패가 오면 엔진이 manual_resolved 로 알려 지운다.
  type PickRow = { id: string; name: string; trader: string; trader_name?: string; here: boolean; manual: boolean };
  const [pickOpen, setPickOpen] = useState(false);
  const [pickList, setPickList] = useState<null | "loading" | PickRow[]>(null);
  const [pickQuery, setPickQuery] = useState("");
  const [manualAll, setManualAll] = useState(loadManualStarted);
  const qmKey = questModeKey(data.quest_mode ?? data.setting_mode);
  // 체크 표시는 이 PC 에 저장된 목록 기준(점검: 엔진 값으로 그려 엔진이 다시 떠 목록이 빈 동안 빈칸으로 보이는데 누르면 해제됐다)
  const mineHere = new Set(manualAll[qmKey] ?? []);
  const manualHere = mineHere.size;
  useEffect(() => onManualStartedChange(() => setManualAll(loadManualStarted())), []);
  useEffect(() => {
    pruneManualStarted(data.manual_resolved);
  }, [JSON.stringify(data.manual_resolved ?? null)]); // eslint-disable-line react-hooks/exhaustive-deps
  const pickSeq = useRef(0);
  const loadPick = async () => {
    const slug = data.map?.id;
    if (!slug) return;
    const seq = ++pickSeq.current; // 마지막 요청의 답만 쓴다(빠르게 눌렀거나 맵이 바뀐 뒤 늦게 온 옛 답이 덮지 않게)
    setPickList("loading");
    let list: PickRow[] = [];
    try {
      // 지도 이름표와 같은 언어로(중국어는 퀘스트 자료가 없어 지도도 영어를 쓴다)
      const q = new URLSearchParams({ game_mode: data.quest_mode ?? data.setting_mode ?? "regular", map: slug, lang: lang === "zh" ? "en" : lang });
      const j = (await (await fetch(`${PYTHON_API}/quests/candidates?${q}`)).json()) as { quests?: typeof list };
      list = j.quests ?? [];
    } catch {}
    if (seq === pickSeq.current) setPickList(list);
  };
  useEffect(() => {
    if (pickOpen) void loadPick();
  }, [pickOpen, data.map?.id, qmKey, manualAll]); // eslint-disable-line react-hooks/exhaustive-deps

  // 탈출구 진영별 표시: scav 는 showScav, 나머지(pmc·shared)는 pmc 레이어
  // 공용(shared) 탈출구는 PMC·스캐브 둘 다 쓴다 — PMC 칩에만 묶으면 스캐브 레이드(PMC 칩이 자동으로 꺼짐)에서 사라진다.
  // 둘 중 하나라도 켜져 있으면 보이고, 초록 점 + 흰 테두리로 구분한다.
  const showExtract = (faction: string) => (faction === "scav" ? showScav : faction === "shared" ? layers.pmc || showScav : layers.pmc);
  // 내 탈출구: 탈출구 목록(O)을 연 채 찍은 스크린샷에서 사이드카가 읽은 이번 레이드 탈출구(영어 원문). '내 탈출구만' 칩이
  // 켜져 있으면(기본) 그것만 그린다. 아직 못 읽었으면 예전처럼 전부.
  const mine = data.my_exits && data.my_exits.length ? new Set(data.my_exits) : null;
  // 루팅 계획 보조: 이번 레이드 내 탈출구 중 경로 끝에서 가장 가까운 것 + 지뢰밭·보스 구역 경고
  const planMe = me && data.map_source !== "manual" ? me : null;
  const planEx = plan && doc ? planExit(plan, doc.extracts, mine, planMe) : null;
  const planWarn = plan && doc ? planWarnings(plan, planEx, doc.hazards, [...(doc.bosses ?? []), ...(doc.cultists ?? [])]) : [];
  const planKeys = (() => {
    if (!plan || !doc) return [];
    const m = new Map<string, { name: string; own: boolean }>();
    for (const s of plan.stops)
      for (const lk of doc.locks)
        if (lk.key && lk.kn && Math.abs(lk.p[1] - s.p[1]) <= 3 && Math.hypot(lk.p[0] - s.p[0], lk.p[2] - s.p[2]) <= 10) m.set(lk.key, { name: lk.kn, own: ownKeys.has(lk.key) });
    return [...m.values()];
  })();
  const mineOn = !!mine && myExitsOnly;
  // '내 탈출구만'이면 PMC/스캐브 칩과 상관없이 내 탈출구는 다 보이게 — 진영 칩이 지난 레이드 그대로거나(스캐브 켜진 채
  // PMC 레이드) 진영 판정이 늦어도 내 탈출구가 칩에 걸려 사라지지 않는다. 내 탈출구를 모르면 예전처럼 칩대로.
  // 이번 판에 PMC 에게 열린 스캐브 탈출구(시즌 특성)는 스캐브 탈출구를 꺼 둔 PMC 지도에도 보인다
  const pmcScavEx = data.pmc_scav_exits && data.pmc_scav_exits.length ? new Set(data.pmc_scav_exits) : null;
  const showEx = (x: { faction: string; en?: string }) => (!!pmcScavEx && !!x.en && pmcScavEx.has(x.en)) || (mineOn ? !!x.en && mine!.has(x.en) : showExtract(x.faction));

  // 이름표 자리 잡기: 가까운 것부터 놓고, 먼저 놓인 이름표·내 마커와 겹치거나 화면 밖이면 생략
  const floorName = (g: string | null) => {
    if (!g) return t.radarFloorBase;
    const l = doc?.img?.layers.find((x) => x.g === g);
    const n = l?.name ?? g;
    return FLOOR_NAMES[lang]?.[n] ?? n;
  };
  // 층: 자동이면 내 높이·위치로, 아니면 고른 층. 그림은 사이드카가 그 층만 켠 SVG 변형으로 준다(?layer=). 이름표 자리 판정(왼쪽 위 층 이름 칸)에도 쓰여 여기서 정한다
  const floorAuto = doc?.img && me ? autoFloor(doc.img.layers, me.x, me.y, me.z) : null;
  const floorNow = floor === "auto" ? floorAuto : floor === "base" ? null : floor;
  // 층이 정해진 보스 구역(리저브 벙커 글루하): 다른 층을 보고 있으면 흐리게, 이름표엔 층 이름을 붙인다
  // 층을 정한 구역이 하나라도 있는 맵에서는, 층을 안 정한 구역을 지상으로 본다(벙커 층을 볼 땐 지상의 구역이 흐리게)
  const anyZoneFloor = [...(doc?.bosses ?? []), ...(doc?.cultists ?? [])].some((z) => !!z.floor);
  const zoneOffFloor = (z: BossZone) => {
    const f = z.floor || (anyZoneFloor && !z.anywhere ? "base" : "");
    return !!f && !!doc?.img?.layers.length && (f === "base" ? floorNow !== null : floorNow !== f);
  };
  const zoneFloorTail = (z: BossZone) => (z.floor && doc?.img?.layers.length ? ` · ${floorName(z.floor === "base" ? null : z.floor)}` : "");
  // 층 단축키(설정 › 단축키, 기본 끔): 아래 → 위 순서 = 지하층 · 바닥 · 위층들(높이순). '자동'이면 지금 보이는 층에서 한 칸 —
  // 칩으로 고른 것과 같은 손 선택(맵별 기억, 다음 레이드엔 자동). 하루 요약 mfk
  const floorStepRef = useRef<(dir: 1 | -1) => void>(() => {});
  floorStepRef.current = (dir) => {
    const ls = doc?.img?.layers ?? [];
    if (!ls.length) return;
    const lo = (l: (typeof ls)[number]) => Math.min(...l.ext.map((e) => e.h[0]), Infinity);
    // 지하층 = 이름(지하·벙커·터널…) 또는 높이 구간이 아주 낮은 층(연구소 Technical -10000)
    const under = ls.filter((l) => /under|bunker|basement|tunnel|sewer/i.test(`${l.g} ${l.name ?? ""}`) || lo(l) < -100).sort((a, b) => lo(a) - lo(b));
    const above = ls.filter((l) => !under.includes(l)).sort((a, b) => lo(a) - lo(b));
    const seq = [...under.map((l) => l.g), "base", ...above.map((l) => l.g)];
    const cur = floor === "auto" ? floorAuto ?? "base" : floor;
    const i = Math.max(0, seq.indexOf(cur));
    const next = seq[Math.min(seq.length - 1, Math.max(0, i + dir))];
    stat("mfk");
    if (next !== cur || floor === "auto") setFloor(next);
  };
  useEffect(() => {
    const offs = [listen("hotkey-floor-up", () => floorStepRef.current(1)), listen("hotkey-floor-down", () => floorStepRef.current(-1))];
    return () => {
      offs.forEach((p) => p.then((fn) => fn()).catch(() => {}));
    };
  }, []);
  // 맵 전역 보스·광신도(정해진 자리 없음: 파르티잔·아무 스캐브 스폰)를 놓는 자리 = 지도(그림, 없으면 좌표 범위)의 화면상 왼쪽 맨 위 모서리 안쪽.
  // 지도 안에 그리므로 지도와 같이 움직인다(화면 틀에 고정하지 않는다). i 번째는 아래로 한 줄씩
  const anyZones = [...(layers.spawns ? (doc?.bosses ?? []).map((z) => ({ z, cult: false })) : []), ...(layers.cult ? (doc?.cultists ?? []).map((z) => ({ z, cult: true })) : [])].filter((x) => x.z.anywhere);
  const anyAt = (() => {
    if (!doc || !v || !anyZones.length) return null;
    const bb: [number, number][] | null = doc.img && showImg ? doc.img.bounds : doc.bounds ? [[doc.bounds.minx, doc.bounds.minz], [doc.bounds.maxx, doc.bounds.maxz]] : null;
    if (!bb) return null;
    const c = [[bb[0][0], bb[0][1]], [bb[0][0], bb[1][1]], [bb[1][0], bb[0][1]], [bb[1][0], bb[1][1]]].map(([x, z]) => toScreen(x, z)).reduce((a, b) => (b.x + b.y < a.x + a.y ? b : a));
    // 맵 전역 스폰 글씨가 지도를 가리지 않게 —
    // 그림 안쪽이 아니라 왼쪽 위 모서리 바로 위(그림 바깥)에 쌓는다: 마지막 줄이 그림 윗변 바로 위. 화면 위로 넘치면 그만큼만 내린다
    const n = anyZones.length;
    const down = Math.max(0, 14 - (c.y - 15 - (n - 1) * 24));
    return (i: number) => ({ x: c.x + 13, y: c.y - 15 - (n - 1 - i) * 24 + down });
  })();
  const labels = new Map<string, { text: string; lx: number; ly: number }>();
  const zoneShown = new Map<number, number>(); // 겹치지 않아 그릴 지역명(구역 이름표) 번호 → 세로 비킴(px)
  if (doc && v) {
    // 도구 버튼(오른쪽 위)·축척/방향 표시(아래 줄) 자리는 미리 막아 이름표가 그 밑에 깔리지 않게
    const boxes: { x1: number; y1: number; x2: number; y2: number }[] = [
      { x1: box.w - (!mini && raidLeft != null ? 225 : 170), y1: 0, x2: box.w, y2: 30 }, // 레이드 시계가 도구 줄 앞에 붙으면 그만큼 더
      { x1: 0, y1: box.h - 20, x2: box.w, y2: box.h },
    ];
    // 화면 틀 왼쪽 위에 얹힌 표시(남은 시간·층 이름)도 막는다 — 구석의 이름표·지역명이 그 밑에 깔리지 않게. 미니맵은 지도가 작아 막지 않는다(도구 자리와 같은 취급)
    if (!mini && doc.img && showImg && floorNow) boxes.push({ x1: 0, y1: 0, x2: 90, y2: 30 });
    if (mini && raidLeft != null) boxes.push({ x1: box.w - 58, y1: 0, x2: box.w, y2: 24 }); // 미니맵 오른쪽 위 레이드 시계 자리
    // 지도 안 왼쪽 위의 맵 전역 표시(아이콘 + 글) 자리
    if (anyAt) anyZones.forEach((x, i) => { const p = anyAt(i); boxes.push({ x1: p.x - 12, y1: p.y - 11, x2: p.x + 16 + bossLabel(x.z, t, 3).length * 7, y2: p.y + 11 }); });
    if (me) {
      const s = toScreen(me.x, me.z);
      boxes.push({ x1: s.x - 6, y1: s.y - 7, x2: s.x + 6, y2: s.y + 6 }); // 내 화살표 자리(바로 옆 탈출구의 이름표까지 막지 않게 작게)
    }
    // 보스 배지는 이름표만 피한다 — 지역명은 배지 위에 그린다(렌더도 배지 다음). 피하게 했더니 배지가 세로로 몰린 시내
    // '클리모프 거리'·'경찰서'는 위·아래로 옮겨도 못 벗어나 통째로 빠졌다. 글자에 검은 테두리가 있어 배지 위에서도 읽힌다.
    const zoneIgnores = new Set<number>();
    // 보스 배지는 보스 층, 광신도 두건은 광신도 층이 켜져 있을 때 — 그리는 조건과 같게(보스 층을 끄고 광신도만 켜도 두건을 이름표가 덮지 않게)
    [...(layers.spawns ? doc.bosses ?? [] : []), ...(layers.cult ? doc.cultists ?? [] : [])].forEach((z) => {
      if (z.main === false || z.anywhere) return; // 배지가 없는 무리(윤곽만)는 지역명을 막지 않는다 · 맵 전역은 위 anyAt 자리에서 따로 막는다
      const [cx, cz] = bossAt(z);
      const b = toScreen(cx, cz);
      zoneIgnores.add(boxes.length);
      boxes.push({ x1: b.x - 10, y1: b.y - 10, x2: b.x + 10, y2: b.y + 10 });
    });
    // 퀘스트 점(원)·내 라벨도 다른 이름표가 덮지 않게 같이 막는다. 단 퀘스트 점은 퀘스트 이름표를 다 놓은
    // 뒤에 막는다(처음부터 막으면 점이 몰린 곳에서 퀘스트 이름표가 빠진다 — 이름표가 없어지는 게 점에 걸치는 것보다 손해).
    const blockQuestDots = () => {
      if (layers.quests)
        questTargets.forEach((q) => {
          const s = toScreen(q.x!, q.z!);
          boxes.push({ x1: s.x - 5, y1: s.y - 5, x2: s.x + 5, y2: s.y + 5 });
        });
    };
    if (layers.names && slug)
      (myLabels[slug] ?? []).forEach((l) => {
        const s = toScreen(l.p[0], l.p[1]);
        const w = textW(l.text, 10, 6.2) * ts;
        boxes.push({ x1: s.x - w / 2, y1: s.y - 5 - 11 * ts, x2: s.x + w / 2, y2: s.y + 3 });
      });
    // 지도에 고정한 열쇠 자리(점선 원 + 짧은 이름)도 이름표와 겹치지 않게 같이 막는다
    // (아래 렌더와 같은 위치·크기 — 원 반지름 7, 이름은 점 오른쪽 9px·글자 10px 고정)
    if (pinnedSpawns && pinnedSpawns.map === slug)
      pinnedSpawns.groups.forEach((g) =>
        g.pts.forEach((p) => {
          const s = toScreen(p[0], p[2]);
          boxes.push({ x1: s.x - 8, y1: s.y - 8, x2: s.x + 10 + textW(g.short, 10, 6.2), y2: s.y + 8 });
        }),
      );
    // 지역명도 겹침 판정에 넣는다 — 안 넣으면 이름표와 겹쳐 그려진다(지도 글자를 키우면 더 심함).
    // 지역명은 자리가 고정이라 비켜 갈 수 없다 → 퀘스트·열쇠 문 이름표(우선순위 0 이하)를 먼저 놓고(점이 긴 지역명 안에 있으면
    // 자리 후보가 다 막혀 퀘스트 이름표가 사라진다), 그다음 지역명(놓인 것과 겹치면 뺌), 나머지 이름표는 비어 있는 자리로 비켜 간다.
    // 미니맵은 도구 버튼이 마우스를 올릴 때만 보이므로 지역명은 그 자리(boxes[0])에 막히지 않게.
    const placeZones = () => {
      if (!layers.names || v.s < ZONE_NAME_MIN_S) return;
      (doc.zones ?? []).forEach((z, i) => {
        const s = toScreen(z.p[0], z.p[2]);
        const w = textW(z.name, 10, 6.2) * ts;
        // 지역명 한가운데에 보스 배지가 있으면 통째로 빠지므로(리저브는 지역명이 하나도 안 남는다)
        // 제자리가 막히면 위·아래로 한 줄(배지 지름 + 글자 높이)씩 비켜 본다. 지역명은 '이 근처'라 조금 옮겨도 뜻이 같다.
        const step = 15 * ts + 6;
        for (const dy of [0, -step, step]) {
          const b = { x1: s.x - w / 2, y1: s.y + dy - 11 * ts, x2: s.x + w / 2, y2: s.y + dy + 4 * ts }; // 굵은 글자 테두리·아래로 내려오는 부분까지
          if (b.x2 < 0 || b.x1 > box.w || b.y2 < 0 || b.y1 > box.h) continue;
          if (boxes.some((o, k) => !(mini && k === 0) && !zoneIgnores.has(k) && b.x1 < o.x2 && b.x2 > o.x1 && b.y1 < o.y2 && b.y2 > o.y1)) continue;
          boxes.push(b);
          zoneShown.set(i, dy);
          break;
        }
      });
    };
    // 우선순위: 퀘스트 0 → 트랜짓 0.9 → PMC 탈출구 1 → 스캐브 탈출구 2, 같은 종류끼리는 가까운 순
    // 트랜짓을 맨 끝에 두면 축소해 이름표가 겹칠 때 가장 먼저 빠진다.
    // 트랜짓은 맵마다 0~4개라 PMC 탈출구 앞으로 올려도 다른 이름표를 크게 밀어내지 않는다.
    const cands: { key: string; text: string; p: Pt; off: number; pr: number }[] = [];
    if (highlightKey) doc.locks.forEach((x, i) => { if (x.key === highlightKey) cands.push({ key: `kl${i}`, text: `🔑 ${t.radarKeyDoor}`, p: x.p, off: 12, pr: -1 }); });
    if (layers.transits) doc.transits.forEach((x, i) => cands.push({ key: `tr${i}`, text: x.cond ? `${x.name} · ${t.radarTransitCond}` : x.name, p: x.p, off: 5, pr: 0.9 }));
    // 위험 구역(지뢰·저격수)은 이름표를 안 단다 — 시내처럼 지뢰 구역이 수십 개면 '지뢰' 글자가 지도를 덮는다(점을 누르면 이름이 나온다)
    // 보스 이름표는 구역마다 한 번(main 무리) — 무리마다 달면 삼림 '제재소 · 슈트르만 60%'가 다섯 번 반복된다
    if (layers.spawns) (doc.bosses ?? []).forEach((z, i) => { if (z.main === false || z.anywhere) return; const c = bossAt(z); cands.push({ key: `bz${i}`, text: bossLabel(z, t, 1) + zoneFloorTail(z), p: [c[0], myY, c[1]], off: 12, pr: 0.5 }); });
    if (layers.cult) (doc.cultists ?? []).forEach((z, i) => { if (z.main === false || z.anywhere) return; const c = bossAt(z); cands.push({ key: `ct${i}`, text: bossLabel(z, t, 1) + zoneFloorTail(z), p: [c[0], myY, c[1]], off: 12, pr: 0.6 }); });
    doc.extracts.forEach((x, i) => {
      if (showEx(x)) cands.push({ key: `ex${i}`, text: `${x.name}${exTags(x, t, mini ? 2 : 4)}`, p: x.p, off: 5, pr: x.faction === "scav" ? 2 : 1 });
    });
    // 퀘스트는 이름만(목표 문장은 길어서 다른 이름표를 다 밀어낸다 — 점을 누르면 전문)
    if (layers.quests) questTargets.forEach((q, i) => {
      if (q.alt) return;
      const title = q.party ? "👥 " + q.name : q.name;
      const text = qOtherFloor(q) ? title + " · " + floorName(qFloorOf(q)) : title;
      cands.push({ key: "q" + i, text, p: [q.x!, q.y ?? myY, q.z!], off: 6, pr: 0 });
    });
    let zonesPlaced = false;
    cands
      .map((c) => ({ ...c, d: dist(c.p) }))
      .sort((a, b) => a.pr - b.pr || a.d - b.d)
      .forEach((c) => {
        if (!zonesPlaced && c.pr > 0) {
          zonesPlaced = true;
          blockQuestDots();
          placeZones();
        }
        const s = toScreen(c.p[0], c.p[2]);
        if (s.x < 0 || s.y < 0 || s.x > box.w || s.y > box.h) return; // 점이 화면 밖이면 이름표도 생략(가장자리에 글자만 잘려 들어오지 않게)
        const w = textW(c.text, 9, 5.4) * ts; // 글자 배율만큼 이름표 상자도 넓고 높게(겹침 판정) · 한글은 글자 크기만큼 넓게
        // 자리 후보: 오른쪽 → 왼쪽 → 아래(가운데) → 위(가운데). 먼저 놓인 이름표·도구 영역과 안 겹치고 화면 안에 드는 첫 자리.
        // 한 자리만 보고 포기하면 점이 몰린 곳(시내 동쪽 등)의 이름표가 통째로 빠진다
        const spots: [number, number][] = [
          [s.x + c.off, s.y + 3 * ts], [s.x - c.off - w, s.y + 3 * ts], [s.x - w / 2, s.y + c.off + 9 * ts], [s.x - w / 2, s.y - c.off - 3 * ts],
          // 대각선(점이 몰린 곳에서 마지막 수단)
          [s.x + c.off, s.y - c.off - 4 * ts], [s.x + c.off, s.y + c.off + 9 * ts], [s.x - c.off - w, s.y - c.off - 4 * ts], [s.x - c.off - w, s.y + c.off + 9 * ts],
        ];
        for (const [lx, ly] of spots) {
          const b = { x1: lx, y1: ly - 9 * ts, x2: lx + w, y2: ly + 2 * ts };
          if (b.x1 < 2 || b.x2 > box.w - 2 || b.y1 < 2 || b.y2 > box.h - 2) continue;
          if (boxes.some((o) => b.x1 < o.x2 && b.x2 > o.x1 && b.y1 < o.y2 && b.y2 > o.y1)) continue;
          boxes.push(b);
          labels.set(c.key, { text: c.text, lx, ly });
          break;
        }
      });
    if (!zonesPlaced) {
      blockQuestDots();
      placeZones(); // 이름표가 모두 우선순위 0 이하였거나 하나도 없을 때
    }
  }
  const label = (key: string) => {
    const l = labels.get(key);
    return l ? <text x={l.lx} y={l.ly} className="radar-maplabel">{l.text}</text> : null;
  };

  const poly = (ol: [number, number][]) => ol.map((q) => { const s = toScreen(q[0], q[1]); return `${s.x.toFixed(1)},${s.y.toFixed(1)}`; }).join(" ");
  // 구멍 있는 영역(붓으로 칠한 고리 모양 등) — 바깥 윤곽 + 구멍들을 한 path 로(evenodd)
  const ringD = (ol: [number, number][]) => "M" + ol.map((q) => { const s = toScreen(q[0], q[1]); return `${s.x.toFixed(1)} ${s.y.toFixed(1)}`; }).join("L") + "Z";
  const areaD = (x: { outline: [number, number][]; holes?: [number, number][][] }) => [x.outline, ...(x.holes ?? [])].map(ringD).join("");

  // 지도 그림 ↔ 게임 좌표: tarkov.dev 사이트와 같은 식 — (x, z)를 coordinateRotation 만큼 돌린 뒤 px = t0·rx + t1, py = −t2·rz + t3.
  // 그림은 bounds 두 모서리의 투영 사각형을 꽉 채우므로 그림 픽셀 (u, v) → 투영 (pxmin+u, pymin+v) → 역변환 → 게임 좌표 → 화면.
  // 전부 아핀이라 그림을 SVG <image transform="matrix(…)"> 하나로 놓을 수 있다.
  const imgLayer = (() => {
    const im = doc?.img;
    if (!im || !v || !showImg) return null;
    const mx = imageMatrix(im, toScreen);
    if (!mx) return null;
    const href = `${PYTHON_API}${im.url}` + (floorNow ? `&layer=${encodeURIComponent(floorNow)}` : "");
    return <image href={href} width={mx.W} height={mx.H} preserveAspectRatio="none" transform={`matrix(${mx.matrix})`} opacity={0.9 * mapAlpha} style={{ pointerEvents: "none" }} />;
  })();
  const scaleM = v ? [10, 25, 50, 100, 200, 500].find((m) => m * v.s >= 40) ?? 1000 : 0;
  const chip = (on: boolean, k: string, text: string, onClick: () => void, icon?: React.ReactNode) => (
    <button type="button" className={`radar-chip${on ? " on" : ""}`} aria-pressed={on} onClick={() => {
      stat(k === "mine" ? "mxt" : "mly");
      if (!on && CHIP_STAT[k]) stat(CHIP_STAT[k]); // 하루 요약: 칩별로 켤 때만(끌 때는 안 셈)
      onClick();
    }} data-chip={k}>
      {icon ?? <span className={`radar-sw ${k}`} />} {text}
    </button>
  );

  return (
    <div className={`radar-mapblock${mini ? " mini" : ""}`}>
      <div
        ref={wrapRef}
        className={`radar-mapwrap${dragging ? " drag" : ""}${sizeEdit && !mini ? " editing" : ""}`}
        style={{ height: size, ...(mini ? { width: size } : width ? { width } : {}), ["--map-alpha" as string]: String(mapAlpha), ["--map-ts" as string]: String(ts) } as React.CSSProperties}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
        onDoubleClick={centerMe}
        onKeyDown={(e) => { if (e.key === "Escape" && activeQuest) { e.stopPropagation(); dismissQuest(); } }}
      >
        {doc && v && (
          <svg className="radar-mapsvg" viewBox={`0 0 ${box.w} ${box.h}`} role="group" aria-label={doc.name} onClick={onSvgClick}>
            {imgLayer}
            {layers.hazards &&
              doc.hazards.map((x, i) => {
                const p = hazardPt(x);
                if (!p) return null;
                const s = toScreen(p[0], p[2]);
                if (x.type === "zone") {
                  // 지도 고침 기록(map_user.json)의 '빨간 박스' — 이름·표시 없이 위험한 곳 영역만
                  return x.outline.length >= 3 ? <polygon key={`hz${i}`} className="radar-edhz" points={poly(x.outline)} fill="rgba(229,72,77,0.2)" stroke="#e5484d" strokeWidth={1.2} opacity={op(p[0], p[1], p[2])} /> : null;
                }
                if (x.type === "sniper" || x.type === "rogue") {
                  // 저격수 스캐브: tarkov.dev 처럼 조준점 하나(구역 윤곽은 안 그림 — 빨간 표시가 너무 많아진다)
                  // 로그: 보스가 아니라 보스 구역에서 빼고 같은 조준점으로 — 색만 달리(노랑)
                  const c = x.type === "rogue" ? "#ffc94d" : "#f5f5f5";
                  return (
                    <g key={`hz${i}`} className="radar-edhz" onClick={() => pick({ name: x.name, p })} opacity={op(p[0], p[1], p[2])}>
                      <circle cx={s.x} cy={s.y} r={10} fill="transparent" />
                      <circle cx={s.x} cy={s.y} r={6} fill="rgba(0,0,0,0.35)" stroke={c} strokeWidth={1.2} />
                      <line x1={s.x - 9} y1={s.y} x2={s.x + 9} y2={s.y} stroke={c} strokeWidth={1.2} />
                      <line x1={s.x} y1={s.y - 9} x2={s.x} y2={s.y + 9} stroke={c} strokeWidth={1.2} />
                      <circle cx={s.x} cy={s.y} r={1.5} fill={x.type === "rogue" ? "#ffc94d" : "#ff4d4d"} />
                      {label(`hz${i}`)}
                    </g>
                  );
                }
                if (x.nomark && x.outline.length >= 3) {
                  // 가장자리 띠로 줄이며 나뉜 조각 — 영역만(표시는 가장 큰 조각에 하나)
                  return (
                    <g key={`hz${i}`} className="radar-edhz" opacity={op(p[0], p[1], p[2])}>
                      <path d={areaD(x)} fillRule="evenodd" fill={x.type === "minefield" ? "rgba(229,72,77,0.36)" : "rgba(229,72,77,0.32)"} stroke="#e5484d" strokeWidth={1.2} strokeDasharray={x.type === "minefield" ? undefined : "5 3"} />
                    </g>
                  );
                }
                if (x.type === "minefield") {
                  // 지뢰 구역 — 빨간 영역 + 가운데 가시 달린 지뢰
                  return (
                    <g key={`hz${i}`} className="radar-edhz" onClick={() => pick({ name: x.name, p })} opacity={op(p[0], p[1], p[2])}>
                      {x.outline.length >= 3 && <path d={areaD(x)} fillRule="evenodd" fill="rgba(229,72,77,0.36)" stroke="#e5484d" strokeWidth={1.2} />}
                      <circle cx={s.x} cy={s.y} r={11} fill="transparent" />
                      {/* 가시 — 빨간 영역 위에서도 보이게 검은 테두리를 먼저 깔고 빨간 선 */}
                      {[0, 45, 90, 135].map((a) => {
                        const dx = Math.cos((a * Math.PI) / 180) * 8.5;
                        const dy = Math.sin((a * Math.PI) / 180) * 8.5;
                        return (
                          <g key={a}>
                            <line x1={s.x - dx} y1={s.y - dy} x2={s.x + dx} y2={s.y + dy} stroke="#1a0000" strokeWidth={3.4} strokeLinecap="round" />
                            <line x1={s.x - dx} y1={s.y - dy} x2={s.x + dx} y2={s.y + dy} stroke="#ff5a5f" strokeWidth={1.6} strokeLinecap="round" />
                          </g>
                        );
                      })}
                      <circle cx={s.x} cy={s.y} r={5.2} fill="#e5484d" stroke="#1a0000" strokeWidth={1.2} />
                      <circle cx={s.x - 1.6} cy={s.y - 1.6} r={1.3} fill="#ffd2d2" />
                      {label(`hz${i}`)}
                    </g>
                  );
                }
                if (x.type === "border") {
                  // 맵 밖으로 나가서 저격 맞는 곳(삼림 왼쪽·기찻길 등)은 위험 구역 표시로 — 저격수 조준점이 아니라
                  // 빨간 점선 영역(들어가면 맞는 곳) + '!'(python-core data/hazard_border.json 이 맵 밖 구역만 border 로 줌)
                  return (
                    <g key={`hz${i}`} className="radar-edhz" onClick={() => pick({ name: x.name, p })} opacity={op(p[0], p[1], p[2])}>
                      {x.outline.length >= 3 ? (
                        <polygon points={poly(x.outline)} fill="rgba(229,72,77,0.32)" stroke="#e5484d" strokeWidth={1.2} strokeDasharray="5 3" />
                      ) : (
                        <circle cx={s.x} cy={s.y} r={7} fill="rgba(229,72,77,0.36)" stroke="#e5484d" strokeWidth={1.2} strokeDasharray="3 2" />
                      )}
                      <circle cx={s.x} cy={s.y} r={9} fill="transparent" />
                      <text x={s.x} y={s.y + 3.5} textAnchor="middle" fontSize={10} fill="#ff6b6b" fontWeight={800}>!</text>
                      {label(`hz${i}`)}
                    </g>
                  );
                }
                return (
                  <g key={`hz${i}`} className="radar-edhz" onClick={() => pick({ name: x.name, p })} opacity={op(p[0], p[1], p[2])}>
                    {x.outline.length >= 3 ? (
                      <polygon points={poly(x.outline)} fill="rgba(255,120,40,0.18)" stroke="#ff9f1c" strokeWidth={1} strokeDasharray="3 2" />
                    ) : (
                      <circle cx={s.x} cy={s.y} r={6} fill="rgba(255,120,40,0.25)" stroke="#ff9f1c" strokeWidth={1} />
                    )}
                    <circle cx={s.x} cy={s.y} r={9} fill="transparent" />
                    <text x={s.x} y={s.y + 3} textAnchor="middle" fontSize={8} fill="#ff9f1c" fontWeight={700}>!</text>
                    {label(`hz${i}`)}
                  </g>
                );
              })}
            {/* 보스·광신도 구역(반투명 면)을 탈출구·스위치·환승·BTR·루팅 점보다 먼저 그려 아래에 깐다(뒤에 그리면 면이 위 표식의 클릭을 가로챔). 면 안쪽 빈 곳을 누르면 구역 이름은 그대로 */}
            {layers.spawns &&
              (doc.bosses ?? []).map((z, i) => {
                // 스폰 점(게임 좌표)을 60m 무리로 나눠(서버) 무리마다 점 둘레 BOSS_PAD 를
                // 둥글게 감싼 작은 윤곽 + 가운데 배지 하나. 점 1개면 원, 2개면 짧은 캡슐(60m 안이라 길게 늘어지지 않는다).
                // 맵 전역(anywhere)은 정해진 자리가 없으니 지도 왼쪽 맨 위 모서리에 따로 — 아래 anyAt
                if (z.anywhere) return null;
                const [cx, cz] = bossAt(z);
                const c = toScreen(cx, cz);
                const badges = z.main === false ? [] : [c]; // 배지는 구역마다 main 무리 하나(나머지 무리는 윤곽만)
                return (
                  <g key={`bz${i}`} className="radar-bosszone" opacity={zoneOffFloor(z) ? 0.38 : 1} onClick={() => pick({ name: `☠ ${bossLabel(z, t)}${zoneFloorTail(z)}`, p: [cx, myY, cz] })}>
                    <polygon points={poly(bossShape(z))} fill="rgba(229,57,53,0.17)" stroke="#e53935" strokeWidth={1.2} strokeLinejoin="round" />
                    {badges.map((b, k) => (
                      <g key={k}>
                        <circle cx={b.x} cy={b.y} r={9} fill="#e53935" stroke="#3a0606" strokeWidth={1.4} />
                        <text x={b.x} y={b.y + 4.3} textAnchor="middle" fontSize={12} fill="#1c0303" fontWeight={700}>☠</text>
                      </g>
                    ))}
                    {label(`bz${i}`)}
                  </g>
                );
              })}
            {layers.cult &&
              (doc.cultists ?? []).map((z, i) => {
                // 광신도: 보랏빛 윤곽 + main 무리에만 두건 표식. 맵 전역(GZ21+·야간 공장 아무 스캐브 스폰)은 지도 왼쪽 맨 위 모서리(anyAt)
                if (z.anywhere) return null;
                const [cx, cz] = bossAt(z);
                const c = toScreen(cx, cz);
                return (
                  <g key={`ct${i}`} className="radar-bosszone" opacity={zoneOffFloor(z) ? 0.38 : 1} onClick={() => pick({ name: `${t.radarLayerCult} · ${bossLabel(z, t)}${zoneFloorTail(z)}`, p: [cx, myY, cz] })}>
                    <polygon points={poly(bossShape(z))} fill="rgba(150,100,230,0.16)" stroke={CULT_COLOR} strokeWidth={1.2} strokeLinejoin="round" />
                    {z.main !== false && (
                      <g transform={`translate(${c.x} ${c.y})`}>
                        <circle r={10} fill="#24122f" stroke={CULT_COLOR} strokeWidth={1.4} />
                        <path d={HOOD_PATH} fill="#d9c6ff" />
                        <path d={HOOD_FACE} fill="#0b0610" />
                        <path d={HOOD_NECK} fill="#0b0610" />
                        <circle cx={-1.35} cy={-0.4} r={0.7} fill="#ff4d4d" />
                        <circle cx={1.35} cy={-0.4} r={0.7} fill="#ff4d4d" />
                      </g>
                    )}
                    {label(`ct${i}`)}
                  </g>
                );
              })}
            {layers.transits &&
              doc.transits.map((x, i) => {
                const s = toScreen(x.p[0], x.p[2]);
                return (
                  <g key={`tr${i}`} className="radar-edtr" onClick={() => pick({ name: x.cond ? `${x.name} · ${t.radarTransitCond}` : x.name, p: x.p })} opacity={op(x.p[0], x.p[1], x.p[2])}>
                    {x.outline.length >= 3 && <polygon points={poly(x.outline)} fill="rgba(111,168,220,0.15)" stroke="#6fa8dc" strokeWidth={1} />}
                    <circle cx={s.x} cy={s.y} r={9} fill="transparent" />
                    <circle cx={s.x} cy={s.y} r={4} fill="#6fa8dc" stroke="#000" strokeWidth={0.8} />
                    {label(`tr${i}`)}
                  </g>
                );
              })}
            {layers.bpdocs &&
              bpDocs.map(([x, z, f, kind], i) => {
                const s = toScreen(x, z);
                const other = floorLayers.length > 0 && f !== viewFloor;
                const nm = t[`bpDoc${kind}` as `bpDoc${BpDocKind}`];
                const size = lootBadgeSize(v?.s ?? 1) || 11; // 다른 배지와 같은 크기 단계. 자리가 적어 멀리서도 점으로 줄이지 않는다
                return (
                  <g key={`bp${i}`} onClick={() => { stat("bpk"); pick({ name: `📄 ${nm}${floorLayers.length ? " · " + floorName(f) : ""}`, p: [x, myY, z] }); }} opacity={other ? Q_OTHER_FLOOR : 0.95} style={{ cursor: "pointer" }} data-bp={kind}>
                    <g transform={`translate(${s.x - size / 2} ${s.y - size / 2})`}>
                      <rect x={-2} y={-2} width={size + 4} height={size + 4} fill="transparent" />
                      <rect width={size} height={size} rx={size * 0.24} fill={BP_DOC_COLOR} stroke="#0b0e12" strokeWidth={0.8} />
                      <path d={BP_DOC_PATH} transform={`translate(${size * 0.12} ${size * 0.12}) scale(${(size * 0.76) / 24})`} fill={LOOT_INK} fillRule="evenodd" />
                    </g>
                    {other && !mini && (
                      <text x={s.x + size / 2 + 3} y={s.y + 3.5} fontSize={10} fontWeight={700} fill={BP_DOC_COLOR} stroke="rgba(0,0,0,0.85)" strokeWidth={2.6} paintOrder="stroke">
                        {floorName(f)}
                      </text>
                    )}
                  </g>
                );
              })}
            {layers.btr &&
              (doc.btr ?? []).map((x, i) => {
                // BTR 정류장: 내리는 위치와 이름 — 표식 + 이름표(늘 보임)
                const s = toScreen(x.p[0], x.p[2]);
                return (
                  <g key={`btr${i}`} className="radar-btr" onClick={() => pick({ name: `BTR · ${x.name}`, p: x.p })} opacity={op(x.p[0], x.p[1], x.p[2])}>
                    <circle cx={s.x} cy={s.y} r={10} fill="transparent" />
                    <rect x={s.x - 10} y={s.y - 5.5} width={20} height={11} rx={2.5} fill="#d9a86c" stroke="#000" strokeWidth={0.9} />
                    <text x={s.x} y={s.y + 2.6} textAnchor="middle" fontSize={7} fontWeight={800} fill="#2a1a05">BTR</text>
                    <text x={s.x + 13} y={s.y + 3.5} className="radar-maplabel radar-btrname">{x.name}</text>
                  </g>
                );
              })}
            {layers.btrGuess && doc.btr_model && clockEnd != null && (
              <BtrGuessLayer m={doc.btr_model} end={clockEnd} total={data.raid_clock?.total ?? doc.btr_model.minutes * 60} deps={data.raid_clock?.btr_dep} toScreen={toScreen} t={t} mini={!!mini}
                onPick={(name, x, z) => { stat("bgk"); pick({ name, p: [x, 0, z] }); }} />
            )}
            {doc.extracts.map((x, i) => {
                  if (!showEx(x)) return null; // 이름표 키(ex{i})가 원본 인덱스라 filter 로 줄이면 안 됨
                  const s = toScreen(x.p[0], x.p[2]);
                  const c = x.faction === "scav" ? SCAV_COLOR : "#6fbf73";
                  return (
                    <g key={`ex${i}`} className="radar-edex" onClick={() => pick({ name: x.faction === "shared" ? `${x.name} · ${t.radarExtractShared}` : x.name, en: x.en && x.en !== x.name ? x.en : undefined, p: x.p, sw: x.sw, rules: x.rules })} data-faction={x.faction} opacity={op(x.p[0], x.p[1], x.p[2])}>
                      {x.outline.length >= 3 && <polygon points={poly(x.outline)} fill="rgba(111,191,115,0.15)" stroke={c} strokeWidth={1} />}
                      <circle cx={s.x} cy={s.y} r={9} fill="transparent" />
                      {x.faction === "shared" && <circle cx={s.x} cy={s.y} r={5.6} fill="none" stroke={SCAV_COLOR} strokeWidth={1.6} />}
                      <circle cx={s.x} cy={s.y} r={4} fill={c} stroke="#000" strokeWidth={0.8} />
                      {label(`ex${i}`)}
                    </g>
                  );
                })}
            {layers.names &&
              slug &&
              (myLabels[slug] ?? []).map((l, i) => {
                const s = toScreen(l.p[0], l.p[1]);
                return (
                  <g key={`ml${i}`} onClick={() => pick({ name: `🏷 ${l.text}`, p: [l.p[0], myY, l.p[1]], labelIdx: i })}>
                    <circle cx={s.x} cy={s.y} r={2.4} fill="#ffe082" stroke="#000" strokeWidth={0.6} />
                    <text x={s.x} y={s.y - 5} textAnchor="middle" className="radar-zonename mine">{l.text}</text>
                  </g>
                );
              })}
            {labelDraft && (() => { const s = toScreen(labelDraft.p[0], labelDraft.p[1]); return <circle cx={s.x} cy={s.y} r={5} fill="none" stroke="#ffe082" strokeWidth={1.6} strokeDasharray="2 2" style={{ pointerEvents: "none" }} />; })()}
            {layers.trail && trailMemo.pts.length > 1 && (
              <g style={{ pointerEvents: "none" }}>
                <polyline points={trailMemo.pts.map((p) => { const s = toScreen(p[0], p[1]); return `${s.x},${s.y}`; }).join(" ")} fill="none" stroke="#9be564" strokeWidth={1.6} strokeOpacity={0.55} strokeLinejoin="round" strokeDasharray="1 4" strokeLinecap="round" />
                {trailMemo.pts.slice(0, -1).map((p, i) => { const s = toScreen(p[0], p[1]); return <circle key={i} cx={s.x} cy={s.y} r={1.8} fill="#9be564" opacity={0.6} />; })}
              </g>
            )}
            {plan && plan.stops.length > 0 && <PlanOverlay plan={plan} done={planDone} me={planMe} exit={planEx} warns={planWarn} toScreen={toScreen} />}
            {LOOT_ON &&
              (() => {
                const rows = lootInDrawOrder(doc.loot ?? []);
                if (!floorLayers.length) return rows;
                const other = rows.filter((x) => objOther(x[0], x[1], x[2])); // 다른 층 것을 먼저 깔고 보고 있는 층 것을 위에
                return other.length ? [...other, ...rows.filter((x) => !objOther(x[0], x[1], x[2]))] : rows;
              })().map((x, i) => {
                if (!lootShow(x)) return null; // 묶음 안 종류 필터
                const size = lootBadgeSize(v?.s ?? 1); // 멀리서 보면 점, 가까이 볼수록 큰 아이콘
                const s = toScreen(x[0], x[2]);
                if (s.x < -size || s.y < -size || s.x > box.w + size || s.y > box.h + size) return null; // 화면 밖은 그리지 않는다(시내 1,282개)
                const name = lootLabel(x[4], x[3]) + objFloorTail(x[0], x[1], x[2]);
                const color = LOOT_COLOR[x[3]] ?? "#bbb";
                const onPick = () => pick({ name, p: [x[0], x[1], x[2]] });
                const lop = objOther(x[0], x[1], x[2]) ? Q_OTHER_FLOOR : 1;
                if (!size) return (
                  <g key={`lt${i}`} onClick={onPick} opacity={lop}>
                    <circle cx={s.x} cy={s.y} r={6} fill="transparent" />
                    <rect x={s.x - 1.5} y={s.y - 1.5} width={3} height={3} rx={1} fill={lootDot(x[3])} stroke="#000" strokeWidth={0.3} />
                  </g>
                );
                return (
                  <g key={`lt${i}`} className="radar-lootmark" data-loot={x[4] || x[3]} onClick={onPick} opacity={lop} transform={`translate(${s.x - size / 2} ${s.y - size / 2})`}>
                    <rect x={-2} y={-2} width={size + 4} height={size + 4} fill="transparent" />
                    <rect width={size} height={size} rx={size * 0.24} fill={color} stroke={lootEdge(x[3])} strokeWidth={0.8} />
                    <path d={LOOT_ICON_PATH[lootIconOf(x[4], x[3])]} transform={`translate(${size * 0.12} ${size * 0.12}) scale(${(size * 0.76) / 24})`} fill={lootInk(x[3])} fillRule="evenodd" />
                  </g>
                );
              })}
            {/* 맵 전체 스위치(전원·레버·버튼·함정 스위치). 탈출구를 여는 것은 누르면 그 탈출구 순서 강조를 같이 띄운다 */}
            {layers.switches &&
              (doc.switches ?? []).map((w, i) => {
                const s = toScreen(w.p[0], w.p[2]);
                const ex = w.ex != null ? doc.extracts[w.ex] : undefined;
                const nm = w.name || t.radarLayerSwitches;
                return (
                  <g
                    key={`swall${i}`}
                    className="radar-switch"
                    data-sw={w.id}
                    onClick={() => { stat("swk"); pick({ name: ex ? `⚡ ${nm} → ${ex.name}` : `⚡ ${nm}`, p: w.p, sw: ex?.sw }); }}
                    opacity={op(w.p[0], w.p[1], w.p[2])}
                    style={{ cursor: "pointer" }}
                  >
                    <circle cx={s.x} cy={s.y} r={8} fill="transparent" />
                    <path d={`M${s.x} ${s.y - 5.5}L${s.x + 5.5} ${s.y}L${s.x} ${s.y + 5.5}L${s.x - 5.5} ${s.y}z`} fill={SWITCH_COLOR} stroke="#000" strokeWidth={0.9} strokeLinejoin="round" />
                    <path d={`M${s.x + 0.8} ${s.y - 3.6}L${s.x - 1.8} ${s.y + 0.4}H${s.x + 0.2}L${s.x - 0.8} ${s.y + 3.6}L${s.x + 1.8} ${s.y - 0.4}H${s.x - 0.2}z`} fill="#06262b" />
                  </g>
                );
              })}
            {/* 고른 탈출구가 레버·전원 식이면 눌러야 하는 스위치를 순서 번호로 강조 + 탈출구까지 점선 */}
            {sel?.sw &&
              sel.sw.map((w, i) => {
                const a = toScreen(sel.p[0], sel.p[2]);
                const b = toScreen(w.p[0], w.p[2]);
                const many = sel.sw!.length > 1;
                return (
                  <g key={`sw${i}`} onClick={() => pick({ name: `${swKind(w.kind, t)} → ${sel.name}`, p: w.p, sw: sel.sw })} opacity={op(w.p[0], w.p[1], w.p[2])}>
                    <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#ffa726" strokeWidth={1.3} strokeDasharray="4 3" opacity={0.75} />
                    <circle cx={b.x} cy={b.y} r={9} fill="#ffa726" stroke="#3a2000" strokeWidth={1.4} className="radar-keyring" />
                    <text x={b.x} y={b.y + 4} textAnchor="middle" fontSize={many ? 11 : 12} fontWeight={700} fill="#1c1200">{many ? i + 1 : "⚡"}</text>
                    <text x={b.x + 12} y={b.y + 4} fontSize={10 * ts} fontWeight={700} fill="#ffa726" stroke="rgba(0,0,0,0.85)" strokeWidth={2.6} paintOrder="stroke">
                      {swKind(w.kind, t)}
                    </text>
                  </g>
                );
              })}
            {layers.locks &&
              doc.locks.map((x, i) => {
                const own = !!x.key && ownKeys.has(x.key);
                if (myKeysOnly && !own) return null;
                const s = toScreen(x.p[0], x.p[2]);
                const lootTxt = LOCK_LOOT_ON ? lockLootText(x.loot, t) : "";
                const nearLoot = LOCK_LOOT_ON && !!x.loot;
                // 이름: 잠긴 문 · 열쇠 이름 · 문 근처 상자(10m 안 어림)
                const nm = `${t.radarLayerLocks}${x.type && x.type !== "door" ? " · " + x.type : ""}${objFloorTail(x.p[0], x.p[1], x.p[2])}${x.kn ? ` · 🔑 ${x.kn}` : ""}${lootTxt ? ` · ${t.radarLockLoot}: ${lootTxt}` : ""}`;
                return (
                  <g key={`lk${i}`} onClick={() => pick({ name: nm, p: x.p, keyId: x.key ?? undefined })} opacity={objOther(x.p[0], x.p[1], x.p[2]) ? Q_OTHER_FLOOR : 1}>
                    <circle cx={s.x} cy={s.y} r={8} fill="transparent" />
                    <rect x={s.x - 3} y={s.y - 3} width={6} height={6} fill={own ? "#7dff9a" : "#c08cff"} stroke={nearLoot ? "#fff" : "#000"} strokeWidth={nearLoot ? 1 : 0.7} transform={`rotate(45 ${s.x} ${s.y})`} />
                  </g>
                );
              })}
            {/* 맵 전역 보스·광신도 — 지도 왼쪽 맨 위 모서리에 아이콘(점선 테 = 정해진 자리 없음) + 이름 */}
            {anyAt &&
              anyZones.map((x, i) => {
                const p = anyAt(i);
                return (
                  <g key={`any${i}`} className="radar-bosszone">
                    <circle cx={p.x} cy={p.y} r={12.5} fill="none" stroke={x.cult ? CULT_COLOR : "#e53935"} strokeWidth={1.1} strokeDasharray="3 2" />
                    {x.cult ? (
                      <g transform={`translate(${p.x} ${p.y})`}>
                        <circle r={10} fill="#24122f" stroke={CULT_COLOR} strokeWidth={1.4} />
                        <path d={HOOD_PATH} fill="#d9c6ff" />
                        <path d={HOOD_FACE} fill="#0b0610" />
                        <path d={HOOD_NECK} fill="#0b0610" />
                        <circle cx={-1.35} cy={-0.4} r={0.7} fill="#ff4d4d" />
                        <circle cx={1.35} cy={-0.4} r={0.7} fill="#ff4d4d" />
                      </g>
                    ) : (
                      <g>
                        <circle cx={p.x} cy={p.y} r={9} fill="#e53935" stroke="#3a0606" strokeWidth={1.4} />
                        <text x={p.x} y={p.y + 4.3} textAnchor="middle" fontSize={12} fill="#1c0303" fontWeight={700}>☠</text>
                      </g>
                    )}
                    <text x={p.x + 17} y={p.y + 3.5} className="radar-maplabel">{bossLabel(x.z, t, 3)}</text>
                  </g>
                );
              })}
            {/* 지역명은 보스 배지 위에(배지를 피하지 않는다 — 위 자리 잡기 참고), 열쇠 문·퀘스트 점보다는 아래 */}
            {layers.names &&
              v && v.s >= ZONE_NAME_MIN_S &&
              (doc.zones ?? []).map((z, i) => {
                const dy = zoneShown.get(i);
                if (dy === undefined) return null; // 이름표와 겹치는 지역명은 뺀다(위 이름표 자리 잡기) · 막히면 위·아래로 비킴
                const s = toScreen(z.p[0], z.p[2]);
                return <text key={`zn${i}`} x={s.x} y={s.y + dy} textAnchor="middle" className="radar-zonename">{z.name}</text>;
              })}
            {pinnedSpawns &&
              pinnedSpawns.map === slug &&
              pinnedSpawns.groups.map((g) =>
                g.pts.map((p, i) => {
                  const s = toScreen(p[0], p[2]);
                  const sf = spawnFloorTag(p, g.floors?.[i]);
                  return (
                    <g key={`kp${g.id}${i}`} onClick={() => pick({ name: `📌 ${g.name} · ${t.radarKeySpawn}${sf.name}`, p })} opacity={sf.other ? Q_OTHER_FLOOR : op(p[0], p[1], p[2])}>
                      <circle cx={s.x} cy={s.y} r={7} fill="rgba(0,0,0,0.25)" stroke={g.color} strokeWidth={1.5} strokeDasharray="3 2" />
                      <circle cx={s.x} cy={s.y} r={2.2} fill={g.color} />
                      <text x={s.x + 9} y={s.y + 3.5} fontSize={10} fontWeight={700} fill={g.color} stroke="rgba(0,0,0,0.85)" strokeWidth={2.6} paintOrder="stroke" className="key-pin-label">
                        {g.short}{sf.other ? sf.name : ""}
                      </text>
                    </g>
                  );
                })
              )}
            {keySpawns &&
              keySpawns.map === slug &&
              keySpawns.pts.map((p, i) => {
                const s = toScreen(p[0], p[2]);
                const sf = spawnFloorTag(p, keySpawns.floors?.[i]);
                return (
                  <g key={`ks${i}`} onClick={() => pick({ name: `🗝 ${t.radarKeySpawn}${sf.name}`, p })} opacity={sf.other ? Q_OTHER_FLOOR : op(p[0], p[1], p[2])}>
                    <circle cx={s.x} cy={s.y} r={7} fill="rgba(77,208,225,0.22)" stroke="#4dd0e1" strokeWidth={1.6} />
                    <circle cx={s.x} cy={s.y} r={2.2} fill="#4dd0e1" />
                    {sf.other && (
                      <text x={s.x + 9} y={s.y + 3.5} fontSize={10} fontWeight={700} fill="#4dd0e1" stroke="rgba(0,0,0,0.85)" strokeWidth={2.6} paintOrder="stroke">
                        {sf.name.replace(/^ · /, "")}
                      </text>
                    )}
                  </g>
                );
              })}
            {highlightKey &&
              doc.locks.map((x, i) => {
                if (x.key !== highlightKey) return null;
                const s = toScreen(x.p[0], x.p[2]);
                return (
                  <g key={`kl${i}`} onClick={() => pick({ name: `🔑 ${t.radarKeyDoor}${x.type === "trunk" ? " · " + t.radarLockTrunk : ""}${objFloorTail(x.p[0], x.p[1], x.p[2])}`, p: x.p })} opacity={objOther(x.p[0], x.p[1], x.p[2]) ? DIM : 1}>
                    <circle cx={s.x} cy={s.y} r={11} fill="none" stroke="#ffd34d" strokeWidth={1.6} className="radar-keyring" />
                    <rect x={s.x - 4.5} y={s.y - 4.5} width={9} height={9} fill="#ffd34d" stroke="#000" strokeWidth={0.8} transform={`rotate(45 ${s.x} ${s.y})`} />
                    {label(`kl${i}`)}
                  </g>
                );
              })}
            {friends?.map((f) => {
              if (f.x == null || f.z == null || f.at == null) return null;
              const fx = f.x, fz = f.z;
              const age = nowMs - f.at;
              if (age > FRIEND_HIDE_MS) return null;
              const s = toScreen(f.x, f.z);
              // 친구 yaw 는 라디안(방위, 내 heading 과 같은 기준) → 내 화살표와 같은 식으로 화면 각 = 방위 − eff
              const h = f.yaw == null ? null : (f.yaw * 180) / Math.PI - eff;
              const flash = f.rx != null && nowMs - f.rx < FRIEND_FLASH_MS;
              return (
                <g key={`fr-${f.mid}`} className={`radar-friend${flash ? " flash" : ""}`} opacity={age > FRIEND_DIM_MS ? 0.4 : 1} onClick={() => pick({ name: `${f.name} · ${friendAgo(age, t)}`, p: [fx, myY, fz] })}>
                  <circle cx={s.x} cy={s.y} r={12} fill="transparent" />
                  {h != null && <path d={`M ${s.x} ${s.y - 11} L ${s.x + 4.5} ${s.y - 4} L ${s.x - 4.5} ${s.y - 4} Z`} fill={f.color} stroke="#000" strokeWidth={0.8} transform={`rotate(${h} ${s.x} ${s.y})`} />}
                  <circle cx={s.x} cy={s.y} r={5.5} fill={f.color} stroke="#000" strokeWidth={1.2} className="radar-friend-dot" />
                  <text x={s.x + 8} y={s.y + 3.5} className="radar-friendlabel" style={{ fill: f.color }}>
                    {f.name} · {friendAgo(age, t)}
                  </text>
                </g>
              );
            })}
            {me && (() => {
              const s = toScreen(me.x, me.z);
              const h = heading == null ? null : heading - eff;
              const k = bigMe ? 1.4 : 1; // 더 키우거나 원을 두르면 주변을 가린다 → 면적 2배쯤(1.4배), 원 없음
              const cls = `radar-me${bigMe ? " big" : ""}`;
              return (
                <g>
                  {h == null ? (
                    <circle cx={s.x} cy={s.y} r={6 * k} className={cls} />
                  ) : (
                    <path d={`M ${s.x} ${s.y - 12 * k} L ${s.x + 8 * k} ${s.y + 8 * k} L ${s.x} ${s.y + 4 * k} L ${s.x - 8 * k} ${s.y + 8 * k} Z`} className={cls} transform={`rotate(${h} ${s.x} ${s.y})`} />
                  )}
                </g>
              );
            })()}
            {/* 퀘스트 점은 맨 마지막에 그린다 — 다른 표식·파티원·내 위치와 겹쳐도 가려지지 않게 */}
            {layers.quests &&
              questTargets.map((q, i) => {
                const s = toScreen(q.x!, q.z!);
                const id = questMarkerId(q);
                const floorText = floorLayers.length ? floorName(qFloorOf(q)) : null;
                return (
                  <g
                    key={id}
                    className="radar-quest-marker"
                    role={!interactiveQuests ? undefined : "button"}
                    tabIndex={!interactiveQuests ? undefined : 0}
                    aria-label={[q.name, floorText, q.objective].filter(Boolean).join(" · ")}
                    aria-pressed={!interactiveQuests ? undefined : questCardOpen && activeQuestId === id}
                    onPointerEnter={!interactiveQuests ? undefined : (e) => { if (e.pointerType === "mouse") setHoverQuestId(id); }}
                    onPointerLeave={!interactiveQuests ? undefined : () => setHoverQuestId((current) => current === id ? null : current)}
                    onFocus={!interactiveQuests ? undefined : () => setHoverQuestId(id)}
                    onBlur={!interactiveQuests ? undefined : () => setHoverQuestId((current) => current === id ? null : current)}
                    onClick={() => activateQuest(q)}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" && e.key !== " ") return;
                      e.preventDefault();
                      movedRef.current = false;
                      activateQuest(q);
                    }}
                  >
                    {(previewTarget === q || activeQuestId === id) && (
                      <g pointerEvents="none" fill="none">
                        <circle cx={s.x} cy={s.y} r={13} stroke="#000" strokeWidth={4} />
                        <circle cx={s.x} cy={s.y} r={13} stroke="#fff" strokeWidth={2} />
                      </g>
                    )}
                    <g opacity={q.stale ? 0.5 : 1}>
                      <circle cx={s.x} cy={s.y} r={9} fill="transparent" />
                      {/* 후보가 여러 곳인 퀘스트 아이템: 가장 가까운 곳은 꽉 찬 점 + 이름표, 나머지 후보는 속 빈 작은 점 */}
                      {q.alt ? (
                        <circle cx={s.x} cy={s.y} r={4} fill="#000" fillOpacity={0.35} stroke={q.party ? PARTY_Q_COLOR : "#f0c040"} strokeWidth={1.8} />
                      ) : (
                        <circle cx={s.x} cy={s.y} r={5} fill={q.story ? "#d6a6ff" : q.party ? PARTY_Q_COLOR : "#f0c040"} stroke="#000" strokeWidth={0.8} />
                      )}
                      {label(`q${i}`)}
                    </g>
                  </g>
                );
              })}
          </svg>
        )}
        {activeQuest && (
          <section
            className={"radar-quest-card" + (questCardOpen ? " is-open" : "")}
            aria-label={activeQuest.name}
            tabIndex={questCardOpen ? 0 : undefined}
            onPointerDown={(e) => e.stopPropagation()}
            onDoubleClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); dismissQuest(); } }}
          >
            <header>
              <strong>{activeQuest.name}</strong>
              {questCardOpen && (
                <button type="button" onClick={dismissQuest} aria-label={t.dismiss} title={t.dismiss}><Icon name="x" /></button>
              )}
            </header>
            <div className="radar-quest-meta">
              {floorLayers.length > 0 && <span>{floorName(qFloorOf(activeQuest))}</span>}
              {activeQuest.trader_name && <span>{activeQuest.trader_name}</span>}
              {activeQuest.party && <span>{t.partyQTag}</span>}
              {activeQuest.stale && <span>{t.radarStoryStale}</span>}
            </div>
            {activeQuest.objective && <p>{activeQuest.objective}</p>}
            {activeQuest.cand != null && <p>{t.radarCand.replace("{n}", String(activeQuest.cand))}</p>}
            {activeQuest.keys?.length ? <p><Icon name="key" /> {activeQuest.keys.join(", ")}</p> : null}
            {questCardOpen && questBtns?.(activeQuest, dismissQuest)}
            {questCardOpen && onToggleQuestPin && (
              <button type="button" aria-pressed={!!isQuestPinned?.(activeQuest)} onClick={() => onToggleQuestPin(activeQuest)}>
                <Icon name="pin" /> {isQuestPinned?.(activeQuest) ? t.radarUnpinQuest : t.radarPinQuest}
              </button>
            )}
          </section>
        )}
        {!doc && <div className="radar-mapmsg">{err === "nomap" ? t.radarMapNotReady : err ? t.radarMapError : t.radarMapLoading}</div>}
        {/* 지도 자료에 이름만 올라오고 그림도 탈출구도 아직 없는 새 맵 — 빈 화면 대신 알린다 */}
        {doc && !doc.img && doc.extracts.length === 0 && (doc.transits?.length ?? 0) === 0 && <div className="radar-mapmsg">{t.radarMapNotReady}</div>}
        {sizeEdit && onSize && !mini && (
          <>
            <div
              className="radar-sizeedit"
              onPointerDown={(e) => e.stopPropagation()}
              onPointerMove={(e) => e.stopPropagation()}
              onPointerUp={(e) => e.stopPropagation()}
              onClick={(e) => e.stopPropagation()}
              onDoubleClick={(e) => e.stopPropagation()}
            >
              <span className="radar-size-val" data-tool="size-val">{Math.round(shownW ?? wrapRef.current?.offsetWidth ?? 0)} × {Math.round(size)}</span>
              {onSizeReset && <button type="button" className="ghost" onClick={() => onSizeReset()} data-tool="size-reset">{t.radarMapSizeReset}</button>}
              <button type="button" onClick={() => setSizeEdit(false)} data-tool="size-done">{t.radarMapSizeDone}</button>
            </div>
            {onWidth && <div className="radar-rh r" onPointerDown={onHandleDown("r")} onPointerMove={onHandleMove} onPointerUp={onHandleUp} onPointerCancel={onHandleUp} onDoubleClick={(e) => e.stopPropagation()} data-tool="size-r" aria-hidden="true" />}
            <div className="radar-rh b" onPointerDown={onHandleDown("b")} onPointerMove={onHandleMove} onPointerUp={onHandleUp} onPointerCancel={onHandleUp} onDoubleClick={(e) => e.stopPropagation()} data-tool="size-b" aria-hidden="true" />
            {onWidth && <div className="radar-rh rb" onPointerDown={onHandleDown("rb")} onPointerMove={onHandleMove} onPointerUp={onHandleUp} onPointerCancel={onHandleUp} onDoubleClick={(e) => e.stopPropagation()} data-tool="size-rb" aria-hidden="true" />}
          </>
        )}
        <div className="radar-maptools">
          {/* 레이드 시계 — 미니맵·나란히 모드는 지도 오른쪽 위, 큰 지도에선 도구 줄 맨 앞 */}
          {!mini && raidLeft != null && clockEnd != null && <RaidClock end={clockEnd} exact={clockExact} max={clockMax} t={t} />}
          <button type="button" className={hold ? "on" : undefined} aria-pressed={hold} onClick={() => { stat("mth"); toggleHold(); }} onDoubleClick={(e) => e.stopPropagation()} title={hold ? t.radarMapHoldOn : t.radarMapHoldOff} aria-label={t.radarMapHold}><Icon name="lock" /></button>
          {view && <button type="button" onClick={() => { stat("mtc"); centerMe(); }} title={t.radarMapMe}><Icon name="target" /> {t.radarMapMe}</button>}
          <button type="button" onClick={() => { stat("mtf"); fit(); }} title={t.radarMapFit}>{t.radarMapFit}</button>
          {!headingUp && <button type="button" onClick={() => { stat("mtr"); rotate(); }} title={t.radarMapRotate} aria-label={t.radarMapRotate}><Icon name="rotate" /></button>}
        </div>
        {v && <div className="radar-mapscale">━ {scaleM}m</div>}
        {headingUp && <div className="radar-mapup">▲ {t.radarMapHeadingUp}</div>}
        {doc?.img && showImg && <div className="radar-mapcredit">{doc.img.credit}</div>}
        {mini && raidLeft != null && clockEnd != null && <div className="radar-raidclock-mini"><RaidClock end={clockEnd} exact={clockExact} max={clockMax} t={t} /></div>}
        {doc?.img && showImg && floorNow && <div className="radar-mapfloor">{floorName(floorNow)}</div>}
      </div>
      {!mini && <div className="radar-dock">
        <div className="radar-dock-top">
          {doc?.img && showImg && doc.img.layers.length > 0 && (
            <div className="radar-layers radar-floors">
              <span className="radar-kind" title={t.radarFloorKeyHint}>{t.radarFloor}</span>
              <button type="button" title={t.radarFloorKeyHint} className={`radar-chip${floor === "auto" ? " on" : ""}`} aria-pressed={floor === "auto"} onClick={() => pickFloorChip("auto")}>
                {t.radarFloorAuto}{floor === "auto" ? ` · ${floorName(floorAuto)}` : ""}
              </button>
              <button type="button" className={`radar-chip${floor === "base" ? " on" : ""}`} aria-pressed={floor === "base"} onClick={() => pickFloorChip("base")}>{t.radarFloorBase}</button>
              {doc.img.layers.map((l) => (
                <button key={l.g} type="button" title={t.radarFloorKeyHint} className={`radar-chip${floor === l.g ? " on" : ""}`} aria-pressed={floor === l.g} onClick={() => pickFloorChip(l.g)}>{floorName(l.g)}</button>
              ))}
              {floorHint && (
                <span className="radar-floorhint" data-tool="floor-key-hint">
                  {t.radarFloorKeyHint}{" "}
                  <button type="button" className="radar-planadd" onClick={() => { stat("mfo"); setFloorHint(false); window.dispatchEvent(new CustomEvent("tpo-open-settings", { detail: "map" })); }}>{t.radarFloorKeySet}</button>
                  <button type="button" className="radar-planadd" title={t.dismiss} onClick={() => { stat("mfx"); setFloorHint(false); }}>✕</button>
                </span>
              )}
            </div>
          )}
          {((doc && slug) || extraTools) && (
            <div className="radar-xtools">
              {doc && slug && (<>
              {PREP_ON && <button type="button" className={prepOpen ? "on" : undefined} aria-pressed={prepOpen} onClick={() => { if (!prepOpen) stat("rpo"); setPrepOpen((o) => !o); }} title={t.radarPrepHint} data-tool="prep">{t.radarPrep}</button>}
              {PLAN_ON && <button type="button" className={planOpen ? "on" : undefined} aria-pressed={planOpen} onClick={() => { if (!planOpen) stat("plo"); setPlanOpen((o) => !o); }} title={t.radarPlanHint} data-tool="plan">{t.radarPlan}</button>}
              {LABEL_ON && <button type="button" className={labelMode ? "on" : undefined} aria-pressed={labelMode} onClick={() => { setLabelMode((o) => !o); setLabelDraft(null); }} title={t.radarLabelHint} data-tool="label">{t.radarLabelShort}</button>}
              {onSize && (
                <button type="button" className={sizeEdit ? "on" : undefined} aria-pressed={sizeEdit} onClick={() => { if (!sizeEdit) stat("msz"); setSizeEdit((o) => !o); }} title={t.radarMapSizeHint} data-tool="size">{t.radarMapSize}</button>
              )}
              </>)}
              {layers.quests && data.map?.id && (
                <button type="button" className="radar-mini-btn" onClick={() => setPickOpen((v) => !v)} aria-expanded={pickOpen} title={t.radarManualHint}>
                  {t.radarManualBtn}
                  {manualHere ? ` · ${manualHere}` : ""} {pickOpen ? "▴" : "▾"}
                </button>
              )}
              {extraTools}
            </div>
          )}
        </div>
        <div className="radar-layers radar-markers">
          <span className="radar-group-label">{t.radarLayers}</span>
          {data.raid_side && <span className="radar-kind radar-chip-side" title={t.radarSideHint}>{data.raid_side === "scav" ? t.radarSideScav : t.radarSidePmc}</span>}
          {chip(layers.pmc, "pmc", t.radarLayerPmc, () => onToggleLayer("pmc"))}
          {chip(showScav, "scav", t.radarLayerScav, () => onToggleScav(!showScav))}
          {mine && chip(myExitsOnly, "mine", t.radarMyExits.replace("{n}", String(mine.size)), toggleMyExits)}
          {chip(layers.transits, "transit", t.radarLayerTransits, () => onToggleLayer("transits"))}
          {(doc?.switches?.length ?? 0) > 0 && chip(layers.switches, "switch", t.radarLayerSwitches, () => onToggleLayer("switches"))}
          {(doc?.btr?.length ?? 0) > 0 && chip(layers.btr, "btr", t.radarLayerBtr, () => onToggleLayer("btr"))}
          {doc?.btr_model && chip(layers.btrGuess, "btrguess", t.radarLayerBtrGuess, () => onToggleLayer("btrGuess"))}
          {bpDocs.length > 0 && chip(layers.bpdocs, "bpdocs", t.radarLayerBpDocs, () => onToggleLayer("bpdocs"), <BpDocChipIcon />)}
          {chip(layers.quests, "quest", t.radarLayerQuests, () => onToggleLayer("quests"))}
          {chip(layers.hazards, "hazard", t.radarLayerHazards, () => onToggleLayer("hazards"))}
          {chip(layers.spawns, "spawn", t.radarLayerSpawns, () => onToggleLayer("spawns"))}
          {(doc?.cultists?.length ?? 0) > 0 && chip(layers.cult, "cult", t.radarLayerCult, () => onToggleLayer("cult"))}
          {chip(layers.locks, "lock", t.radarLayerLocks, () => onToggleLayer("locks"))}
          {layers.locks && ownKeys.size > 0 && chip(myKeysOnly, "mykeys", t.radarMyKeysOnly.replace("{n}", String(ownKeys.size)), () => setMyKeysOnly((o) => !o))}
          {trailMemo.pts.length > 1 && chip(layers.trail, "trail", t.radarLayerTrail, () => onToggleLayer("trail"))}
          {((doc?.zones?.length ?? 0) > 0 || (slug && (myLabels[slug]?.length ?? 0) > 0)) && chip(layers.names, "names", t.radarLayerNames, () => onToggleLayer("names"))}
          {doc?.img && chip(showImg, "img", t.radarLayerImg, toggleImg)}
        </div>
        {LOOT_ON && (doc?.loot?.length ?? 0) > 0 && (
          <div className="radar-layers radar-lootrow">
            <span className="radar-group-label">{t.radarLootGroup}</span>
            <button type="button" className={`radar-chip${LOOT_ORDER.some((g) => lootG[g]) ? " on" : ""}`} aria-pressed={LOOT_ORDER.some((g) => lootG[g])} onClick={() => { stat("lta"); toggleAllLoot(); }} data-chip="loot-all">
              📦 {t.radarLootAll} {doc!.loot!.length}
            </button>
            {LOOT_ORDER.map((g) => {
              const n = doc!.loot!.reduce((a, x) => a + (x[3] === g ? 1 : 0), 0);
              if (!n) return null;
              const kinds = lootKinds[g] ?? [];
              const ks = kinds.map(([k]) => k);
              const shown = kinds.reduce((a, [k, c]) => a + (lootK[k] === false ? 0 : c), 0) + (n - kinds.reduce((a, [, c]) => a + c, 0));
              const many = kinds.length > 1; // 종류가 하나뿐인 묶음(서랍·재킷·캐리어)은 펼칠 것 없음
              return (
                <span key={g} className="radar-lootgrp">
                  <button type="button" className={`radar-chip${lootG[g] ? " on" : ""}`} aria-pressed={!!lootG[g]} onClick={() => { stat("lto"); toggleLootGroup(g, ks); }} data-chip={`loot-${g}`}>
                    <LootChipIcon g={g} /> {lootName(g, t)} {lootG[g] && shown < n ? `${shown}/${n}` : n}
                  </button>
                  {many && (
                    <button type="button" className={`radar-chip radar-lootmore${lootOpen === g ? " on" : ""}`} aria-expanded={lootOpen === g}
                      title={t.radarLootKinds} onClick={() => { if (lootOpen !== g) stat("ltx"); setLootOpen((o) => (o === g ? null : g)); }} data-chip={`loot-more-${g}`}>
                      {lootOpen === g ? "▴" : "▾"}
                    </button>
                  )}
                </span>
              );
            })}
          </div>
        )}
        {LOOT_ON && lootOpen && (lootKinds[lootOpen]?.length ?? 0) > 1 && (
          <div className="radar-layers radar-lootrow radar-lootkinds" data-loot-kinds={lootOpen}>
            {lootKinds[lootOpen].map(([k, c]) => {
              const on = !!lootG[lootOpen] && lootK[k] !== false;
              return (
                <button key={k} type="button" className={`radar-chip${on ? " on" : ""}`} aria-pressed={on}
                  onClick={() => { stat("ltk"); toggleLootKind(lootOpen, k, lootKinds[lootOpen].map(([x]) => x)); }} data-chip={`loot-kind-${k}`}>
                  <LootChipIcon g={lootOpen} kind={k} /> {lootLabel(k, lootOpen)} {c}
                </button>
              );
            })}
          </div>
        )}
        <div className="radar-dock-quests">
          {layers.quests && data.map?.id && pickOpen && (
            <div className="radar-manual">
                <div className="radar-pick-list">
                  <div className="radar-note">{t.radarManualHint}</div>
                  <input
                    type="search"
                    className="radar-pick-search"
                    value={pickQuery}
                    placeholder={t.radarManualSearch}
                    onChange={(e) => setPickQuery(e.target.value)}
                  />
                  {pickList === "loading" || pickList == null ? (
                    <div className="radar-note">…</div>
                  ) : (() => {
                    const qn = pickQuery.trim().toLowerCase();
                    // 직접 추가한 것 → 이 맵에 목표 있음 → 나머지(엔진이 이름순으로 줌)
                    const rows = pickList
                      .filter((q) => !qn || q.name.toLowerCase().includes(qn) || (q.trader_name ?? "").toLowerCase().includes(qn))
                      .sort((a, b) => Number(mineHere.has(b.id)) - Number(mineHere.has(a.id)) || Number(b.here) - Number(a.here));
                    if (rows.length === 0) return <div className="radar-note">{t.radarManualNone}</div>;
                    return rows.map((q) => (
                      <label key={q.id} className="radar-pick-row">
                        <input type="checkbox" checked={mineHere.has(q.id)} onChange={() => toggleManualStarted(qmKey, q.id)} />
                        <span>{q.name}</span>
                        {q.trader_name && <span className="radar-note"> · {q.trader_name}</span>}
                        {q.here && <span className="radar-pick-here">{t.radarManualHere}</span>}
                      </label>
                    ));
                  })()}
                </div>
            </div>
          )}
          {questNote && <div className="radar-note">{questNote}</div>}
          {questModeNote && <div className="radar-note">{questModeNote}</div>}
        </div>
      </div>}
      {sel && !mini && (!sel.questId || (questCardOpen && planOpen)) && (
        <div className="radar-mapsel">
          <b>{sel.name}</b>
          {sel.en && <span style={{ opacity: 0.7 }}> ({sel.en})</span>}
          {sel.sw && sel.sw.length > 0 && <> · ⚡ {sel.sw.map((w, i) => (sel.sw!.length > 1 ? `${i + 1} ` : "") + swKind(w.kind, t)).join(" → ")}</>}
          {pmcScavEx && pmcScavEx.has(sel.en ?? sel.name) && <span className="radar-note"> · {t.radarPmcScavExit}</span>}
          {sel.rules && <span className="radar-note"> · ⚠ {exRulesText(sel.rules, t)}</span>}
          {me && <> · {Math.round(dist(sel.p))}m</>}
          {me && Math.abs(sel.p[1] - myY) >= 2.5 && <> · {sel.p[1] > myY ? "▲" : "▼"}{Math.round(Math.abs(sel.p[1] - myY))}m</>}
          {sel.labelIdx != null && slug && <button type="button" className="radar-planadd" onClick={() => { saveLabels({ ...myLabels, [slug]: (myLabels[slug] ?? []).filter((_, k) => k !== sel.labelIdx) }); setSel(null); }}>{t.radarLabelDel}</button>}
          {sel.keyId && isAutoKey(sel.keyId) && ownKeys.has(sel.keyId) && <span className="radar-note"> · {t.radarMyKeyAuto}</span>}
          {/* 진행 중 퀘스트에 걸렸지만 '필수 아님' 표에 있어 자동 표시에서 뺀 열쇠 — 이유를 같이 보여 준다 */}
          {sel.keyId && !ownKeys.has(sel.keyId) && (() => { const o = data.quest_keys_optional?.find((x) => x.key === sel.keyId); return o ? <span className="radar-note"> · {t.radarKeyOptional.replace("{why}", o.why)}</span> : null; })()}
          {sel.keyId && <button type="button" className="radar-planadd" onClick={() => toggleMyKey(sel.keyId!)}>{ownKeys.has(sel.keyId) ? t.radarMyKeyOff : t.radarMyKeyOn}</button>}
          {planOpen && <button type="button" className="radar-planadd" onClick={() => addStop(sel.p, sel.name.split(" · ").slice(0, 2).join(" · "))}>＋ {t.radarPlanAdd}</button>}
        </div>
      )}
      {labelMode && !mini && slug && (
        <div className="radar-labelrow">
          {labelDraft ? (
            <>
              <input autoFocus value={labelDraft.text} maxLength={24} placeholder={t.radarLabelText} onChange={(e) => setLabelDraft({ ...labelDraft, text: e.target.value })}
                onKeyDown={(e) => { if (e.key === "Enter" && labelDraft.text.trim()) { stat("lbl"); saveLabels({ ...myLabels, [slug]: [...(myLabels[slug] ?? []), { p: labelDraft.p, text: labelDraft.text.trim() }] }); setLabelDraft(null); } }} />
              <button type="button" disabled={!labelDraft.text.trim()} onClick={() => { stat("lbl"); saveLabels({ ...myLabels, [slug]: [...(myLabels[slug] ?? []), { p: labelDraft.p, text: labelDraft.text.trim() }] }); setLabelDraft(null); }}>{t.radarLabelSave}</button>
              <button type="button" onClick={() => setLabelDraft(null)}>{t.radarLabelCancel}</button>
            </>
          ) : (
            <span>{t.radarLabelPick}</span>
          )}
        </div>
      )}
      {PREP_ON && prepOpen && !mini && slug && doc && (
        <RaidPrep
          t={t}
          mapName={doc.name}
          raidMin={doc.raid_min ?? null}
          side={data.map_source === "log" ? data.raid_side ?? null : null}
          targets={(data.targets || []).filter((x) => x.kind !== "quest" || (!x.party && !hiddenQuests.has(x.task ?? x.name)))} // 숨긴 퀘스트·파티원 퀘스트는 준비 화면·챙길 것에서 뺀다
          bosses={doc.bosses ?? []}
          mines={doc.hazards.filter((h) => h.type === "minefield" && !h.nomark).length}
          snipers={doc.hazards.filter((h) => h.type === "sniper").length}
          plans={PLAN_ON ? plans.filter((p) => p.map === slug) : []}
          planId={plan?.id ?? null}
          planKeys={planKeys}
          onPickPlan={(id) => setPlanId(id)}
          showPlans={PLAN_ON}
          rulesOf={(x) => doc.extracts.find((e) => (e.en ?? e.name) === (x.en ?? x.name))?.rules}
          rulesText={(r) => exRulesText(r, t)}
          pmcScavExits={pmcScavEx}
        />
      )}
      {PLAN_ON && planOpen && !mini && slug && (
        <PlanPanel
          t={t}
          plans={plans.filter((p) => p.map === slug)}
          plan={plan}
          done={planDone}
          hereGroup={hereGroup}
          me={planMe}
          exit={planEx}
          warns={planWarn}
          autoLeftSec={raidLeft}
          keys={planKeys}
          onSelect={setPlanId}
          onNew={() => {
            const np: LootPlan = { id: newPlanId(), map: slug, name: "", spawn: null, stops: [] };
            upPlans((o) => [...o, np]);
            setPlanId(np.id);
          }}
          onChange={(np) => {
            // 정류장을 지우거나 순서를 바꾸면 '지남' 표시도 그 정류장을 따라간다(순번만 기억하면 옆 정류장으로 옮겨 붙는다)
            if (plan && np.id === plan.id && np.stops !== plan.stops && planDone.size) setPlanDone(remapDone(plan.stops, np.stops, planDone));
            upPlans((o) => o.map((x) => (x.id === np.id ? np : x)));
          }}
          onDelete={(id) => {
            upPlans((o) => o.filter((x) => x.id !== id));
            setPlanId(null);
          }}
          onAddMe={() => me && addStop([me.x, me.y, me.z], t.radarPlanMe)}
          onImport={(np) => {
            stat("pli");
            upPlans((o) => [...o, np]);
            if (np.map === slug) setPlanId(np.id);
          }}
          onResetDone={() => setPlanDone(new Set())}
        />
      )}
    </div>
  );
}
