// 12-14 피드백 #75 'BTR 예상 위치' — 사이드카가 보내는 맵별 노선 모델(python-core/data/btr_model.json)과 레이드 시계(경과 초)로
// 노선마다 지금 BTR 이 어디 있을지 계산한다. 노선은 레이드마다 하나지만 무엇인지 알 수 없어 노선 4개를 다 낸다(같은 자리면 묶음).
// 정차·등장 시각은 무작위 범위라 가운데 값으로 놓고, 오차(90% 범위)를 같이 낸다 — 등장 구간 폭과 지난 정차 수만큼 커진다.
// 모델은 이 PC 로그 출발 신호(381줄)로 대조 확인.
// 12-16 사용자 'btr 예상과 달랐어'(시내 실측: 가운데 값 하나로 그려 오차 ±2.5분 = 정류장 한 칸) → 둘 다 넣음:
//  ① 출발 신호로 맞추기(syncRoutes) — 로그에 BTR 출발 신호가 찍히면 노선마다 신호와 맞는 등장 시각만 남겨 그 가운데로 그리고,
//     신호와 안 맞는 노선은 뺀다. 오차는 남은 등장 시각 폭 + 마지막 신호 뒤 정차 수만큼만.
//  ② 범위(btrRange) — 표식 하나 대신 오차만큼 앞뒤로 BTR 이 있을 수 있는 길을 흐리게 그린다(앞·지금·다음 정류장).

export type BtrPt = [number, number];
export type BtrLeg = { from: string; to: string; s: string; rev: boolean };
export type BtrRoute = {
  id: string;
  enter: string;
  exit: string;
  stops: string[];
  laps: number;
  legs: { enter: BtrLeg; lap: BtrLeg[]; exit: BtrLeg };
  drive: { enter: number; firstLap: number[]; lap: number[]; exit: number };
  knots: { enter: BtrPt[]; firstLap: BtrPt[][]; lap: BtrPt[][]; exit: BtrPt[] };
};
export type BtrModel = {
  minutes: number;
  chance: number; // 나올 확률(%)
  spawn: [number, number]; // 레이드 시작 뒤 등장 구간(초)
  pause: [number, number]; // 정류장 정차(초)
  warn: number;
  stops: Record<string, { x: number; z: number; name: string | null }>; // name null = 맵 밖 진입·퇴장 지점
  routes: BtrRoute[];
  splines: Record<string, { len: number; c: BtrPt[] }>;
};

export type BtrGuess = {
  routes: number[]; // 1부터(같은 자리에 겹친 노선들)
  x: number;
  z: number;
  state: "wait" | "drive" | "stop";
  at?: string; // stop: 정류장 키 · wait: 진입 지점 키
  from?: string; // drive
  to?: string;
  next: number; // 초 — wait: 등장까지 · stop: 출발까지 · drive: 도착까지
  err: number; // 초 — 90% 범위의 반
};

const cumCache = new WeakMap<BtrPt[], number[]>();

function cum(c: BtrPt[]): number[] {
  let a = cumCache.get(c);
  if (!a) {
    a = [0];
    for (let i = 1; i < c.length; i++) a.push(a[i - 1] + Math.hypot(c[i][0] - c[i - 1][0], c[i][1] - c[i - 1][1]));
    cumCache.set(c, a);
  }
  return a;
}

/** 곡선 위 f(0~1, 길이 비율) 지점 */
export function onCurve(c: BtrPt[], f: number): BtrPt {
  if (c.length === 0) return [0, 0];
  if (c.length === 1) return c[0];
  const a = cum(c);
  const want = Math.max(0, Math.min(1, f)) * a[a.length - 1];
  let i = 1;
  while (i < a.length - 1 && a[i] < want) i++;
  const seg = a[i] - a[i - 1] || 1;
  const u = (want - a[i - 1]) / seg;
  return [c[i - 1][0] + (c[i][0] - c[i - 1][0]) * u, c[i - 1][1] + (c[i][1] - c[i - 1][1]) * u];
}

/** 진행표 [[초, 길이 비율]] 에서 t 초의 비율 */
export function knotFrac(kn: BtrPt[], t: number): number {
  if (!kn.length) return 0;
  if (t <= kn[0][0]) return kn[0][1];
  for (let i = 1; i < kn.length; i++) {
    if (t <= kn[i][0]) {
      const span = kn[i][0] - kn[i - 1][0] || 1;
      return kn[i - 1][1] + ((kn[i][1] - kn[i - 1][1]) * (t - kn[i - 1][0])) / span;
    }
  }
  return kn[kn.length - 1][1];
}

