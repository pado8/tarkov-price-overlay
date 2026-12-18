"""gunsmith.py 단위 테스트 — 네트워크 없이 load_from_dict 로 주입해 for_item 결과를 본다.
실행: PYTHONIOENCODING=utf-8 .venv\\Scripts\\python.exe test_gunsmith.py
"""
from __future__ import annotations

import sys

import gunsmith

FAILS = 0


def check(name: str, cond: bool) -> None:
    global FAILS
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        FAILS += 1


doc = {
    "updated": "2026-10-27",
    "items": {
        "mag1": [
            {"q": "Gunsmith - AKM", "k": "건스미스 - AKM", "t": "req", "w": "AKM"},
            {"q": "Gunsmith Master - Part 5", "k": "건스미스 마스터 - 파트 5", "t": "req", "w": "AKMN"},
            {"q": "Gunsmith - AKM", "k": "건스미스 - AKM", "t": "ex", "w": "AKM"},
            {"q": "Gunsmith - AKM", "k": "건스미스 - AKM", "t": "ex", "w": "AKM"},  # 중복은 한 번만
        ],
        "laser1": [{"q": "Gunsmith - MP-133", "k": "건스미스 - MP-133", "t": "ex", "w": ""}],
        "bad": "not-a-list",
    },
}

n = gunsmith.load_from_dict(doc)
check("주입: 리스트가 아닌 항목은 버리고 2개 적재", n == 2)

rows = gunsmith.for_item("mag1", "ko")
check("한국어 이름으로 나옴", rows and rows[0]["quest"].startswith("건스미스"))
check("필수가 먼저, 예시가 뒤", [r["kind"] for r in rows] == ["req", "req", "ex"])
check("같은 (퀘스트·종류·무기) 중복 제거", len(rows) == 3)
check("무기 이름 전달", rows[0]["weapon"] == "AKM")

rows_en = gunsmith.for_item("mag1", "en")
check("영어 모드는 영문 퀘스트 이름", rows_en[0]["quest"].startswith("Gunsmith"))

check("빈 무기는 None", gunsmith.for_item("laser1", "ko")[0]["weapon"] is None)
check("모르는 아이템은 빈 목록", gunsmith.for_item("nope", "ko") == [])
check("None 아이템은 빈 목록", gunsmith.for_item(None, "ko") == [])
check("상태에 항목 수", gunsmith.status()["items"] == 2)
w = gunsmith.for_weapon("AKM", "ko")
check("무기 이름으로 건스미스 퀘스트(중복 없이)", [r["quest"] for r in w] == ["건스미스 - AKM"] and w[0]["kind"] == "weapon")
check("다른 무기 이름은 따로", [r["quest"] for r in gunsmith.for_weapon("AKMN", "en")] == ["Gunsmith Master - Part 5"])
check("모르는 무기는 빈 목록", gunsmith.for_weapon("Saiga", "ko") == [] and gunsmith.for_weapon(None, "ko") == [])
# 12-18 주말 점검: ru 조회는 short name 이 러시아어(АКМ)라 영어 w(AKM)와 안 맞았다 → 아이템 id 로 영어 short name
gunsmith._gun_short_en.clear()
gunsmith._gun_short_en["akm_id"] = "AKM"
check("ru 이름(АКМ)도 아이템 id 로 건스미스 퀘스트", [r["quest"] for r in gunsmith.for_weapon("АКМ", "ru", "akm_id")] == ["Gunsmith - AKM"])
check("id 를 모르면 이름 비교만(ru 이름은 빈 목록)", gunsmith.for_weapon("АКМ", "ru", "other_id") == [])

print("\n" + ("전부 통과" if FAILS == 0 else f"{FAILS}건 실패"))
sys.exit(1 if FAILS else 0)
