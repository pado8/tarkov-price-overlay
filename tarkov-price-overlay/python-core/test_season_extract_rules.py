"""시즌 모드 탈출구 조건: 자료(data/season_extract_rules.json)에 적힌 탈출구에만 조건이 붙고,
비어 있는 칸은 빠지며, 일반·PVE 지도에는 붙지 않는다. 자료에 없는 맵·탈출구에는 아무것도 안 붙는다.
캐시 자료가 없으면 건너뜀."""
import extract_current as E
import radar as R

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


def clear():
    with R._data_lock:
        R._map_cache.clear()


try:
    base = R.map_features("customs", "en", "regular")
    assert base and base.get("extracts")
except Exception as e:  # noqa: BLE001
    print("건너뜀 — 지도 자료 없음:", repr(e))
    raise SystemExit(0)

real_rules = E.season_rules("customs")
eq("실린 자료: 게임 화면으로 확인한 세관 두 곳", real_rules, {E.norm("Dorms V-Ex"): {"untar": True}, E.norm("Crossroads"): {"untar": True}})
clear()
doc = R.map_features("customs", "en", "pvp-season")
eq("실린 자료가 시즌 세관 지도에 붙음", sorted(x["en"] for x in doc["extracts"] if x.get("rules")), ["Crossroads", "Dorms V-Ex"])
eq("자료에 없는 맵은 조건 없음", E.season_rules("woods"), {})

names = [x["en"] for x in base["extracts"]]
a, b, c = names[0], names[1], names[2]
E._season_rules = None
real_path = E._data_path
import json
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp()) / "season_extract_rules.json"
tmp.write_text(json.dumps({"maps": {"customs": [
    {"name": a, "untar": True, "late_min": 20, "solo": None, "skill": None, "gear": None, "pay": None},
    {"name": b, "untar": False, "solo": True, "skill": {"name": "Strength", "level": 10}, "pay": {"cur": "EUR", "amount": 150}},
    {"name": c, "untar": None, "late_min": None, "solo": False, "skill": None, "gear": "", "pay": None},
    {"name": "No Such Extract", "untar": True},
]}}), encoding="utf-8")
E._data_path = lambda name="extracts_ours.json": tmp if name == "season_extract_rules.json" else real_path(name)
try:
    clear()
    doc = R.map_features("customs", "en", "pvp-season")
    got = {x["en"]: x.get("rules") for x in doc["extracts"]}
    eq("조건 붙음(값 있는 칸만)", got[a], {"untar": True, "late_min": 20})
    eq("여러 칸", got[b], {"solo": True, "skill": {"name": "Strength", "level": 10}, "pay": {"cur": "EUR", "amount": 150}})
    eq("전부 빈 줄은 조건 없음", got[c], None)
    eq("조건 있는 탈출구 수", sum(1 for v in got.values() if v), 2)
    clear()
    eq("일반 모드 지도에는 안 붙음", [x["en"] for x in R.map_features("customs", "en", "regular")["extracts"] if x.get("rules")], [])
    clear()
    eq("PVE 지도에도 안 붙음", [x["en"] for x in R.map_features("customs", "en", "pve")["extracts"] if x.get("rules")], [])
finally:
    E._data_path = real_path
    E._season_rules = None
    clear()
print("실패", fails)
raise SystemExit(1 if fails else 0)
