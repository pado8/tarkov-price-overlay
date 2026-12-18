import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/uiReset.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } });
const { resetUiSettings, SNAPSHOT_KEY } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

class MemStore {
  constructor(init = {}) { this.m = new Map(Object.entries(init)); }
  get length() { return this.m.size; }
  key(i) { return [...this.m.keys()][i] ?? null; }
  getItem(k) { return this.m.has(k) ? this.m.get(k) : null; }
  setItem(k, v) { this.m.set(k, String(v)); }
  removeItem(k) { this.m.delete(k); }
}

test("설정 초기화는 설치 번호·통계 키를 남기고 나머지 앱 설정만 지운다(12-19 app-077)", () => {
  const s = new MemStore({
    "tarkov.installId": "iid", "tarkov.statsConsent": "1", "tarkov.statsNoticeShown": "1",
    "tarkov.stats.queue": "[]", "tarkov.stats.daily": "{}",
    "tarkov.captureRegion": "{\"lang\":\"ru\"}", "tarkov.hotkey": "F2", "tarkov.wideMode": "{}",
  });
  assert.equal(resetUiSettings(s, 123), 3);
  assert.deepEqual([...s.m.keys()].sort(), ["tarkov.crashResetSnapshot", "tarkov.installId", "tarkov.stats.daily", "tarkov.stats.queue", "tarkov.statsConsent", "tarkov.statsNoticeShown"]);
  const snap = JSON.parse(s.getItem(SNAPSHOT_KEY));
  assert.equal(snap.at, 123);
  assert.equal(snap.all["tarkov.hotkey"], "F2"); // 지우기 전 값이 사본에 남음
});

test("두 번 눌러도 사본 키는 지우지 않고 새로 덮는다", () => {
  const s = new MemStore({ "tarkov.installId": "iid", "tarkov.x": "1" });
  resetUiSettings(s, 1);
  assert.equal(resetUiSettings(s, 2), 0);
  assert.equal(JSON.parse(s.getItem(SNAPSHOT_KEY)).at, 2);
  assert.equal(s.getItem("tarkov.installId"), "iid");
});
