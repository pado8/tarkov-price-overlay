"""파티원 진행 퀘스트로 '같이 할 맵' 추천 시험 — 네트워크 없이. 실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_party_quests.py
① 두 명 이상 공통 + 그 맵에 지도 목표가 있는 퀘스트만 센다 ② 전원 공통이 많은 맵이 먼저 ③ 혼자만 가진 퀘스트·좌표 없는 퀘스트는 안 센다
④ 멤버 1명이면 추천 없음 ⑤ 여러 맵에 걸친 퀘스트는 맵마다 ⑥ 서비스: 이름·상위 n개·깨진 입력."""
import threading

import radar as R

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


def task(tid, *zones):
    return {"id": tid, "name": tid.upper(), "normalizedName": tid, "objectives": [{"id": f"{tid}-o", "zones": [{"map": m, "position": {"x": x, "y": 0, "z": x}} for m, x in zones]}]}


MAPS = {"m1": {"normalizedName": "customs", "name": "Customs"}, "m2": {"normalizedName": "woods", "name": "Woods"},
        "m3": {"normalizedName": "shoreline", "name": "Shoreline"}, "m4": {"normalizedName": "night-factory", "name": "Night Factory"},
        "m5": {"normalizedName": "factory", "name": "Factory"}}
TASKS = {"c1": task("c1", ("m1", 1)), "c2": task("c2", ("m1", 2)), "c3": task("c3", ("m1", 3)),
         "w1": task("w1", ("m2", 1)), "w2": task("w2", ("m2", 2)),
         "cw": task("cw", ("m1", 9), ("m2", 9)),  # 두 맵에 걸친 퀘스트
         "s1": task("s1", ("m3", 1)), "nf": task("nf", ("m4", 1)),
         "nocoord": {"id": "nocoord", "name": "NOCOORD", "objectives": [{"id": "x", "type": "giveItem"}]}}

lists = {"me": {"c1", "c2", "w1", "cw", "s1", "nocoord"}, "a": {"c1", "c2", "w1", "cw", "nocoord"}, "b": {"c1", "w1", "w2", "cw"}}
rows = R.party_map_scores(MAPS, TASKS, lists)
eq("① ② 맵 순서·수", [(r["map"], r["shared"], r["full"], r["people"]) for r in rows], [("customs", 3, 2, 3), ("woods", 2, 2, 3)])
eq("③ 혼자만 가진 퀘스트(s1·w2)·좌표 없는 퀘스트는 안 셈", any(r["map"] == "shoreline" for r in rows), False)
eq("⑤ 걸친 퀘스트는 두 맵 모두, 많이 겹치는 순", rows[0]["tasks"], ["c1", "cw", "c2"])
eq("겹치는 사람 수의 합(weight)", [(r["map"], r["weight"]) for r in rows], [("customs", 8), ("woods", 6)])
big = R.party_map_scores(MAPS, TASKS, {"me": {"c1", "w1", "w2", "s1"}, "a": {"c1", "w1", "w2"}, "b": {"c1"}})
eq("② 둘이 많이 겹치는 맵이 셋이 하나 겹치는 맵보다 먼저", [(r["map"], r["shared"], r["full"]) for r in big], [("woods", 2, 0), ("customs", 1, 1)])
eq("④ 멤버 1명", R.party_map_scores(MAPS, TASKS, {"me": {"c1"}}), [])
eq("④ 빈 입력", R.party_map_scores(MAPS, TASKS, {}), [])
eq("두 명·공통 없음", R.party_map_scores(MAPS, TASKS, {"me": {"c1"}, "a": {"w1"}}), [])
eq("변형 맵(밤 공장)은 본 맵으로", [r["map"] for r in R.party_map_scores(MAPS, TASKS, {"me": {"nf"}, "a": {"nf"}})], ["factory"])
eq("진행 중 퀘스트가 없는 멤버도 '전원'에 들어간다", [(r["map"], r["shared"], r["full"]) for r in R.party_map_scores(MAPS, TASKS, {"me": {"c1"}, "a": {"c1"}, "b": set()})], [("customs", 1, 0)])

DOCS = {"regular/maps": {"maps": MAPS}, "regular/maps_en": {}, "regular/maps_ko": {"Customs": "세관", "Woods": "삼림"},
        "regular/tasks": {"tasks": TASKS}, "regular/tasks_en": {"C1": "First quest [PVP ZONE]"}, "regular/tasks_ko": {}}
R._doc = lambda path: DOCS.get(path)
svc = R.RadarService.__new__(R.RadarService)
svc._lock = threading.Lock()
svc.my_map_quests = lambda game_mode="regular": {"m": "regular", "s": sorted(lists["me"] - {"nocoord"})}
r = svc.party_quests([{"mid": "a", "s": sorted(lists["a"])}, {"mid": "b", "s": sorted(lists["b"])}], "ko", "regular")
eq("⑥ 서비스: 맵 이름·수", [(m["id"], m["name"], m["shared"], m["full"], m["people"]) for m in r["maps"]], [("customs", "세관", 3, 2, 3), ("woods", "삼림", 2, 2, 3)])
eq("⑥ 비교한 사람 수(나 포함)", r["members"], 3)
eq("⑥ 퀘스트 이름 최대 3개([PVP ZONE] 뺌)", svc.party_quests([{"mid": "a", "s": ["c1"]}], "en", "regular")["maps"][0]["quests"], ["First quest"])
eq("⑥ 상위 1개만", len(svc.party_quests([{"mid": "a", "s": sorted(lists["a"])}], "ko", "regular", top=1)["maps"]), 1)
eq("⑥ 깨진 입력", svc.party_quests([None, {"mid": "", "s": ["c1"]}, {"mid": "me", "s": ["c1"]}, {"mid": "z", "s": "c1"}, {"mid": "y", "s": [1, None, "c1"]}], "ko", "regular")["maps"][0]["shared"], 1)
eq("⑥ 파티원 없음", svc.party_quests([], "ko", "regular"), {"maps": [], "members": 1})

