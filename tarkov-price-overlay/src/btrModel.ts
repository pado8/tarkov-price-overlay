// 12-14 피드백 #75 'BTR 예상 위치' — 사이드카가 보내는 맵별 노선 모델(python-core/data/btr_model.json)과 레이드 시계(경과 초)로
// 노선마다 지금 BTR 이 어디 있을지 계산한다. 노선은 레이드마다 하나지만 무엇인지 알 수 없어 노선 4개를 다 낸다(같은 자리면 묶음).
// 정차·등장 시각은 무작위 범위라 가운데 값으로 놓고, 오차(90% 범위)를 같이 낸다 — 등장 구간 폭과 지난 정차 수만큼 커진다.
// 모델은 이 PC 로그 출발 신호(381줄)로 대조 확인.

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

/** 노선 하나의 elapsed(레이드 시작 뒤 초) 시점 예상 상태. 퇴장했으면 null */
export function guessRoute(m: BtrModel, r: BtrRoute, elapsed: number): Omit<BtrGuess, "routes"> | null {
  const spawnMid = (m.spawn[0] + m.spawn[1]) / 2;
  const pauseMid = (m.pause[0] + m.pause[1]) / 2;
  const entry = m.stops[r.enter];
  if (elapsed < spawnMid) {
    return { x: entry?.x ?? 0, z: entry?.z ?? 0, state: "wait", at: r.enter, next: spawnMid - elapsed, err: guessErr(m, 0) };
  }
  let t = spawnMid;
  const drive = (leg: BtrLeg, d: number, kn: BtrPt[], k: number): Omit<BtrGuess, "routes"> | null => {
    if (elapsed < t + d) {
      const [x, z] = legPos(m, leg, knotFrac(kn, elapsed - t));
      return { x, z, state: "drive", from: leg.from, to: leg.to, next: t + d - elapsed, err: guessErr(m, k) };
    }
    t += d;
    return null;
  };
  const stop = (key: string, k: number): Omit<BtrGuess, "routes"> | null => {
    if (elapsed < t + pauseMid) {
      const s = m.stops[key];
      return { x: s?.x ?? 0, z: s?.z ?? 0, state: "stop", at: key, next: t + pauseMid - elapsed, err: guessErr(m, k) };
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

/** 모든 노선의 예상 상태 — 같은 상태·가까운 자리(12m)면 하나로 묶는다 */
export function btrGuesses(m: BtrModel, elapsed: number, mergeM = 12): BtrGuess[] {
  const out: BtrGuess[] = [];
  m.routes.forEach((r, i) => {
    const g = guessRoute(m, r, elapsed);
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
