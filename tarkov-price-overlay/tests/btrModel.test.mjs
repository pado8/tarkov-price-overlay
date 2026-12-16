import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/btrModel.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { guessRoute, btrGuesses, knotFrac, onCurve, guessErr, mmss, departOffsets, syncRoute, syncRoutes, btrRange } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
const data = JSON.parse(await readFile(new URL("../python-core/data/btr_model.json", import.meta.url), "utf8"));
const woods = data.maps.woods;
const streets = data.maps["streets-of-tarkov"];
const lh = data.maps.lighthouse;
const mid = (a) => (a[0] + a[1]) / 2;

/** 노선의 첫 출발(첫 정류장 정차가 끝나는) 시각 — 레이드 시작 뒤 초 */
function firstDepart(m, r) {
  for (let e = 0; e < 3000; e++) {
    const g = guessRoute(m, r, e);
    if (g?.state === "drive" && g.from === r.stops[0]) return e;
  }
  return null;
}

test("세 맵 모델이 있다(노선 4개씩)", () => {
  for (const m of [woods, streets, lh]) assert.equal(m.routes.length, 4);
});

test("등장 전에는 진입 지점에서 기다림", () => {
  const g = guessRoute(woods, woods.routes[0], 60);
  assert.equal(g.state, "wait");
  assert.equal(g.at, woods.routes[0].enter);
  assert.ok(Math.abs(g.next - (mid(woods.spawn) - 60)) < 1e-6);
});

test("진입 주행 중엔 진입 지점과 첫 정류장 사이 도로 위", () => {
  const r = woods.routes[0];
  const g = guessRoute(woods, r, mid(woods.spawn) + r.drive.enter / 2);
  assert.equal(g.state, "drive");
  assert.equal(g.to, r.stops[0]);
  const a = woods.stops[r.enter], b = woods.stops[r.stops[0]];
  const minX = Math.min(a.x, b.x) - 60, maxX = Math.max(a.x, b.x) + 60;
  assert.ok(g.x >= minX && g.x <= maxX, `x ${g.x}`);
});

test("첫 정류장 도착 직후엔 그 정류장 정차", () => {
  const r = woods.routes[0];
  const g = guessRoute(woods, r, mid(woods.spawn) + r.drive.enter + 1);
  assert.equal(g.state, "stop");
  assert.equal(g.at, r.stops[0]);
  assert.equal(woods.stops[g.at].name, "USEC Checkpoint");
});

test("첫 출발 시각이 이 PC 로그 중앙값과 2분 안(삼림 27:31·시내 30:44·등대 37:20 남음)", () => {
  const want = { woods: [woods, 35 * 60 - (27 * 60 + 31)], streets: [streets, 40 * 60 - (30 * 60 + 44)], lh: [lh, 40 * 60 - (37 * 60 + 20)] };
  for (const [name, [m, e]] of Object.entries(want)) {
    const ds = m.routes.map((r) => firstDepart(m, r));
    assert.ok(ds.some((d) => d != null && Math.abs(d - e) <= 120), `${name} ${ds} vs ${e}`);
  }
});

test("오차는 정차가 늘수록 커진다", () => {
  assert.ok(guessErr(woods, 0) < guessErr(woods, 5));
  assert.equal(guessErr(woods, 0), Math.round(1.645 * Math.sqrt(((woods.spawn[1] - woods.spawn[0]) ** 2) / 12)));
});

test("같은 자리 노선은 묶는다(삼림 USEC 출발 노선 셋)", () => {
  const gs = btrGuesses(woods, mid(woods.spawn) + 10);
  const total = gs.reduce((n, g) => n + g.routes.length, 0);
  assert.equal(total, 4);
  assert.ok(gs.some((g) => g.routes.length >= 3), JSON.stringify(gs.map((g) => g.routes)));
});

