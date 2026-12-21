"""12-21 '필수 아님' 열쇠(data/optional_keys.json) — 진행 중 퀘스트 자동 '내 열쇠'에서 빼고, 이유는 따로 넘긴다.
실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_optional_keys.py"""
import sys

import radar

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


RED = "64f5e20652fc01298e2c61e3"  # 고기 그 이상(Beyond the Red Meat - Part 1)
BELUGA = "64ccc1fe088064307e14a6f7"  # 벨루가 식당 지배인 열쇠
OTHER = "000000000000000000000abc"  # 같은 열쇠를 꼭 쓰는 가짜 퀘스트
tasks = {
    RED: {"objectives": [{"requiredKeys": [[{"id": BELUGA}]]}], "neededKeys": [{"keys": [{"id": BELUGA}]}]},
    OTHER: {"objectives": [{"requiredKeys": [[{"id": BELUGA}], [{"id": "k2"}]]}]},
}
eq("표 읽힘 — 고기 그 이상 · 벨루가 열쇠", any(k["task"] == RED and k["key"] == BELUGA for k in radar.optional_keys()), True)
eq("고기 그 이상만 진행 중 — 자동 열쇠에서 빠짐", radar.quest_key_ids(tasks, {RED}), [])
eq("같은 열쇠를 꼭 쓰는 다른 퀘스트도 진행 중 — 남음", radar.quest_key_ids(tasks, {RED, OTHER}), sorted([BELUGA, "k2"]))
eq("이유(한국어)", radar.quest_key_optional({RED}, "ko"), [{"key": BELUGA, "task": RED, "why": "일기장이 나오는 4곳 중 잠긴 사무실 1곳에만 필요"}])
eq("모르는 언어는 영어 이유", radar.quest_key_optional({RED}, "xx")[0]["why"].startswith("only 1 of the 4"), True)
eq("진행 중이 아니면 이유 없음", radar.quest_key_optional({OTHER}, "ko"), [])
# 12-21 자료에 '선택 목표'로 표시된 목표에만 붙은 열쇠 — 표 없이 자동으로 뺀다(neededKeys 에 같이 있어도)
TELLER = "5967725e86f774601a446662"  # 흔들리는 금고원(Shaking Up the Teller)
K203, K214 = "5938504186f7740991483f30", "5780cf942459777df90dcb72"
t2 = {TELLER: {"objectives": [{"requiredKeys": [[{"id": K203}]]}, {"optional": True, "requiredKeys": [[{"id": K214}]]}],
               "neededKeys": [{"keys": [{"id": K203}, {"id": K214}]}]}}
eq("선택 목표에만 붙은 214 열쇠는 빠지고 203 은 남음", radar.quest_key_ids(t2, {TELLER}), [K203])
eq("선택 목표 열쇠의 이유", radar.quest_key_optional({TELLER}, "ko", t2), [{"key": K214, "task": TELLER, "why": "선택 목표에만 쓰여 없어도 퀘스트 완료 가능"}])
t3 = {TELLER: {"objectives": [{"requiredKeys": [[{"id": K214}]]}, {"optional": True, "requiredKeys": [[{"id": K214}]]}]}}
eq("같은 열쇠가 필수 목표에도 있으면 남음", radar.quest_key_ids(t3, {TELLER}), [K214])
eq("전수 조사 표 7줄 · 모두 4개 언어 이유", (len(radar.optional_keys()), all(all(k["why"].get(l) for l in ("ko", "en", "ru", "zh")) for k in radar.optional_keys())), (7, True))
print("전부 통과" if not fails else f"실패 {fails}")
sys.exit(1 if fails else 0)
