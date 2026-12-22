import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const js = async (f) =>
  ts.transpileModule(await readFile(new URL(`../src/${f}`, import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
  }).outputText;
const url = (s) => `data:text/javascript;base64,${Buffer.from(s).toString("base64")}`;
const { decideUpdate, rolloutBucket } = await import(
  url((await js("updatePolicy.ts")).replace('"./version"', JSON.stringify(url(await js("version.ts")))))
);
const d = (o) => decideUpdate({ current: "1.4.3", offered: "1.4.4", raw: {}, installId: "a", skipRollout: false, ...o });
const ids = Array.from({ length: 5000 }, (_, i) => `${i.toString(16).padStart(8, "0")}-0000-4000-8000-000000000000`);

test("비율 칸이 없거나 이상하면 모두에게", () => {
  for (const raw of [undefined, null, {}, { rollout: "10" }, { rollout: -1 }, { rollout: 101 }, { rollout: NaN }])
    assert.equal(d({ raw }).kind, "update");
});
test("0 = 아무도, 100 = 모두, 직접 확인은 비율을 안 본다", () => {
  assert.ok(ids.every((installId) => d({ installId, raw: { rollout: 0 } }).kind === "held"));
  assert.ok(ids.every((installId) => d({ installId, raw: { rollout: 100 } }).kind === "update"));
  assert.equal(d({ raw: { rollout: 0 }, skipRollout: true }).kind, "update");
});
test("비율이 실제 비율과 맞고, 올리면 더해지기만 한다", () => {
  const got = (p) => new Set(ids.filter((installId) => d({ installId, raw: { rollout: p } }).kind === "update"));
  const [a, b] = [got(10), got(50)];
  assert.ok(Math.abs(a.size / 50 - 10) < 2, `${a.size / 50}%`);
  assert.ok(Math.abs(b.size / 50 - 50) < 3, `${b.size / 50}%`);
  assert.ok([...a].every((x) => b.has(x)));
});
test("버전이 바뀌면 먼저 받는 사람이 섞인다", () => {
  const first = ids.filter((i) => rolloutBucket(i, "1.4.4") < 10);
  const again = first.filter((i) => rolloutBucket(i, "1.4.5") < 10).length / first.length;
  assert.ok(again < 0.2, `${again}`);
});
test("낮은 버전은 내 버전에 대한 허가가 있을 때만 되돌리기", () => {
  const rb = [{ from: "1.4.3", to: "1.4.2", sig: "s" }];
  assert.deepEqual(d({ offered: "1.4.2", raw: { rollback: rb } }), { kind: "rollback", sig: "s" });
  assert.equal(d({ offered: "1.4.2" }).kind, "none");
  assert.equal(d({ current: "1.4.4", offered: "1.4.2", raw: { rollback: rb } }).kind, "none");
  assert.equal(d({ offered: "1.4.1", raw: { rollback: rb } }).kind, "none");
  assert.equal(d({ offered: "1.4.2", raw: { rollback: [null, { from: "1.4.3", to: "1.4.2" }] } }).kind, "none");
  assert.equal(d({ offered: "1.4.3" }).kind, "none");
});
