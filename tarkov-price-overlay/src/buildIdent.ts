// 11-23 공식 빌드 확인 표식(bp) — 서버 기능(파티·지도 자료·백업·사이트 연동)에 '공식 빌드에서 왔다'는 짧은 값을 붙인다.
// 계산은 Rust build_proof(키는 Rust 에만 있고 웹뷰로 넘기지 않음). 키 없이 빌드한 판은 빈 값. 같은 값·같은 UTC 날짜면 다시 계산하지 않는다.
import { invoke } from "@tauri-apps/api/core";

const cache = new Map<string, { day: string; v: string }>();

export async function buildProofFor(id: string): Promise<string> {
  if (!id) return "";
  const day = new Date().toISOString().slice(0, 10);
  const c = cache.get(id);
  if (c && c.day === day) return c.v;
  let v = "";
  try {
    const r = await invoke<string>("build_proof", { installId: id });
    if (typeof r === "string") v = r;
  } catch {
    return ""; // 11-23 점검: 일시 실패는 캐시하지 않는다(전엔 그날 하루 내내 빈 값) — 키 없는 빌드의 정상 빈 값만 캐시
  }
  cache.set(id, { day, v });
  return v;
}

// 12-21 보안 점검 sec-010: 후원 확인 '처음 묶기' 전용 증명(lp) — 기기 값까지 넣어 Rust 가 계산. 엔진이 확인 서버(/check)에만 보낸다
// (bp 와 달리 /health·사이트로 안 나감). 같은 설치·같은 UTC 날짜면 다시 계산하지 않는다. 키 없는 빌드·기기 값 못 읽음 = 빈 값.
const lpCache = new Map<string, { day: string; v: string }>();
export async function licenseProofFor(id: string): Promise<string> {
  if (!id) return "";
  const day = new Date().toISOString().slice(0, 10);
  const c = lpCache.get(id);
  if (c && c.day === day) return c.v;
  try {
    const r = await invoke<string>("license_proof", { installId: id });
    const v = typeof r === "string" ? r : "";
    lpCache.set(id, { day, v });
    return v;
  } catch {
    return ""; // 일시 실패는 캐시하지 않는다
  }
}

// 파티 방 입장 주소에 붙일 값(&iid=&ver=&bp=). 웹소켓은 동기로 만들므로 App 이 미리 채워 둔다(시작 때·30분마다).
let partyIdent = "";
// 12-18 주말 점검: 앱을 다시 켤 때 파티 자동 재참가가 표식이 채워지기 전에 들어가 서버가 '옛 앱'으로 보고 '가득 참'을 보내
// 방 코드가 지워지던 것 — 첫 표식이 채워질 때 풀리는 약속을 두고 party.ts 가 잠깐 기다린다.
let identResolve: (() => void) | null = null;
const identReady = new Promise<void>((r) => (identResolve = r));
let lastGood = { iid: "", bp: "" };
export function setPartyIdent(iid: string, ver: string, bp: string): void {
  // 표식 계산이 잠깐 실패해 빈 값이 오면 같은 설치의 마지막 좋은 값을 유지(빈 bp 로 덮으면 다음 재접속이 403)
  if (!bp && lastGood.iid === iid && lastGood.bp) bp = lastGood.bp;
  if (bp) lastGood = { iid, bp };
  partyIdent = `&iid=${encodeURIComponent(iid)}&ver=${encodeURIComponent(ver)}&bp=${encodeURIComponent(bp)}`;
  identResolve?.();
  identResolve = null;
}
export const partyIdentQuery = (): string => partyIdent;
let identWaited = false;
/** 표식을 아직 한 번도 기다리지 않았고 비어 있으면 true — 기다림은 실행당 한 번뿐(키 없는 빌드는 끝내 빈 값이라 무한 대기 방지) */
export const partyIdentShouldWait = (): boolean => !partyIdent && !identWaited;
/** 표식이 채워질 때까지(최대 ms) 기다린다 — 이미 채워졌으면 바로 */
export function partyIdentReady(ms: number): Promise<void> {
  if (partyIdent) return Promise.resolve();
  return Promise.race([identReady, new Promise<void>((r) => window.setTimeout(r, ms))]).then(() => {
    identWaited = true;
  });
}
