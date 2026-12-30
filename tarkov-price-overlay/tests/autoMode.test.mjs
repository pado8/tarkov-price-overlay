import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 시세 모드를 게임 모드에 맞추기(src/autoMode.ts)
const source = await readFile(new URL("../src/autoMode.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } });
const { loadAutoMode, followTarget, manualPickTurnsOff, AUTO_MODE_KEY } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("기본은 켬, 끈 것만 끔", () => {
  const data = {};
  globalThis.localStorage = { getItem: (k) => (k in data ? data[k] : null) };
  assert.equal(loadAutoMode(), true);
  data[AUTO_MODE_KEY] = "true";
  assert.equal(loadAutoMode(), true);
  data[AUTO_MODE_KEY] = "false";
  assert.equal(loadAutoMode(), false);
  globalThis.localStorage = { getItem: () => { throw new Error("막힘"); } };
  assert.equal(loadAutoMode(), true);
  delete globalThis.localStorage;
});

test("응답이 맞춰 조회했다고 할 때만 설정을 바꾼다", () => {
  assert.equal(followTarget({ mode_followed_from: "regular", live_game_mode: "pve" }, "regular"), "pve");
  assert.equal(followTarget({ mode_followed_from: null, live_game_mode: "pve" }, "regular"), null, "맞춰 조회하지 않음");
  assert.equal(followTarget({ mode_followed_from: "regular", live_game_mode: null }, "regular"), null, "게임 모드 모름");
  assert.equal(followTarget({ mode_followed_from: "regular", live_game_mode: "pve" }, "pve"), null, "이미 그 모드");
  assert.equal(followTarget({ mode_followed_from: "regular", live_game_mode: "pve" }, "pvp-season"), null, "그 사이 설정이 바뀜");
  assert.equal(followTarget(null, "regular"), null);
});

test("직접 고른 모드가 게임 모드와 다르면 맞추기를 끈다", () => {
  assert.equal(manualPickTurnsOff(true, "regular", "pvp-season"), true);
  assert.equal(manualPickTurnsOff(true, "pvp-season", "pvp-season"), false, "게임과 같은 모드를 고름");
  assert.equal(manualPickTurnsOff(true, "regular", null), false, "게임 모드 모름");
  assert.equal(manualPickTurnsOff(false, "regular", "pve"), false, "이미 꺼져 있음");
});

test("되돌리기는 원래 모드로 다시 조회해 카드 가격까지 되돌린다", async () => {
  const app = await readFile(new URL("../src/App.tsx", import.meta.url), "utf8");
  assert.match(app, /dailyAdd\("gmr"\)[^\n]*\r?\n\s*if \(result\.item_name\) void lookupByName\(result\.item_name, result\.item_id, autoSwitch\.from\);/);
  assert.match(app, /follow_live_mode: !undoTo && loadAutoMode\(\)/, "되돌리는 조회는 다시 자동으로 바뀌면 안 된다");
});
