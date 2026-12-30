import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 퀘스트 번호가 옮겨 갔을 때 저장해 둔 표시를 새 번호로 고치기(src/questIdRename.ts)
const source = await readFile(new URL("../src/questIdRename.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } });
const { renameIdLists, renameIdRows, renameIdList, applyQuestIdRename } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

const MAP = { old1: "new1", old2: "new2" };
const store = (init) => {
  const m = new Map(Object.entries(init));
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => void m.set(k, v), dump: () => Object.fromEntries(m) };
};

test("모드별 목록: 옛 번호만 바꾸고, 새 번호가 이미 있으면 하나로", () => {
  assert.deepEqual(renameIdLists({ pvp: ["old1", "x", "new1"], season: ["old2"] }, MAP), { pvp: ["new1", "x"], season: ["new2"] });
  assert.equal(renameIdLists({ pvp: ["x", "new1"] }, MAP), null);
  assert.equal(renameIdLists(null, MAP), null);
  assert.equal(renameIdLists(["old1"], MAP), null);
});

test("항목 목록: 이름은 그대로 두고 번호만, 겹치면 먼저 것만", () => {
  assert.deepEqual(renameIdRows([{ id: "old1", name: "가" }, { id: "y", name: "나" }], MAP), [{ id: "new1", name: "가" }, { id: "y", name: "나" }]);
  assert.deepEqual(renameIdRows([{ id: "new1", name: "새" }, { id: "old1", name: "옛" }], MAP), [{ id: "new1", name: "새" }]);
  assert.equal(renameIdRows([{ id: "y", name: "나" }], MAP), null);
  assert.equal(renameIdRows({}, MAP), null);
});

test("번호 목록", () => {
  assert.deepEqual(renameIdList(["a", "old2"], MAP), ["a", "new2"]);
  assert.equal(renameIdList(["a"], MAP), null);
});

test("저장값: 세 칸을 고치고 고친 칸만 알려 준다 · 다시 돌리면 바뀌는 것이 없다", () => {
  const s = store({
    "tarkov.manualQuestStarted": JSON.stringify({ pvp: ["old1"] }),
    "tarkov.manualQuestDone": JSON.stringify({ season: ["old2", "k"], pve: [] }),
    "tarkov.radar.hiddenQuests": JSON.stringify([{ id: "z", name: "다" }]),
    other: JSON.stringify(["old1"]),
  });
  assert.deepEqual(applyQuestIdRename(s, MAP), ["tarkov.manualQuestStarted", "tarkov.manualQuestDone"]);
  assert.deepEqual(JSON.parse(s.dump()["tarkov.manualQuestDone"]), { season: ["new2", "k"], pve: [] });
  assert.deepEqual(JSON.parse(s.dump()["tarkov.manualQuestStarted"]), { pvp: ["new1"] });
  assert.equal(s.dump().other, JSON.stringify(["old1"]));
  assert.deepEqual(applyQuestIdRename(s, MAP), []);
});

test("저장값: 다른 칸을 더해 고칠 수 있고, 깨진 값·빈 표는 건드리지 않는다", () => {
  const s = store({ extra: JSON.stringify(["old1"]), "tarkov.manualQuestDone": "{깨짐" });
  assert.deepEqual(applyQuestIdRename(s, MAP, { extra: renameIdList }), ["extra"]);
  assert.equal(s.dump()["tarkov.manualQuestDone"], "{깨짐");
  assert.deepEqual(applyQuestIdRename(s, {}), []);
  assert.deepEqual(applyQuestIdRename(s, null), []);
});
