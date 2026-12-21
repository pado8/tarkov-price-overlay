import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 12-16 사용 통계: 미니맵 '잠깐 가리기' 키를 정한 세션은 있는데 가림(mpq) 0 — 게임 없이 판단 로직부터 확인
const source = await readFile(new URL("../src/miniPeek.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } });
const { peekStep, PEEK_OFF, PEEK_LOST_MS } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("누르고 있기: 누르면 가리고, 떼면 보인다", () => {
  const a = peekStep(PEEK_OFF, "press", "hold", true, 1000);
  assert.equal(a.hidden, true);
  assert.equal(peekStep(a, "held", "hold", true, 1500).hidden, true);
  assert.equal(peekStep(a, "release", "hold", true, 1600).hidden, false);
});
test("누르고 있기: 뗌을 놓쳐도 2초 뒤 다시 보인다", () => {
  const a = peekStep(PEEK_OFF, "press", "hold", true, 1000);
  assert.equal(peekStep(a, "tick", "hold", true, 1000 + PEEK_LOST_MS - 1).hidden, true);
  assert.equal(peekStep(a, "tick", "hold", true, 1000 + PEEK_LOST_MS + 1).hidden, false);
});
test("누를 때마다: 한 번 누르면 가리고 또 누르면 보인다", () => {
  const a = peekStep(PEEK_OFF, "press", "toggle", true, 1);
  assert.equal(a.hidden, true);
  assert.equal(peekStep(a, "press", "toggle", true, 2).hidden, false);
  assert.equal(peekStep(a, "release", "toggle", true, 3).hidden, true); // 뗌은 무시
});
test("미니맵이 안 떠 있을 때 누른 것은 가리지 않는다(이때 mpn 을 센다)", () => {
  assert.equal(peekStep(PEEK_OFF, "press", "hold", false, 1).hidden, false);
  assert.equal(peekStep(PEEK_OFF, "press", "toggle", false, 1).hidden, false);
});
test("초기화(레이드 로딩·설정 열기)는 가림을 푼다", () => {
  const a = peekStep(PEEK_OFF, "press", "toggle", true, 1);
  assert.equal(peekStep(a, "reset", "toggle", true, 2).hidden, false);
});
