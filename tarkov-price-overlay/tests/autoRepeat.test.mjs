import { test } from "node:test";
import assert from "node:assert/strict";
import { AUTO_REPEAT_MAX_MS, skipRepeat } from "../src/autoRepeat.ts";

const prev = { sig: "s", item: "Salewa", lang: "ko", mode: "regular", at: 1000, left: false };
const now = { same: true, lang: "ko", mode: "regular", at: 2000, cardUp: true, cardItem: "Salewa" };

test("같은 물건 위에서 움직이면 건너뛴다", () => {
  assert.equal(skipRepeat(prev, now), true);
  assert.equal(skipRepeat({ ...prev, left: true }, now), true); // 카드가 아직 떠 있으면 떠났다 와도 그대로
});
test("다른 툴팁이거나 읽은 적이 없으면 조회한다", () => {
  assert.equal(skipRepeat(prev, { ...now, same: false }), false);
  assert.equal(skipRepeat(null, now), false);
});
test("카드가 다른 물건으로 바뀌었으면 조회한다", () => {
  assert.equal(skipRepeat(prev, { ...now, cardItem: "AI-2" }), false);
  assert.equal(skipRepeat(prev, { ...now, cardItem: null }), false);
});
test("카드가 숨겨졌으면 떠났다 돌아왔을 때만 조회한다", () => {
  assert.equal(skipRepeat(prev, { ...now, cardUp: false }), true);
  assert.equal(skipRepeat({ ...prev, left: true }, { ...now, cardUp: false }), false);
});
test("언어·모드가 바뀌었거나 오래됐으면 조회한다", () => {
  assert.equal(skipRepeat(prev, { ...now, lang: "en" }), false);
  assert.equal(skipRepeat(prev, { ...now, mode: "pve" }), false);
  assert.equal(skipRepeat(prev, { ...now, at: prev.at + AUTO_REPEAT_MAX_MS + 1 }), false);
});