function legPos(m: BtrModel, leg: BtrLeg, f: number): BtrPt {
  const sp = m.splines[leg.s];
  if (sp && sp.c.length) return onCurve(sp.c, leg.rev ? 1 - f : f);
  const a = m.stops[leg.from];
  const b = m.stops[leg.to];
  if (!a || !b) return [0, 0];
  return [a.x + (b.x - a.x) * f, a.z + (b.z - a.z) * f];
}

/** 90% 범위의 반(초): 등장 구간(균등) + 정차 k 번(각각 균등) 의 분산 합 */
export function guessErr(m: BtrModel, k: number): number {
  const ws = m.spawn[1] - m.spawn[0];
  const wp = m.pause[1] - m.pause[0];
  return Math.round(1.645 * Math.sqrt((ws * ws) / 12 + (k * wp * wp) / 12));
}

const SYNC_TOL0 = 12; // 초 — 신호 시각·주행 시간 자체의 어긋남

/** 출발 신호로 맞춘 노선 시간표 — spawn: 맞춘 등장 시각, sd: 남은 등장 시각의 표준편차(초), k: 마지막 신호 때까지 지난 정차 수 */
export type BtrSync = { spawn: number; sd: number; k: number; hits: number };

function syncErr(m: BtrModel, sy: BtrSync, k: number): number {
  const wp = m.pause[1] - m.pause[0];
  // 신호 시각·주행 시간 자체의 어긋남(SYNC_TOL0)은 늘 남긴다 — 신호 직후 '±0:00' 처럼 지나치게 확신하지 않게
  return Math.round(Math.sqrt(1.645 * 1.645 * (sy.sd * sy.sd + (Math.max(0, k - sy.k) * wp * wp) / 12) + SYNC_TOL0 * SYNC_TOL0));
}

/** 노선 하나의 elapsed(레이드 시작 뒤 초) 시점 예상 상태. 퇴장했으면 null. sy 가 있으면 신호로 맞춘 등장 시각·오차 */
export function guessRoute(m: BtrModel, r: BtrRoute, elapsed: number, sy?: BtrSync | null): Omit<BtrGuess, "routes"> | null {
  const spawnMid = sy ? sy.spawn : (m.spawn[0] + m.spawn[1]) / 2;
  const pauseMid = (m.pause[0] + m.pause[1]) / 2;
  const errOf = (k: number) => (sy ? syncErr(m, sy, k) : guessErr(m, k));
  const entry = m.stops[r.enter];
  if (elapsed < spawnMid) {
    return { x: entry?.x ?? 0, z: entry?.z ?? 0, state: "wait", at: r.enter, next: spawnMid - elapsed, err: errOf(0) };
  }
  let t = spawnMid;
  const drive = (leg: BtrLeg, d: number, kn: BtrPt[], k: number): Omit<BtrGuess, "routes"> | null => {
    if (elapsed < t + d) {
      const [x, z] = legPos(m, leg, knotFrac(kn, elapsed - t));
      return { x, z, state: "drive", from: leg.from, to: leg.to, next: t + d - elapsed, err: errOf(k) };
    }
    t += d;
    return null;
  };
  const stop = (key: string, k: number): Omit<BtrGuess, "routes"> | null => {
    if (elapsed < t + pauseMid) {
      const s = m.stops[key];
      return { x: s?.x ?? 0, z: s?.z ?? 0, state: "stop", at: key, next: t + pauseMid - elapsed, err: errOf(k) };
    }
    t += pauseMid;
    return null;
  };
  let g = drive(r.legs.enter, r.drive.enter, r.knots.enter, 0);
  if (g) return g;
  let k = 0;
  const n = r.stops.length;
  for (let lap = 0; lap < r.laps; lap++) {
    for (let i = 0; i < n; i++) {
      k++;
      g = stop(r.stops[i], k);
      if (g) return g;
      const first = lap === 0;
      g = drive(r.legs.lap[i], (first ? r.drive.firstLap : r.drive.lap)[i], (first ? r.knots.firstLap : r.knots.lap)[i] ?? [], k);
      if (g) return g;
    }
  }
  k++;
  g = stop(r.stops[0], k);
  if (g) return g;
  return drive(r.legs.exit, r.drive.exit, r.knots.exit, k);
}

/** 노선의 출발 시각들 — [등장 뒤 초, 그때까지 지난 정차 수](정차는 가운데 값) */
export function departOffsets(m: BtrModel, r: BtrRoute): [number, number][] {
  const pauseMid = (m.pause[0] + m.pause[1]) / 2;
  const out: [number, number][] = [];
  let t = r.drive.enter;
  let k = 0;
  for (let lap = 0; lap < r.laps; lap++) {
    for (let i = 0; i < r.stops.length; i++) {
      k++;
      t += pauseMid;
      out.push([t, k]);
      t += (lap === 0 ? r.drive.firstLap : r.drive.lap)[i] ?? 0;
    }
  }
  k++;
  out.push([t + pauseMid, k]);
  return out;
}

