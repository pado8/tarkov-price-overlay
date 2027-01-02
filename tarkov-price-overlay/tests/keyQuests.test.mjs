import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const opts = { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } };
const load = async (name) => ts.transpileModule(await readFile(new URL(`../src/${name}.ts`, import.meta.url), "utf8"), opts).outputText;
const url = (code) => `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`;
const sell = url(await load("sellAdvice"));
const { mergeKeyQuests, keyVerdict } = await import(url((await load("keyQuests")).replace('"./sellAdvice"', JSON.stringify(sell))));

const row = (id, extra = {}) => ({ id, name: id, count: 1, fir: false, ...extra });
const kq = (state, quests = []) => ({ state, quests });

test("문을 여는 퀘스트는 더하고, 같은 퀘스트는 개수를 둔 채 쓰임만 붙인다", () => {
  const got = mergeKeyQuests([row("chem1")], kq("used", [
    { id: "chem1", name: "chem1", count: null, fir: false, uses: ["give"], need: "required", alts: [] },
    { id: "chem2", name: "chem2", count: null, fir: false, uses: ["open"], need: "required", alts: [] },
  ]));
  assert.deepEqual(got.map((r) => [r.id, r.count, r.uses]), [["chem2", null, ["open"]], ["chem1", 1, ["give"]]]);
});

test("답을 받기 전에는 원래 목록 그대로이고 판정도 없다", () => {
  const rows = [row("a")];
  assert.equal(mergeKeyQuests(rows, null), rows);
  assert.equal(keyVerdict([], null), null);
  assert.equal(keyVerdict([], "not_key"), null);
});

test("번호를 모르는 퀘스트도 모두 남는다", () => {
  assert.equal(mergeKeyQuests([], kq("used", [{ id: null, name: "x" }, { id: null, name: "y" }])).length, 2);
});

test("판정 — 필요 · 상황에 따라 · 끝냄", () => {
  const v = (rows, s = "used") => keyVerdict(rows, s);
  assert.deepEqual(v([{ status: "started", need: "required" }, { status: null, need: "any", alternatives: 2 }, { status: "completed", need: "required" }]), { kind: "need", left: 2, started: 1 });
  assert.equal(v([{ status: null, need: "optional" }]).kind, "maybe");
  assert.equal(v([{ status: null, need: "maybe" }, { status: "completed", need: "required" }]).kind, "maybe");
  assert.equal(v([{ status: "completed", need: "required" }, { status: "failed", need: "required" }]).kind, "done");
});

test("확인되지 않았거나 자료를 못 받았으면 '쓰지 않음'이라고 하지 않는다", () => {
  assert.equal(keyVerdict([], "none").kind, "none");
  assert.equal(keyVerdict([], "unsure").kind, "unsure");
  assert.equal(keyVerdict([], "nodata").kind, "nodata");
  assert.equal(keyVerdict([{ status: "completed" }], "nodata").kind, "nodata");
  assert.equal(keyVerdict([{ status: null }], "nodata").kind, "need");
});

test("'아무 열쇠나 팔기' 같은 목표만 있으면 필요한 열쇠가 아니다", () => {
  assert.equal(keyVerdict([{ status: null, alternatives: 105 }], "none").kind, "none");
});
