import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 배틀 패스 문서 자리(src/battlePassDocs.ts) — 처음 목록 216곳(원본 szepiz CC0 자료) + 시즌 2 에 더한 자리, 층 id 는 이 앱 지도 층 id.
const source = await readFile(new URL("../src/battlePassDocs.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { bpDocsForMap, BP_DOC_MAPS, BP_DOC_IDS, BP_DOC_S2_COUNT } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
const i18n = await readFile(new URL("../src/i18n.ts", import.meta.url), "utf8");

// 맵별로 쓸 수 있는 층 id(엔진 radar.map_image_meta 의 layers[].g)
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

// 맵별 처음 목록의 자리 수(그 뒤가 시즌 2 에 더한 자리)
const FIRST = { customs: 19, factory: 22, "ground-zero": 19, interchange: 29, lighthouse: 17, reserve: 15, shoreline: 9, "streets-of-tarkov": 16, "the-lab": 22, "the-labyrinth": 29, woods: 19 };

test("자료: 11개 맵, 처음 216곳 + 시즌 2 에 더한 60곳, 종류 8가지", () => {
  assert.deepEqual([...BP_DOC_MAPS].sort(), Object.keys(FLOORS).sort());
  const all = BP_DOC_MAPS.flatMap((m) => bpDocsForMap(m));
  assert.equal(BP_DOC_S2_COUNT, 60);
  assert.equal(all.length, 216 + BP_DOC_S2_COUNT);
  assert.equal(new Set(all.map((p) => p[3])).size, 8);
  // 더한 자리는 처음 목록과 겹치지 않는다(같은 맵에서 6m 안에 처음 목록의 자리가 없다)
  for (const m of BP_DOC_MAPS) {
    const pins = bpDocsForMap(m);
    const first = pins.slice(0, pins.length - (pins.length - FIRST[m]));
    for (const [x, z] of pins.slice(FIRST[m])) assert.ok(!first.some(([a, b]) => Math.hypot(a - x, b - z) < 6), `${m} ${x},${z}`);
  }
  for (const [, , , k] of all) assert.match(BP_DOC_IDS[k], /^[0-9a-f]{24}$/);
});

test("해안선: 맵 북쪽 끝(z 약 -395)을 크게 벗어난 자리가 없다", () => {
  for (const [x, z] of bpDocsForMap("shoreline")) assert.ok(z > -430, `${x},${z}`);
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
test("미니맵: 큰 지도에서 켠 층이 미니맵에도 나온다", async () => {
  const map = await readFile(new URL("../src/RadarMap.tsx", import.meta.url), "utf8");
  assert.match(map, /const bpDocs = bpDocsForMap\(slug\);/);
  assert.match(map, /\{layers\.bpdocs &&\s+bpDocs\.map\(/);
  // 미니맵이라고 층 자료를 비우거나(mini ? [] : …) 층 그리기를 막는(layers.x && !mini) 코드가 없다
  assert.ok(!/\bmini\s*\?\s*(\[\]|null|undefined|\{\})\s*:/.test(map));
  assert.ok(!/!mini\s*\?[^:;\n]*:\s*(\[\]|null|undefined)/.test(map));
  const drawn = [...map.matchAll(/\{([^{}\n]*\blayers\.\w+[^{}\n]*)&&\s*$/gm)].map((m) => m[1]).filter((c) => !/data\.map\?\.id/.test(c));
  assert.ok(drawn.length >= 5, `층 그리기 ${drawn.length}곳`);
  for (const c of drawn) assert.ok(!/\bmini\b/.test(c), c);
});
