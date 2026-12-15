import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 12-15 미니맵 시작 배율 — 맵별 값이 없으면 120m(다른 맵의 30m 물려받기 금지), 있으면 그 값, 큰 지도는 전처럼 마지막 배율
const source = await readFile(new URL("../src/mapSpan.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } });
const { startSpan } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
const S = (saved, hasMap, mini, lastBig = 300) => startSpan(saved, hasMap, mini, lastBig, 30, 2000, 120);

test("미니맵: 맵별 값이 없는 맵은 120m (마지막에 쓴 30m 를 물려받지 않음)", () => {
  assert.deepEqual(S(undefined, true, true, 30), [120, false]);
  assert.deepEqual(S(null, true, true), [120, false]);
  assert.deepEqual(S("abc", true, true), [120, false]);
});
test("미니맵: 그 맵에 저장한 값이 있으면 그 값(사용자가 30m 로 줄인 맵은 30m)", () => {
  assert.deepEqual(S(65, true, true), [65, true]);
  assert.deepEqual(S(30, true, true), [30, true]);
  assert.deepEqual(S("80", true, true), [80, true]);
});
test("미니맵: 맵을 아직 모르면 120m", () => {
  assert.deepEqual(S(65, false, true), [120, false]);
});
test("범위 밖 저장값은 30~2000 으로 자름 · 0·음수는 저장 안 된 것으로", () => {
  assert.deepEqual(S(5, true, true), [30, true]);
  assert.deepEqual(S(99999, true, true), [2000, true]);
  assert.deepEqual(S(0, true, true), [120, false]);
  assert.deepEqual(S(-10, true, true), [120, false]);
});
test("큰 지도: 맵별 값이 없으면 전처럼 마지막 배율, 있으면 그 값", () => {
  assert.deepEqual(S(undefined, true, false, 450), [450, false]);
  assert.deepEqual(S(700, true, false, 450), [700, true]);
});
