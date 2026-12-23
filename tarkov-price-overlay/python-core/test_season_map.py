"""시즌 모드 지도 문서: 시즌 문서에만 있는 탈출구를 더하고, 손으로 찍은 보스 표가 있는 맵에서도
표를 만든 뒤 생긴 보스(표 어느 맵에도 없는 코드)는 게임 자료로 더해 보인다. 일반·PVE 문서는 그대로.
캐시 자료가 없으면 건너뜀."""
import copy
import sys

import radar as R

real_doc = R._doc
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
    base = (real_doc("regular/maps") or {}).get("maps") or {}
    key = next((k for k, x in base.items() if x.get("normalizedName") == "customs"), None)
    if not key or "customs" not in (R.boss_user_doc().get("maps") or {}):
        print("건너뜀 — 지도 자료 없음")
        sys.exit(0)
    season = copy.deepcopy(base)
    cm = season[key]
    pos = cm["extracts"][0]["position"]
    cm["extracts"].append({"id": "qa-season-extract", "name": "qa_season_extract", "faction": "pmc", "switches": [],
                           "position": {"x": pos["x"] + 5, "y": pos["y"], "z": pos["z"] + 5}, "outline": [], "top": None, "bottom": None})
    sl = next(s for b in cm["bosses"] for s in b.get("spawnLocations") or [] if s.get("positions"))
    cm["bosses"].append({"mob": "bossQaNew", "spawnChance": 0.3, "escorts": [],
                         "spawnLocations": [{"spawnKey": "QaNewZone", "name": "QaNewZone", "chance": 1, "positions": sl["positions"]}]})

    def fake(path):
        if path == "pvp-season/maps":
            return {"maps": season}
        if path.startswith("pvp-season/maps_"):
            return {"qa_season_extract": "QA Season Extract", "bossQaNew": "QA New Boss"}
        return real_doc(path)

    R._doc = fake
    clear()
    reg = R.map_features("customs", "en")
    pve = R.map_features("customs", "en", "pve")
    sea = R.map_features("customs", "en", "pvp-season")

    def names(d):
        return sorted(e.get("en") or "" for e in d["extracts"])

    def bosses(d):
        return sorted({b["name"] for z in d["bosses"] for b in z["bosses"]})

    eq("일반 문서에는 시즌 탈출구 없음", "QA Season Extract" in names(reg), False)
    eq("PVE 문서에는 시즌 탈출구 없음", "QA Season Extract" in names(pve), False)
    eq("시즌 문서 = 일반 탈출구 + 시즌 것 하나", names(sea), sorted(names(reg) + ["QA Season Extract"]))
    eq("일반 문서에는 새 보스 없음", "QA New Boss" in bosses(reg), False)
    eq("시즌 문서 보스 = 표의 보스 + 새 보스", bosses(sea), sorted(bosses(reg) + ["QA New Boss"]))
    eq("표로 찍은 구역은 그대로(개수)", len([z for z in sea["bosses"] if not any(b["name"] == "QA New Boss" for b in z["bosses"])]), len(reg["bosses"]))
    eq("새 보스 확률", [b["chance"] for z in sea["bosses"] for b in z["bosses"] if b["name"] == "QA New Boss"][:1], [0.3])
    eq("모드별로 따로 캐시", R.map_features("customs", "en") is reg and R.map_features("customs", "en", "pvp-season") is sea, True)

    # 시즌 문서가 일반과 같으면(지금 실제 자료) 탈출구·보스가 일반 문서와 같다
    season2 = copy.deepcopy(base)
    R._doc = lambda path: {"maps": season2} if path == "pvp-season/maps" else real_doc(path)
    clear()
    same = R.map_features("customs", "en", "pvp-season")
    eq("시즌 문서가 같으면 탈출구 같음", names(same), names(reg))
    eq("시즌 문서가 같으면 보스 구역 같음", same["bosses"], reg["bosses"])

    # 시즌 문서를 못 받으면 일반 문서 그대로
    R._doc = lambda path: None if path.startswith("pvp-season/") else real_doc(path)
    clear()
    none = R.map_features("customs", "en", "pvp-season")
    eq("시즌 문서가 없으면 일반과 같음", (names(none), none["bosses"]), (names(reg), reg["bosses"]))

    # 시즌 문서 받기가 실패해도(시즌 사이에 문서가 내려감·시간 초과) 일반 자료로 지도가 나오고, 그 결과는 캐시에 굳지 않는다
    calls = []

    def broken(path):
        if path.startswith("pvp-season/"):
            calls.append(path)
            raise RuntimeError("mapdata fetch failed")
        return real_doc(path)

    R._doc = broken
    clear()
    err = R.map_features("customs", "en", "pvp-season")
    eq("시즌 문서 받기 실패 = 일반과 같은 지도", (names(err), err["bosses"]), (names(reg), reg["bosses"]))
    n1 = len(calls)
    R.map_features("customs", "en", "pvp-season")
    eq("받기 실패한 결과는 캐시하지 않음(다음에 다시 받으러 감)", len(calls) > n1, True)
    eq("일반 문서는 받기 실패와 무관", names(R.map_features("customs", "en")), names(reg))
finally:
    R._doc = real_doc
    clear()
print("전부 통과" if not fails else f"실패 {fails}")
sys.exit(1 if fails else 0)
