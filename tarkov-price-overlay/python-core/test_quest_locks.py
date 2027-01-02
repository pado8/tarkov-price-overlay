"""퀘스트를 깨야 열리는 제작·현금 판매·교환과 에디션 전용 제작이 조회 응답까지 실리는지(네트워크 없이).
실행: PYTHONUTF8=1 .venv/Scripts/python.exe test_quest_locks.py"""
import sys

import tarkov_api as api
import tarkov_json_fallback as fb

fails = 0


def check(name, ok):
    global fails
    print("OK  " if ok else "FAIL", name)
    fails += not ok


DATA = {
    "regular/items": {"data": {"items": {
        "A": {"name": "A n", "shortName": "A s", "types": [], "buyFromTrader": [
            {"trader": "T", "priceRUB": 10, "minTraderLevel": 2, "taskUnlock": "Q1"},
            {"trader": "T", "priceRUB": 12, "minTraderLevel": 3}]},
        "B": {"name": "B n", "shortName": "B s", "types": []}}}},
    "regular/traders": {"data": {"T": {"name": "T n"}}},
    "regular/tasks": {"data": {"tasks": {"Q1": {"id": "Q1", "name": "Q1 name", "trader": "T", "objectives": []}}}},
    "regular/barters": {"data": []},
    "regular/hideout": {"data": {}},
    "regular/crafts": {"data": [
        {"station": "S", "level": 1, "duration": 60, "taskUnlock": "Q1", "requiredItems": [{"item": "A", "count": 1}], "productItem": {"item": "B", "count": 1}},
        {"station": "S", "level": 1, "duration": 60, "gameEditions": ["edge_of_darkness"], "requiredItems": [{"item": "A", "count": 1}], "productItem": {"item": "B", "count": 2}}]},
}
LOC = {"A n": "Item A", "B n": "Item B", "A s": "A", "B s": "B", "T n": "Mechanic", "Q1 name": "Market play"}
fb._get_cached = lambda p: DATA.get(p, {"data": {}})
fb._get_locale = lambda p: LOC
got = fb.fetch_catalog("en", "regular")
items = {i["id"]: i for i in got[0]}
a = api._build_cache_entry(items["A"], {})
b = api._build_cache_entry(items["B"], {})
Q = {"id": "Q1", "name": "Market play"}
check("현금 판매: 잠긴 것만 퀘스트가 붙음", [x["task_unlock"] for x in a["buy_for"]] == [Q, None])
check("재료인 제작: 퀘스트", [x["task_unlock"] for x in a["crafts_using"]] == [Q, None])
check("만드는 제작: 퀘스트", [x["task_unlock"] for x in b["crafts_for"]] == [Q, None])
check("에디션 전용", [x["editions"] for x in b["crafts_for"]] == [None, ["edge_of_darkness"]])

import main  # noqa: E402

old = {**a, "crafts_using": [{k: v for k, v in c.items() if k not in ("task_unlock", "editions")} for c in a["crafts_using"]],
       "buy_for": [{k: v for k, v in c.items() if k != "task_unlock"} for c in a["buy_for"]]}
r = main._build_response("Item A", a, "regular", lang="en")
check("응답: 제작·판매에 퀘스트와 모드별 상태", r.crafts_using[0].task_unlock.id == "Q1" and set(r.buy_for[0].task_unlock.status_by_mode) == {"pvp", "pve", "season"} and r.buy_for[1].task_unlock is None)
r = main._build_response("Item A", old, "regular", lang="en")
check("새 칸이 없는 옛 저장 시세도 오류 없음", r.crafts_using[0].task_unlock is None and r.buy_for[0].task_unlock is None)
print("전부 통과" if not fails else f"실패 {fails}")
sys.stdout.flush()
import os  # noqa: E402

os._exit(1 if fails else 0)
