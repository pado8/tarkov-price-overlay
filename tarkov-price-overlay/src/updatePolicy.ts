import { cmpVersion } from "./version";

// latest.json 을 받아 무엇을 할지 정한다(1.4.3). 새 요청은 없다 — 원래 받던 파일의 칸 두 개만 더 본다.
//   rollout : 0~100. 새 버전을 이만큼의 설치에만 먼저 보인다. 없거나 이상하면 100(모두).
//   rollback: [{ from, to, sig }]. from 버전을 쓰는 사람에게 to 로 되돌리기를 권한다. sig 는 배포 서명 키로 만든 것(update_cache.rs 가 확인).
export type UpdateDecision =
  | { kind: "none" }
  | { kind: "held"; rollout: number } // 새 버전은 있지만 아직 이 설치 차례가 아님
  | { kind: "update" }
  | { kind: "rollback"; sig: string };

/** 설치 번호 + 버전으로 0~99. 같은 설치는 한 버전 안에서 늘 같은 값이고(비율을 올리면 더해지기만), 버전이 바뀌면 순서가 섞인다. */
export function rolloutBucket(installId: string, version: string): number {
  let h = 0x811c9dc5;
  for (const c of `${installId.toLowerCase()}|${version}`) {
    h ^= c.charCodeAt(0);
    h = Math.imul(h, 0x01000193);
  }
  // 끝 글자만 다른 입력이 이웃 값으로 몰리지 않게 한 번 더 섞는다
  h ^= h >>> 16;
  h = Math.imul(h, 0x85ebca6b);
  h ^= h >>> 13;
  return (h >>> 0) % 100;
}

export function decideUpdate(o: {
  current: string;
  offered: string;
  raw: unknown;
  installId: string;
  /** 직접 '지금 확인'을 눌렀거나, 최소 버전에 걸렸거나, 이미 받아 둔 버전이면 비율을 보지 않는다 */
  skipRollout: boolean;
}): UpdateDecision {
  const raw = (o.raw && typeof o.raw === "object" ? o.raw : {}) as Record<string, unknown>;
  const d = cmpVersion(o.offered, o.current);
  if (d === 0) return { kind: "none" };
  if (d < 0) {
    const list = Array.isArray(raw.rollback) ? raw.rollback : [];
    const hit = list.find((x) => x && x.from === o.current && x.to === o.offered && typeof x.sig === "string" && x.sig);
    return hit ? { kind: "rollback", sig: hit.sig } : { kind: "none" };
  }
  const r = raw.rollout;
  const rollout = typeof r === "number" && Number.isFinite(r) && r >= 0 && r <= 100 ? r : 100;
  if (o.skipRollout || rolloutBucket(o.installId, o.offered) < rollout) return { kind: "update" };
  return { kind: "held", rollout };
}