test("레이드 끝까지 계산이 멈추지 않고 좌표가 숫자", () => {
  for (const m of [woods, streets, lh]) {
    for (let e = 0; e <= m.minutes * 60; e += 7) {
      for (const g of btrGuesses(m, e)) assert.ok(Number.isFinite(g.x) && Number.isFinite(g.z) && g.next >= 0);
    }
  }
});

test("곡선·진행표 보간", () => {
  assert.deepEqual(onCurve([[0, 0], [10, 0], [10, 10]], 0.75), [10, 5]);
  assert.equal(knotFrac([[0, 0], [10, 0.5], [20, 1]], 15), 0.75);
  assert.equal(knotFrac([[0, 0], [10, 1]], 99), 1);
  assert.equal(mmss(125), "2:05");
});

// 12-16 출발 신호로 맞추기·범위 — 사용자 'btr 예상과 달랐어'
/** 노선 r 이 등장 S 초에 나왔을 때(정차 가운데 값) 출발 시각들 중 idx 번째들 */
const depsOf = (m, r, S, idx) => idx.map((i) => S + departOffsets(m, r)[i][0]);

test("출발 시각표: 늘어나기만 하고 정차 수가 1씩 는다", () => {
  for (const m of [woods, streets, lh]) for (const r of m.routes) {
    const o = departOffsets(m, r);
    assert.ok(o.length >= 2);
    o.forEach(([c, k], i) => { if (i) { assert.ok(c > o[i - 1][0]); assert.equal(k, o[i - 1][1] + 1); } });
  }
});

test("신호가 없으면 맞추기 없음 · 예전과 같은 예상", () => {
  assert.equal(syncRoutes(streets, []), null);
  assert.deepEqual(btrGuesses(streets, 900, 12, null), btrGuesses(streets, 900));
});

test("신호 3개(등장 380초 노선 2) → 노선 2 가 남고 등장 시각·오차가 맞는다", () => {
  const r = streets.routes[1];
  const deps = depsOf(streets, r, 380, [1, 2, 3]);
  const sy = syncRoute(streets, r, deps);
  assert.ok(sy && Math.abs(sy.spawn - 380) <= 1, JSON.stringify(sy));
  assert.equal(sy.hits, 3);
  const all = syncRoutes(streets, deps);
  assert.ok(all[1] && all[1].hits === 3);
  // 신호 바로 뒤 오차는 맞추기 전보다 작다
  const el = deps[2] + 5;
  const before = guessRoute(streets, r, el).err;
  const after = guessRoute(streets, r, el, all[1]).err;
  assert.ok(after < before / 2, `${after} < ${before}/2`);
});

test("안 맞는 노선은 빠진다(가장 많이 맞는 노선만)", () => {
  const r = streets.routes[1];
  const all = syncRoutes(streets, depsOf(streets, r, 380, [0, 1, 2, 3, 4]));
  const top = Math.max(...all.map((x) => (x ? x.hits : 0)));
  assert.equal(top, 5);
  all.forEach((x) => assert.ok(x === false || x.hits === top));
  // 빠진 노선은 예상 표식에서도 빠진다
  const shown = new Set(btrGuesses(streets, 1500, 12, all).flatMap((g) => g.routes));
  all.forEach((x, i) => assert.equal(shown.has(i + 1), x !== false));
});

test("어떤 노선과도 안 맞는 신호는 무시(원래대로)", () => {
  assert.equal(syncRoutes(streets, [5]), null); // 등장도 전인 5초
});

test("범위 길: 오차만큼 앞뒤 자리 · 오차 0 이면 한 점", () => {
  const r = streets.routes[0];
  const el = 1200;
  const g = guessRoute(streets, r, el);
  const pts = btrRange(streets, r, el, g.err);
  assert.ok(pts.length > 2);
  const one = btrRange(streets, r, el, 0);
  assert.equal(one.length, 1);
  assert.deepEqual(one[0], [g.x, g.z]);
});
