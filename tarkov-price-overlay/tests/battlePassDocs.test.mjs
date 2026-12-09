import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 12-09 배틀 패스 문서 자리(src/battlePassDocs.ts) — 원본 szepiz CC0 자료 216곳, 층 id 는 이 앱 지도 층 id.
const source = await readFile(new URL("../src/battlePassDocs.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { bpDocsForMap, BP_DOC_MAPS, BP_DOC_IDS } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
const i18n = await readFile(new URL("../src/i18n.ts", import.meta.url), "utf8");

// 맵별로 쓸 수 있는 층 id(엔진 radar.map_image_meta 의 layers[].g, 12-09 이 PC 자체 지도 기준으로 대조)
const FLOORS = {
  customs: ["Second_Floor", "Third_Floor"],
  factory: ["Second_Floor", "Third_Floor", "Basement"],
  "ground-zero": ["Second_Floor"],
  interchange: ["First_Floor", "Second_Floor"],
  lighthouse: [],
  reserve: ["Bunkers"],
  shoreline: ["Third_Floor"],
  "streets-of-tarkov": ["Second_Floor"],
  "the-lab": ["L0"],
  "the-labyrinth": [],
  woods: [],
};

test("자료: 11개 맵 216곳, 종류 8가지", () => {
  assert.deepEqual([...BP_DOC_MAPS].sort(), Object.keys(FLOORS).sort());
  const all = BP_DOC_MAPS.flatMap((m) => bpDocsForMap(m));
  assert.equal(all.length, 216);
  assert.equal(new Set(all.map((p) => p[3])).size, 8);
  for (const [, , , k] of all) assert.match(BP_DOC_IDS[k], /^[0-9a-f]{24}$/);
});

test("층: 맵마다 알려진 층 id 이거나 null(지상)", () => {
  for (const m of BP_DOC_MAPS)
    for (const [x, z, f] of bpDocsForMap(m)) {
      assert.ok(Number.isFinite(x) && Number.isFinite(z));
      assert.ok(f === null || FLOORS[m].includes(f), `${m} ${f}`);
    }
});

test("맵 변형은 원래 맵 자리, 모르는 맵·null 은 빈 목록", () => {
  assert.equal(bpDocsForMap("night-factory"), bpDocsForMap("factory"));
  assert.equal(bpDocsForMap("ground-zero-21"), bpDocsForMap("ground-zero"));
  assert.equal(bpDocsForMap("the-lab-dark"), bpDocsForMap("the-lab"));
  assert.deepEqual(bpDocsForMap("terminal"), []);
  assert.deepEqual(bpDocsForMap(null), []);
  assert.deepEqual(bpDocsForMap("__proto__"), []);
});

test("이름: 4개 언어에 종류별 이름이 모두 있음", () => {
  for (const k of Object.keys(BP_DOC_IDS)) assert.equal((i18n.match(new RegExp(`\\bbpDoc${k}: "`, "g")) || []).length, 4, k);
  assert.equal((i18n.match(/\bradarLayerBpDocs: "/g) || []).length, 4);
});
