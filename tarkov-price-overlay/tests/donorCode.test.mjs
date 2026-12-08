import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// 후원 창 '송금 메모용 코드' — 다른 곳(후원 확인 쪽)에서 같은 설치 ID 로 같은 코드를 내야 하므로 값이 바뀌면 안 된다
const source = await readFile(new URL("../src/donorCode.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 } });
const { donorCode } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("the same install id always gives the same 8-character code (case-insensitive)", async () => {
  assert.equal(await donorCode("00000000-0000-4000-8000-00000000000a"), "P2HQ-CQE9");
  assert.equal(await donorCode("00000000-0000-4000-8000-00000000000A"), "P2HQ-CQE9");
  assert.equal(await donorCode("6f1c2a9e-3b7d-4e21-9a5c-0d8e7f6a5b4c"), "WMDQ-8QF8");
  assert.equal(await donorCode("ffffffff-ffff-4fff-bfff-ffffffffffff"), "7WED-9PY2");
});

test("codes use only the 32 unambiguous characters in the form XXXX-XXXX", async () => {
  for (let i = 0; i < 50; i++) {
    const c = await donorCode(`test-${i}`);
    assert.match(c, /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/, c);
  }
});
