import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/exTags.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { exTags } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
const t = { exTagNoPack: "가방X", exTagTime: "시간", exTagMin: "{n}분", exTagSolo: "솔로", exTagCard: "카드", exTagItem: "물건", exSkillStrength: "근력", radarSwLever: "레버", radarSwPower: "전원" };

test("조건이 없으면 꼬리표도 없다", () => {
  assert.equal(exTags({}, t), "");
  assert.equal(exTags({ switch: false, rules: {} }, t), "");
});

test("조건 하나씩", () => {
  assert.equal(exTags({ rules: { gear: "gps" } }, t), " (GPS)");
  assert.equal(exTags({ rules: { solo: "unsure", late_min: 10 } }, t), " (솔로?·10분)");
  assert.equal(exTags({ rules: { gear: "climb" } }, { ...t, exTagClimb: "파라코드·RR" }), " (파라코드·RR)");
  assert.equal(exTags({ rules: { gear: "nopack" } }, t), " (가방X)");
  assert.equal(exTags({ rules: { skill: { name: "Strength", level: 7 } } }, t), " (근력7)");
  assert.equal(exTags({ rules: { skill: { name: "Perception", level: 15 } } }, t), " (Perception15)");
  assert.equal(exTags({ rules: { late: true } }, t), " (시간)");
  assert.equal(exTags({ rules: { late_min: 15 } }, t), " (15분)");
  assert.equal(exTags({ rules: { need: { name: "TerraGroup Labs access keycard", n: 1 } } }, t), " (카드)");
  assert.equal(exTags({ rules: { need: { name: "Minefield map", n: 1 } } }, t), " (물건)");
});

test("여러 조건은 한 괄호에, 요금은 맨 뒤", () => {
  assert.equal(exTags({ rules: { untar: true, pay: { cur: "EUR", amount: 150 } } }, t), " (UN·€150)");
  assert.equal(exTags({ rules: { pay: { cur: "RUB", amount: 20000 } } }, t), " (₽20,000)");
});

test("확인하지 못한 조건은 물음표", () => {
  assert.equal(exTags({ rules: { solo: true, late_min: 10, unsure: true } }, t), " (솔로·10분?)");
});

test("스위치는 종류 이름으로, 순서를 모르면 번개만", () => {
  assert.equal(exTags({ switch: true, sw: [{ kind: "power" }, { kind: "lever" }, { kind: "lever" }] }, t), " (전원·레버)");
  assert.equal(exTags({ switch: true }, t), " (⚡)");
});

test("미니맵처럼 좁은 곳은 앞의 것만", () => {
  assert.equal(exTags({ switch: true, sw: [{ kind: "lever" }], rules: { untar: true, gear: "gps", pay: { cur: "EUR", amount: 150 } } }, t, 2), " (UN·GPS·…)");
});
