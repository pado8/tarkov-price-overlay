import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/cssScale.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { cssPixelScale } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("cssPixelScale: 화면이 모니터 배율보다 더 커져 있으면 실제 배율(창 폭 ÷ 화면 폭)", () => {
  // 모니터 150% 인데 창 폭 1560px 이 화면에는 800 으로 보이는 PC — 1.5 로 계산하면 오른쪽 23% 가 안 눌린다
  assert.equal(cssPixelScale(1560, 800, 1.5), 1.95);
});

test("cssPixelScale: 보통은 모니터 배율 그대로(반올림 차이는 무시)", () => {
  assert.equal(cssPixelScale(1000, 800, 1.25), 1.25);
  assert.equal(cssPixelScale(999, 800, 1.25), 1.25);
  assert.equal(cssPixelScale(800, 800, 1), 1);
});

test("cssPixelScale: 잴 수 없거나 말이 안 되는 값이면 모니터 배율", () => {
  assert.equal(cssPixelScale(0, 800, 1.5), 1.5);
  assert.equal(cssPixelScale(1200, 0, 1.5), 1.5);
  assert.equal(cssPixelScale(100, 8000, 1.5), 1.5);
  assert.equal(cssPixelScale(1200, 800, 0), 1.5);
});
