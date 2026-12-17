"""퀘스트 한국어 보정 시험 (12-18 Silent Caliber '총성 없는 격발').

- game_screen 표는 공식 한국어가 있어도 덮는다(사용자가 게임 화면에서 본 이름).
- names·objectives 표는 공식 한국어가 없을 때만 채운다(그대로).
- 시세 카드의 '퀘스트에 필요' 이름(tarkov_json_fallback)도 같은 보정을 거친다.
- 직접 추가 퀘스트 목표의 items 는 tarkov.dev 문서처럼 id 문자열 목록(카드가 문자열만 읽음).
실행: python test_quest_ko.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import quest_ko  # noqa: E402

SC = "5c0bc91486f7746ab41857a2"
fails: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("OK  " if cond else "FAIL") + " " + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


# 1) 게임 화면 표기는 공식 값이 있어도 덮는다
ov = quest_ko.overlay({f"{SC} name": "소음기 사용법", "5936d90786f7742b1420ba5b name": "데뷔"})
check("Silent Caliber = 총성 없는 격발", ov.get(f"{SC} name") == "총성 없는 격발", repr(ov.get(f"{SC} name")))
check("다른 공식 한글은 그대로", ov.get("5936d90786f7742b1420ba5b name") == "데뷔")

# 2) 보정 표(names)는 공식 한글이 있으면 덮지 않고, 없으면 채운다
k, v = next(iter((quest_ko.table() or {}).items()))
check("보정 표: 영어만 있으면 채움", quest_ko.overlay({k: "English only"}).get(k) == v)
check("보정 표: 공식 한글 있으면 그대로", quest_ko.overlay({k: "공식 한글"}).get(k) == "공식 한글")

# 3) game_screen 키는 24자리 id + ' name' 꼴이고 값은 한글
gs = quest_ko.force_table()
check("game_screen 비어 있지 않음", bool(gs))
check("game_screen 키 모양", all(len(x) == 29 and x.endswith(" name") for x in gs), str(list(gs)))
check("game_screen 값 한글", all(quest_ko._HANGUL.search(x) for x in gs.values()))

# 4) 직접 추가 퀘스트 목표 items = 문자열 목록
mt = json.loads((Path(__file__).resolve().parent / "data" / "missing_tasks.json").read_text(encoding="utf-8"))
bad = [(tid, i) for tid, t in mt["tasks"].items() for i, o in enumerate(t.get("objectives") or [])
       if isinstance(o.get("items"), list) and not all(isinstance(x, str) for x in o["items"])]
check("직접 추가 목표 items 가 전부 문자열", not bad, str(bad[:3]))

# 5) 시세 카드 '퀘스트에 필요' 이름도 보정을 거친다(가짜 문서로)
import tarkov_json_fallback as tjf  # noqa: E402

ITEM = "5a33ca0fc4a282000d72292f"
fake_tasks = {"data": {"tasks": {SC: {"name": f"{SC} name", "normalizedName": "silent-caliber", "trader": "x",
                                      "objectives": [{"type": "giveItem", "count": 1, "items": [ITEM]}]}}}}
orig_cached, orig_locale = tjf._get_cached, tjf._get_locale
try:
    tjf._get_cached = lambda key: fake_tasks if key.endswith("/tasks") else {}
    tjf._get_locale = lambda key: {f"{SC} name": "소음기 사용법" if key.endswith("_ko") else "Silent Caliber"}
    e_ko = tjf._build_enrichments("regular", "ko", {}, {}, {})
    e_en = tjf._build_enrichments("regular", "en", {}, {}, {})
finally:
    tjf._get_cached, tjf._get_locale = orig_cached, orig_locale
nm_ko = [t.get("name") for t in (e_ko.get("tasks_for") or {}).get(ITEM, [])]
nm_en = [t.get("name") for t in (e_en.get("tasks_for") or {}).get(ITEM, [])]
check("카드(한국어) 이름 보정", nm_ko == ["총성 없는 격발"], str(nm_ko))
check("카드(영어)는 그대로", nm_en == ["Silent Caliber"], str(nm_en))

print(f"\n실패 {len(fails)}" if fails else "\n전부 통과")
sys.exit(1 if fails else 0)
