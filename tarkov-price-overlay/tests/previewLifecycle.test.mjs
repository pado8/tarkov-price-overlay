import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const read = (file) => readFile(new URL(file, import.meta.url), "utf8");
const { outputText } = ts.transpileModule(await read("../src/previewLifecycle.ts"), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
});
const { createPreviewLifecycle } = await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));

test("capture markers stay out of startup and use a standalone page", async () => {
  const { app } = JSON.parse(await read("../src-tauri/tauri.conf.json"));
  const page = await read("../public/preview.html");
  for (const label of ["preview-primary", "preview-ground", "preview-anchor"]) {
    const window = app.windows.find(w => w.label === label);
    assert.equal(window.create, false);
    assert.equal(window.visible, false);
    assert.equal(window.focus, false);
    assert.equal(window.url, "preview.html?window=" + label);
    assert.ok(page.includes("." + label));
  }
});

test("reopening during creation destroys the stale windows before preparing new ones", async () => {
  const commands = [];
  let finish;
  const lifecycle = createPreviewLifecycle(async (command) => {
    commands.push(command);
    if (commands.length === 1) await new Promise(resolve => { finish = resolve; });
  });
  const close = lifecycle.open();
  const first = lifecycle.ready();
  await Promise.resolve();
  close();
  assert.equal(await lifecycle.ready(), false);
  lifecycle.open();
  assert.deepEqual(commands, ["prepare_previews"]);
  finish();
  assert.equal(await first, false);
  assert.equal(await lifecycle.ready(), true);
  assert.deepEqual(commands, ["prepare_previews", "destroy_previews", "prepare_previews"]);
});

test("synchronous close skips creation and allows the next editor session", async () => {
  const commands = [];
  const lifecycle = createPreviewLifecycle(async command => { commands.push(command); });
  lifecycle.open()();
  lifecycle.open();
  assert.equal(await lifecycle.ready(), true);
  assert.deepEqual(commands, ["destroy_previews", "prepare_previews"]);
});