/** 출발 시각 목록(레이드 시작 뒤 초)으로 노선 하나의 시간표를 맞춘다 — 마지막 신호를 '어느 정류장 출발'로 놓고(등장 구간 안),
 * 앞 신호들과의 간격이 노선의 출발 간격과 맞는 정류장을 고른다. 신호 사이 정차 수만큼만 흔들림을 허용해 판 시작부터 쌓인 흔들림이 없다.
 * 맞는 자리가 여럿이면 등장 가운데에 가까운 것으로 그리고 그 폭을 오차(sd)로. 맞는 신호가 하나도 없으면 null */
export function syncRoute(m: BtrModel, r: BtrRoute, deps: number[]): BtrSync | null {
  if (!deps.length) return null;
  const offs = departOffsets(m, r);
  const wp = m.pause[1] - m.pause[0];
  const tolN = (n: number) => Math.max(SYNC_TOL0, 1.645 * Math.sqrt((Math.max(1, n) * wp * wp) / 12));
  const last = deps[deps.length - 1];
  const mid = (m.spawn[0] + m.spawn[1]) / 2;
  let best = 0;
  let cand: { S: number; k: number }[] = [];
  offs.forEach(([c, k], j) => {
    const S = last - c;
    const tS = tolN(k);
    if (S < m.spawn[0] - tS || S > m.spawn[1] + tS) return; // 등장 구간 밖
    let hits = 1;
    for (const d of deps.slice(0, -1)) {
      const gap = last - d;
      if (offs.slice(0, j).some(([c2, k2]) => Math.abs(c - c2 - gap) <= tolN(k - k2))) hits++;
    }
    if (hits > best) {
      best = hits;
      cand = [];
    }
    if (hits === best) cand.push({ S, k });
  });
  if (!best || !cand.length) return null;
  cand.sort((a, b) => Math.abs(a.S - mid) - Math.abs(b.S - mid));
  const ss = cand.map((c) => c.S);
  const mean = ss.reduce((a, b) => a + b, 0) / ss.length;
  const sd = Math.sqrt(ss.reduce((a, b) => a + (b - mean) * (b - mean), 0) / ss.length);
  return { spawn: cand[0].S, sd, k: cand[0].k, hits: best };
}

/** 모든 노선 맞추기 — deps 가 있으면 가장 많이 맞는 노선들만 남긴다(맞춘 시간표 · 안 맞는 노선은 false). deps 가 없으면 null */
export function syncRoutes(m: BtrModel, deps: number[]): (BtrSync | false)[] | null {
  if (!deps.length) return null;
  const sy = m.routes.map((r) => syncRoute(m, r, deps));
  const top = Math.max(0, ...sy.map((x) => x?.hits ?? 0));
  if (top <= 0) return null; // 어느 노선과도 안 맞음 — 신호를 믿지 않고 원래대로
  return sy.map((x) => (x && x.hits === top ? x : false));
}

/** 오차만큼 앞뒤로 BTR 이 있을 수 있는 길(지도 좌표 점들) — 4초 간격, 같은 자리는 하나로 */
export function btrRange(m: BtrModel, r: BtrRoute, elapsed: number, err: number, sy?: BtrSync | null, step = 4): BtrPt[] {
  const pts: BtrPt[] = [];
  for (let e = elapsed - err; e <= elapsed + err + 1e-6; e += step) {
    const g = guessRoute(m, r, e, sy);
    if (!g || g.state === "wait") continue;
    const p: BtrPt = [g.x, g.z];
    const l = pts[pts.length - 1];
    if (!l || Math.hypot(l[0] - p[0], l[1] - p[1]) > 0.5) pts.push(p);
  }
  return pts;
}

/** 모든 노선의 예상 상태 — 같은 상태·가까운 자리(12m)면 하나로 묶는다. sync = syncRoutes 결과(false 노선은 뺌) */
export function btrGuesses(m: BtrModel, elapsed: number, mergeM = 12, sync?: (BtrSync | false)[] | null): BtrGuess[] {
  const out: BtrGuess[] = [];
  m.routes.forEach((r, i) => {
    if (sync && sync[i] === false) return;
    const g = guessRoute(m, r, elapsed, sync ? (sync[i] as BtrSync) : null);
    if (!g) return;
    const same = out.find((o) => o.state === g.state && Math.hypot(o.x - g.x, o.z - g.z) <= mergeM);
    if (same) {
      same.routes.push(i + 1);
      same.next = Math.min(same.next, g.next);
      same.err = Math.max(same.err, g.err);
    } else out.push({ routes: [i + 1], ...g });
  });
  return out;
}

/** 초 → 'm:ss' */
export function mmss(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
