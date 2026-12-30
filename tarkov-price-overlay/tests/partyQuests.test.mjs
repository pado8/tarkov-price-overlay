import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/partyQuests.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { cleanList, qMessage, nextMessage, sameModeMembers, showPayload, Q_MAX } = await import(
  `data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`
);

const id = (n) => n.toString(16).padStart(24, "0");

test("lists are validated, de-duplicated, sorted and capped", () => {
  assert.deepEqual(cleanList({ m: "pve", s: [id(2), id(1), id(2), "XYZ", 5, null] }), { m: "pve", s: [id(1), id(2)] });
  assert.equal(cleanList({ m: "arena", s: [] }), null);
  assert.equal(cleanList({ m: "pve", s: "abc" }), null);
  assert.equal(cleanList(null), null);
  assert.equal(cleanList({ m: "regular", s: Array.from({ length: 90 }, (_, i) => id(i)) }).s.length, Q_MAX);
});

test("the wire message starts with the header the server accepts for long messages", () => {
  const msg = qMessage({ m: "regular", s: Array.from({ length: 60 }, (_, i) => id(i)) });
  assert.ok(msg.startsWith('{"t":"q"'));
  assert.ok(msg.length > 1024 && msg.length <= 2304, String(msg.length));
});

test("an unchanged list is not re-sent unless a newcomer needs it", () => {
  const mine = { m: "pve", s: [id(1)] };
  const sent = qMessage(mine);
  assert.equal(nextMessage(mine, true, "", false), sent);
  assert.equal(nextMessage(mine, true, sent, false), null);
  assert.equal(nextMessage(mine, true, sent, true), sent);
  assert.equal(nextMessage({ m: "pve", s: [id(1), id(2)] }, true, sent, false), qMessage({ m: "pve", s: [id(1), id(2)] }));
});

test("nothing is sent before the own list is known", () => {
  assert.equal(nextMessage(null, true, "", true), null);
});

test("turning sharing off retracts a previously sent list exactly once", () => {
  const sent = qMessage({ m: "pve", s: [id(1)] });
  const empty = qMessage({ m: "pve", s: [] });
  assert.equal(nextMessage({ m: "pve", s: [id(1)] }, false, sent, false), empty);
  assert.equal(nextMessage({ m: "pve", s: [id(1)] }, false, empty, false), null);
  assert.equal(nextMessage({ m: "pve", s: [id(1)] }, false, empty, true), null);
  assert.equal(nextMessage({ m: "pve", s: [id(1)] }, false, "", true), null); // 보낸 적이 없으면 아무것도 안 보낸다
});

test("only same-mode members who shared a list are compared", () => {
  const mine = { m: "pve", s: [id(1)] };
  const friends = { b: { m: "pve", s: [id(1)] }, a: { m: "pve", s: [] }, c: { m: "regular", s: [id(1)] } };
  assert.deepEqual(sameModeMembers(mine, friends), [{ mid: "a", s: [] }, { mid: "b", s: [id(1)] }]);
  assert.deepEqual(sameModeMembers(null, friends), []);
});

test("지도에 얹을 파티원 퀘스트: 같은 모드·목록 있는 사람만, 끄면 빈 목록과 빈 표식", () => {
  const a = "a".repeat(24), b = "b".repeat(24);
  const mine = { m: "regular", s: [a] };
  const friends = { m2: { m: "regular", s: [b] }, m1: { m: "regular", s: [a, b] }, m3: { m: "pve", s: [b] }, m4: { m: "regular", s: [] } };
  const p = showPayload(mine, friends, true);
  assert.deepEqual(p.members, [{ mid: "m1", s: [a, b] }, { mid: "m2", s: [b] }]);
  assert.equal(p.m, "regular");
  assert.match(p.sig, /^2-[0-9a-z]+$/);
  assert.equal(showPayload(mine, friends, true).sig, p.sig); // 같은 입력 = 같은 표식
  assert.notEqual(showPayload(mine, { ...friends, m2: { m: "regular", s: [a] } }, true).sig, p.sig); // 목록이 바뀌면 표식도
  assert.deepEqual(showPayload(mine, friends, false), { m: "regular", members: [], sig: "" });
  assert.deepEqual(showPayload(null, friends, true), { m: "regular", members: [], sig: "" }); // 내 목록을 모르면 모드를 못 맞춘다
  assert.deepEqual(showPayload({ m: "pve", s: [] }, { x: { m: "regular", s: [a] } }, true), { m: "pve", members: [], sig: "" });
});