# ⑦ 진짜 my_map_quests(가짜로 바꿔 끼우지 않음) — 로그 '진행 중' + 손 표시 '진행 중', 끝난 것·좌표 없는 것은 뺌.
#   옮길 때 manual_live 가 빠져 NameError 를 삼키고 늘 빈 목록이던 것을 잡는다.
import sys
import types

_st = {"c1": "started", "w1": "completed", "nocoord": "started", "s1": "failed"}
sys.modules["quest_tracker"] = types.SimpleNamespace(
    get_tracker=lambda: types.SimpleNamespace(all_status=lambda gm: dict(_st)), _normalize_request_mode=lambda gm: gm)
sys.modules["manual_quests"] = types.SimpleNamespace(get=lambda mode: {"nf", "w1", "s1"})
svc2 = R.RadarService.__new__(R.RadarService)
svc2._lock = threading.Lock()
eq("⑦ 내 목록: 로그 진행 중 + 손 표시(끝남·실패·좌표 없음 뺌)", svc2.my_map_quests("regular"), {"m": "regular", "s": ["c1", "nf"]})
eq("⑦ manual_live: 완료·실패 뺌", sorted(R.manual_live("regular", _st)), ["nf"])
# 시즌(pvp-season)의 m 을 그대로 보내면 앱·파티 Worker(regular·pve 만 받음)가 목록을 버린다 → regular 로
eq("⑧ 시즌 모드의 내 목록 모드 = regular(파티로 보낼 수 있는 값)", svc2.my_map_quests("pvp-season")["m"], "regular")
eq("⑧ PVE 는 pve 그대로", svc2.my_map_quests("pve")["m"], "pve")

# ── 파티원만 하는 퀘스트를 내 지도에도 ──
POSE = {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}
T2 = dict(TASKS, lst={"id": "lst", "name": "LST", "objectives": [{"id": "lst-o", "description": "lst-d", "maps": ["m1"], "type": "plantItem"}]})
LOC2 = {"lst-d": "여기에 두기"}


def quests(active, party, slug="customs"):
    return [r for r in R.build_targets(MAPS, slug, {}, T2, LOC2, set(active), POSE, party=party) if r["kind"] == "quest"]


q = quests({"c1"}, {"c2": 2, "c1": 1, "w1": 1})
eq("⑨ 내 퀘스트 + 파티원만 하는 이 맵 퀘스트", sorted((r["task"], r.get("party")) for r in q), [("c1", None), ("c2", 2)])
eq("⑨ 파티 목록이 없으면 전과 같다", [(r["task"], "party" in r) for r in quests({"c1"}, None)], [("c1", False)])
eq("⑨ 내가 하는 퀘스트는 파티 표시를 붙이지 않는다", [r.get("party") for r in quests({"c1"}, {"c1": 3})], [None])
eq("⑨ 자리 모르는 목표도 목록 줄로(파티 표시 포함)", [(r["task"], r.get("nospot"), r.get("party")) for r in quests(set(), {"lst": 1})], [("lst", True, 1)])
eq("⑨ 자료에 없는 번호는 무시", quests(set(), {"zzz": 1}), [])
T3 = dict(T2, lsu={"id": "lsu", "name": "AAA", "objectives": [{"id": "lsu-o", "description": "lst-d", "maps": ["m1"], "type": "plantItem"}]})
eq("⑨ 자리 모르는 줄은 내 퀘스트가 파티원 퀘스트보다 먼저",
   [r["task"] for r in R.build_targets(MAPS, "customs", {}, T3, LOC2, {"lst"}, POSE, party={"lsu": 1}) if r.get("nospot")], ["lst", "lsu"])
svc3 = R.RadarService.__new__(R.RadarService)
eq("⑩ 기억 전: 표식·목록 없음", (svc3.party_show_sig(), svc3._party_show_ids("regular")), ("", {}))
r3 = svc3.set_party_show("regular", [{"mid": "a", "s": ["c1", "c2", "c2", 7]}, {"mid": "b", "s": ["c2"]}, "깨진 값", None], "sig1")
eq("⑩ 사람 수를 센다(중복·깨진 값 뺌)", (r3["n"], svc3._party_show_ids("regular")), (2, {"c1": 1, "c2": 2}))
eq("⑩ 시즌은 일반 모드 목록을 쓴다 · PVE 지도엔 안 얹는다", (svc3._party_show_ids("pvp-season"), svc3._party_show_ids("pve")), ({"c1": 1, "c2": 2}, {}))
eq("⑩ 표식을 돌려준다", svc3.party_show_sig(), "sig1")
svc3.set_party_show("regular", [], "sig2")
eq("⑩ 빈 목록 = 지움(표식도)", (svc3.party_show_sig(), svc3._party_show_ids("regular")), ("", {}))

print("실패", fails) if fails else print("전부 통과")
raise SystemExit(1 if fails else 0)
