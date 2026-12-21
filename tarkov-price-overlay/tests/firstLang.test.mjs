import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/firstLang.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { pickUiLang } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("Windows display language picks the first-run UI language", () => {
  assert.deepEqual(pickUiLang(["ko-KR", "ko"]), { lang: "ko", os: "ko" });
  assert.deepEqual(pickUiLang(["en-US", "en"]), { lang: "en", os: "en" });
  assert.deepEqual(pickUiLang(["en-GB"]), { lang: "en", os: "en" });
  assert.deepEqual(pickUiLang(["ru-RU", "ru"]), { lang: "ru", os: "ru" });
  assert.deepEqual(pickUiLang(["zh-CN"]), { lang: "zh", os: "zh" });
  assert.deepEqual(pickUiLang(["zh-TW"]), { lang: "zh", os: "zh" });
  assert.deepEqual(pickUiLang(["de-DE", "en-US"]), { lang: "en", os: "de" });
  assert.deepEqual(pickUiLang(["ja-JP"]), { lang: "en", os: "ja" });
});

test("Russian-speaking countries get Russian, Ukrainian gets English", () => {
  for (const l of ["be-BY", "kk-KZ", "ky-KG", "uz-UZ", "tg-TJ"]) assert.equal(pickUiLang([l]).lang, "ru", l);
  assert.equal(pickUiLang(["uk-UA"]).lang, "en");
});

test("only the first (OS) language counts", () => {
  assert.equal(pickUiLang(["en-US", "ko-KR"]).lang, "en");
  assert.equal(pickUiLang(["ko-KR", "en-US"]).lang, "ko");
});

test("unknown or empty list keeps the old default (Korean)", () => {
  assert.deepEqual(pickUiLang([]), { lang: "ko", os: "" });
  assert.deepEqual(pickUiLang(undefined), { lang: "ko", os: "" });
  assert.deepEqual(pickUiLang(["", "  "]), { lang: "ko", os: "" });
  assert.equal(pickUiLang(["x-invalid!!"]).os.length <= 3, true);
});
