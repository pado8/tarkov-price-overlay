import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/btrModel.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { guessRoute, btrGuesses, knotFrac, onCurve, guessErr, mmss } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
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
