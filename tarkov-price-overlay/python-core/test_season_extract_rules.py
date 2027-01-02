"""시즌 모드 탈출구 조건: 자료(data/season_extract_rules.json)에 적힌 탈출구에만 조건이 붙고,
비어 있는 칸은 빠지며, 일반·PVE 지도에는 붙지 않는다. 자료에 없는 맵·탈출구에는 아무것도 안 붙는다.
캐시 자료가 없으면 건너뜀."""
import extract_current as E
import radar as R

fails = 0


def _season_only(x):
    """시즌 조건만(요금·필요 물건은 모드와 상관없이 지도 자료에서 온다)."""
    return {k: v for k, v in (x.get("rules") or {}).items() if k not in ("pay", "need")}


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
eq("실린 자료: 게임 화면으로 확인한 세관 두 곳", real_rules, {E.norm("Dorms V-Ex"): {"untar": True}, E.norm("Crossroads"): {"untar": True}, E.norm("Trailer Park"): {"gear": "gps"},
     E.norm("ZB-1011"): {"late": True}, E.norm("Railroad to Reserve"): {"late_min": 10, "solo": "unsure"}})
eq("실린 자료: 우즈·인터체인지", (sorted(E.season_rules("woods")), sorted(E.season_rules("interchange"))),
   (["bridgevex", "northernunroadblock", "outskirts", "ruafgate", "unroadblock", "villageford", "zb016"], ["emercomcheckpoint", "exittorailway", "powerstationvex", "railwayexfil", "roadsidepipeline"]))
eq("우즈 북쪽 UN 탈출구: 배낭 조건", E.season_rules("woods")["northernunroadblock"], {"gear": "nopack"})
eq("우즈 Outskirts: GPS 아이템 조건", E.season_rules("woods")["outskirts"], {"gear": "gps"})
eq("해안선 Climber's Trail: 파라코드와 Red Rebel", E.season_rule_for("shoreline", "Climber's Trail"), {"gear": "climb"})
eq("해안선 Path to Lighthouse: GPS 아이템 조건(실제 탈출구 이름에 이어짐)", E.season_rules("shoreline").get(E.lookup("shoreline", "Path to Lighthouse")[2]), {"gear": "gps"})
eq("우즈 Outskirts: 탈출구 표의 키와 같음", E.lookup("woods", "Outskirts")[2], "outskirts")
al = R.exfil_aliases("woods", "en")
eq("화면 이름 Abandoned UN Post → 지도의 북쪽 UN 탈출구", E.lookup("woods", al.get("Abandoned UN Post"))[2], "northernunroadblock")
eq("목록 줄에서도 맞춤", E.lookup("woods", next(iter(R.match_exfils(["탈출지점06 Abandoned UN Post"], R.exfil_names("woods"), R.exfil_aliases("woods", "ko"))), None))[2], "northernunroadblock")
eq("자료에 없는 맵은 조건 없음", E.season_rules("factory"), {})
# 1.4.0.0 에서 영어 이름이 바뀐 탈출구는 표의 옛 이름과 같은 것으로 본다(맵마다 따로)
eq("세관 UN Checkpoint = Crossroads", E.lookup("customs", "UN Checkpoint")[2], "crossroads")
eq("인터체인지 UN Checkpoint = Emercom Checkpoint", E.lookup("interchange", "UN Checkpoint")[2], "emercomcheckpoint")
eq("우즈 UN Roadblock South/North", (E.lookup("woods", "UN Roadblock South")[1:], E.lookup("woods", "UN Roadblock North")[1:]),
   (("shared", "unroadblock"), ("pmc", "northernunroadblock")))
eq("옛 이름도 그대로", E.lookup("woods", "UN Roadblock")[2], "unroadblock")
clear()
for slug, want in (("customs", {"crossroads", "dormsvex", "trailerpark", "zb1011", "railroadtoreserve"}),
                   ("woods", {"unroadblock", "bridgevex", "northernunroadblock", "outskirts", "zb016", "ruafgate", "villageford"}),
                   ("interchange", {"emercomcheckpoint", "powerstationvex", "roadsidepipeline", "railwayexfil", "exittorailway"}),
                   ("shoreline", {"roadtonorthvex", "roadtocustoms", "tunnel", "railwaybridge", "pierboat", "pathtolighthouse", "climberstrail"}),
                   ("ground-zero", {"policecordonvex", "meattruckhatch", "nakatanibasementstairs", "emercomcheckpoint"})):
    doc = R.map_features(slug, "en", "pvp-season")
    eq(f"실린 자료가 시즌 {slug} 지도에 붙음", {E.lookup(slug, x["en"])[2] for x in doc["extracts"] if _season_only(x) and not _season_only(x).get("closed")}, want)
    doc = R.map_features(slug, "en", "regular")
    eq(f"일반 {slug} 지도에는 안 붙음", [x["en"] for x in doc["extracts"] if _season_only(x)], [])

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
    got = {x["en"]: (_season_only(x) or None) for x in doc["extracts"]}
    eq("조건 붙음(값 있는 칸만)", got[a], {"untar": True, "late_min": 20})
    eq("여러 칸", {x["en"]: x.get("rules") for x in doc["extracts"]}[b], {"solo": True, "skill": {"name": "Strength", "level": 10}, "pay": {"cur": "EUR", "amount": 150}})
    eq("전부 빈 줄은 조건 없음", got[c], None)
    eq("조건 있는 탈출구 수", sum(1 for v in got.values() if v and not v.get("closed")), 2)
    clear()
    eq("일반 모드 지도에는 안 붙음", [x["en"] for x in R.map_features("customs", "en", "regular")["extracts"] if _season_only(x)], [])
    clear()
    eq("PVE 지도에도 안 붙음", [x["en"] for x in R.map_features("customs", "en", "pve")["extracts"] if _season_only(x)], [])
finally:
    E._data_path = real_path
    E._season_rules = None
    clear()
# 지도 자료에 같은 탈출구가 옛 이름·새 이름으로 같은 자리에 둘 올라오면 새 이름 하나로 합치고 표의 옛 이름과 잇는다 · 다른 맵 것이 섞여 지도 밖 멀리 찍힌 것은 뺀다
_m = {"normalizedName": "customs", "spawns": [{"position": {"x": 0, "z": 0}}], "extracts": [
    {"name": "Dorms V-Ex", "faction": "pmc", "position": {"x": 10, "y": 0, "z": 10}}, {"name": "UN Dorms V-Ex", "faction": "pmc", "position": {"x": 11, "y": 0, "z": 10}},
    {"name": "Stray", "faction": "pmc", "position": {"x": 900, "y": 0, "z": 0}}, {"name": "Crossroads", "faction": "pmc", "position": {"x": 50, "y": 0, "z": 0}},
    {"name": "Old Gas Station", "faction": "scav", "position": {"x": 50, "y": 0, "z": 0}}]}
_en = {e["name"]: e["name"] for e in _m["extracts"]}
E.RUNTIME_ALIASES.clear()
_out = R._clean_map_extracts(_m, _en)
eq("같은 자리 둘 → 새 이름 하나 · 멀리 섞인 것 빠짐 · 진영이 다르면 그대로", [e["name"] for e in _out["extracts"]], ["UN Dorms V-Ex", "Crossroads", "Old Gas Station"])
eq("합친 탈출구에 옛 이름이 남음(화면에 옛 이름으로 나와도 읽힘)", _out["extracts"][0].get("altNames"), ["Dorms V-Ex"])
eq("새 이름이 표의 옛 이름과 이어짐", E.lookup("customs", "UN Dorms V-Ex")[1:], ("pmc", "dormsvex"))
eq("새 이름에도 시즌 조건이 붙는 키", E.season_rules("customs").get(E.lookup("customs", "UN Dorms V-Ex")[2]), {"untar": True})
E.RUNTIME_ALIASES.clear()
# 요금·필요 물건: 지도 자료에 적힌 '내는 것'을 탈출 조건으로
eq("돈이면 요금(유로)", R._extract_give({"transferItem": {"item": "569668774bdc2da2298b4568", "count": 150}}, "ko"), {"pay": {"cur": "EUR", "amount": 150}})
eq("돈이면 요금(루블)", R._extract_give({"transferItem": {"item": "5449016a4bdc2d6f028b456f", "count": 20000}}, "en"), {"pay": {"cur": "RUB", "amount": 20000}})
eq("적힌 것이 없으면 조건 없음", (R._extract_give({}, "ko"), R._extract_give({"transferItem": {"item": "569668774bdc2da2298b4568", "count": 0}}, "ko")), (None, None))
eq("이름을 모르는 물건은 붙이지 않음", R._extract_give({"transferItem": {"item": "000000000000000000000000", "count": 1}}, "ko"), None)
_two = {"normalizedName": "customs", "spawns": [{"position": {"x": 0.0, "z": 0.0}}], "extracts": [
    {"name": "old_vex", "faction": "pmc", "position": {"x": 10.0, "y": 0.0, "z": 10.0}, "transferItem": {"item": "5449016a4bdc2d6f028b456f", "count": 20000}},
    {"name": "new_vex", "faction": "pmc", "position": {"x": 11.0, "y": 0.0, "z": 10.0}}]}
_m2 = R._clean_map_extracts(_two, {"old_vex": "Dorms V-Ex", "new_vex": "UN Dorms V-Ex"})
eq("합칠 때 옛 이름 줄에만 적힌 요금이 남음", (len(_m2["extracts"]), _m2["extracts"][0].get("transferItem")), (1, {"item": "5449016a4bdc2d6f028b456f", "count": 20000}))
E.RUNTIME_ALIASES.clear()
# 게임 화면으로 직접 보지 못한 줄은 표시가 붙는다(화면에 '확인 중')
eq("직접 본 줄에는 표시 없음", [n for n, r in E.season_rules("woods").items() if r.get("unsure") and n in ("outskirts", "northernunroadblock", "unroadblock", "bridgevex")], [])
eq("확인 중 표시는 화면으로 못 본 줄에만: 등대 Passage to Shoreline · 시내 Sewer River", [sorted(n for n, r in E.season_rules(s_).items() if r.get("unsure")) for s_ in ("lighthouse", "streets-of-tarkov")], [["passagetoshoreline"], ["sewerriver"]])
# 지도 자료가 옛 이름·새 이름 어느 쪽으로 와도 같은 조건
eq("시내 UN 차량 탈출구는 두 이름 모두 같은 조건", [E.season_rule_for("streets-of-tarkov", n) for n in ("UN Primorsky V-Ex", "Primorsky Ave Taxi V-Ex")], [{"untar": True}, {"untar": True}])
eq("조건 없는 탈출구·빈 이름은 None", [E.season_rule_for("streets-of-tarkov", n) for n in ("Collapsed Crane", "", None)], [None, None, None])
_lh = lambda md: [x["en"] for x in R.map_features("lighthouse", "en", md)["extracts"] if "V-Ex" in x["en"]]
# 지도 자료에 등대 차량 탈출구가 있으면 그 이름 한 줄, 없으면 우리 표의 줄(일반은 표에도 없음)
_lh_doc = any("V-Ex" in (R._loc(R._doc("regular/maps_en") or {}, e.get("name"), "") or "") for x in ((R._doc("regular/maps") or {}).get("maps") or {}).values() if x.get("normalizedName") == "lighthouse" for e in x.get("extracts") or [])
eq("등대 차량 탈출구: 모드마다 한 줄", [_lh("pvp-season"), _lh("pve"), _lh("regular")],
   [["UN Road to Reserve V-Ex"], ["Road to Reserve V-Ex"], ["Road to Reserve V-Ex"]] if _lh_doc else [["UN Road to Reserve V-Ex"], ["Road to Military Base V-Ex"], []])
_vx = {"customs": "Dorms V-Ex", "woods": "Bridge V-Ex", "shoreline": "Road to North V-Ex", "interchange": "Power Station V-Ex", "ground-zero": "Police Cordon V-Ex", "streets-of-tarkov": "V-Ex", "lighthouse": "V-Ex"}
eq("차량 탈출구는 모든 맵·모드에서 한 줄, 시즌은 UN 이름", [(s_, md, n_) for s_ in _vx for md in ("regular", "pve", "pvp-season")
   for n_ in [[x["en"] for x in R.map_features(s_, "en", md)["extracts"] if "V-Ex" in x["en"]]] if len(n_) > 1 or (md == "pvp-season" and not (n_ and n_[0].startswith("UN ")))], [])
eq("시즌 차량 탈출구에 UN 조건", [s_ for s_ in _vx if not any((x.get("rules") or {}).get("untar") for x in R.map_features(s_, "en", "pvp-season")["extracts"] if "V-Ex" in x["en"])], [])
_a = {"name": "vex", "faction": "pmc", "position": {"x": 1.0, "y": 0.0, "z": 1.0}}
_b = {"name": "vex_UN", "faction": "pmc", "position": {"x": 1.0, "y": 0.0, "z": 1.0}}
_g = {"name": "gate", "faction": "pmc", "position": {"x": 1.0, "y": 0.0, "z": 2.0}}
eq("모드 자료가 이름만 바꾼 줄은 그 모드 이름 한 줄, 옛 이름은 남김", [(e["name"], e.get("altNames")) for e in R._with_mode_extracts({"extracts": [_a]}, {"extracts": [_b]})[0]["extracts"]], [("vex_UN", ["vex"])])
eq("모드 자료에도 그대로 있는 줄은 가까워도 합치지 않음", [e["name"] for e in R._with_mode_extracts({"extracts": [_g]}, {"extracts": [_g, _b]})[0]["extracts"]], ["gate", "vex_UN"])
eq("등대 차량 탈출구에 UN 조건", next(x.get("rules") for x in R.map_features("lighthouse", "en", "pvp-season")["extracts"] if x["en"] == "UN Road to Reserve V-Ex").get("untar"), True)
_wd = lambda md: sorted((x["name"], x["en"]) for x in R.map_features("woods", "en", md)["extracts"] if E.norm(x["en"]) in ("abandonedunpost", "unroadblocknorth"))
eq("삼림 북쪽 UN 탈출구: 시즌에는 화면 이름 한 줄(배낭 조건), 일반·PVE 는 원래 이름 한 줄", [_wd("pvp-season"), [e for _, e in _wd("regular")], [e for _, e in _wd("pve")]], [[("Abandoned UN Post", "UN Roadblock North")], ["UN Roadblock North"], ["UN Roadblock North"]])
_en = R._doc("regular/maps_en")
def _tl(s_, md):
    return sorted(x["en"] for x in R.build_targets(R._mode_maps(md), s_, _en, {}, {}, set(), {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}, loc_en=R._mode_loc(md, "en"), mode=md) if x["kind"] == "extract" and "V-Ex" in x["en"])
eq("탈출구 목록의 차량 탈출구 = 지도", [(s_, md) for s_ in _vx for md in ("regular", "pve", "pvp-season") if _tl(s_, md) != sorted(x["en"] for x in R.map_features(s_, "en", md)["extracts"] if "V-Ex" in x["en"])], [])
_qd = {"q": {"id": "q", "name": "q", "objectives": [{"id": "o", "type": "extract", "exitName": "vex"}]}}
_vm = {"m": {"id": "m", "normalizedName": "customs", "extracts": R._with_mode_extracts({"extracts": [_a]}, {"extracts": [_b]})[0]["extracts"]}}
eq("퀘스트가 옛 내부 이름으로 가리켜도 시즌 탈출구에 점", [(t["x"], t["z"]) for t in R.build_targets(_vm, "customs", {}, _qd, {}, {"q"}, {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}) if t["kind"] == "quest"], [(1.0, 1.0)])
import extract_conditions as _C
for _s, _n in (("shoreline", "Pier Boat"), ("woods", "ZB-016"), ("woods", "RUAF Gate"), ("streets-of-tarkov", "E8_yard")):
    eq(f"{_n}: 조명탄을 챙기라고 하지 않음", _C.conditions(_s, {"name": _n})[0], {"sometimes"})
eq("Old Gas Station: 조명탄을 챙기라고 하지 않음", _C.conditions("customs", {"name": "ex_customs_pmc_gasstation"})[0], {"sometimes"})
eq("ZB-014: 열쇠만 챙김", _C.conditions("woods", {"name": "ZB-014"})[0], {"sometimes", "key"})
eq("쇄빙선 헬기는 쏘는 곳", _C.conditions("icebreaker", {"name": "Heli"})[0], {"flare"})
eq("쏘는 탈출구는 그대로 조명탄", _C.conditions("woods", {"name": "wood_sniper_exit"})[0], {"flare"})
_pb = {"m": {"id": "m", "normalizedName": "shoreline", "extracts": [{"name": "Pier Boat", "faction": "pmc", "position": {"x": 1, "y": 0, "z": 1}}]}}
for _md, _w in (("regular", ["sometimes"]), ("pvp-season", [])):
    eq(f"Pier Boat 조건 표시 {_md}", [t["cond"] for t in R.build_targets(_pb, "shoreline", {}, {}, {}, set(), {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}, mode=_md) if t["kind"] == "extract"], [_w])
eq("시즌 차량 탈출구에도 차량 표시", "vex" in _C.conditions("customs", {"name": "ex_customs_pmc_auto_UN", "altNames": ["ex_customs_pmc_auto"]})[0], True)
eq("시즌 화면의 UN 차량 탈출구 이름을 읽음", R.match_exfils(["EXFIL01 UN Dorms V-Ex"], R.exfil_names("customs", "pvp-season"), R.exfil_aliases("customs", "en", "pvp-season")), {"UN Dorms V-Ex"})
_bt = lambda md: sorted((x["name"], x["en"]) for x in R.build_targets(R._mode_maps(md), "woods", _en, {}, {}, set(), {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}, loc_en=R._mode_loc(md, "en"), mode=md)
                         if x["kind"] == "extract" and E.norm(x["en"]) in ("abandonedunpost", "unroadblocknorth"))
eq("탈출구 목록도 지도와 같은 줄", [_bt("pvp-season"), _bt("regular"), _bt("pve")], [_wd("pvp-season"), _wd("regular"), _wd("pve")])
eq("시즌 여는 시각: 해안선 Railway Bridge 10분 · 인터체인지 15분 · 그라운드 제로 15분", [E.season_rule_for(s_, n_) for s_, n_ in (("shoreline", "Railway Bridge"), ("interchange", "Railway Exfil"), ("ground-zero", "Emercom Checkpoint"))], [{"late_min": 10}, {"late_min": 15}, {"late_min": 15}])
_co = lambda md: {x["en"]: (x.get("rules") or {}).get("closed") for s_ in ("customs", "woods", "reserve", "streets-of-tarkov") for x in R.map_features(s_, "en", md)["extracts"] if E.norm(x["en"]).endswith("coop")}
eq("협동 탈출구: 시즌에만 막힘 표시", [len(_co("pvp-season")), set(_co("pvp-season").values()), set(_co("regular").values())], [4, {True}, {None}])
_bz = lambda s_, md: sorted({(z["name"], b["name"], b["chance"]) for z in R.map_features(s_, "en", md)["bosses"] for b in z["bosses"]})
eq("시즌 보스: 세관 Reshala 는 기숙사에 없음(두 자리 15%), 일반은 세 자리", [[n for n, b, _ in _bz("customs", md) if b == "Reshala"] for md in ("pvp-season", "regular")], [["New Gas Station", "Stronghold"], ["Dorms", "New Gas Station", "Stronghold"]])
eq("시즌 보스: 시내 Kollontay 는 아카데미에만, 등대 Goons 없음", [[(n, c) for n, b, c in _bz("streets-of-tarkov", "pvp-season") if b == "Kollontay"], [b for _, b, _ in _bz("lighthouse", "pvp-season") if b == "Goons"]], [[("Ministry of the Interior Academy", 0.3)], []])
eq("등대 Goons: 이름 없는 자리는 그 모드의 확률", [[c for n, b, c in _bz("lighthouse", md) if b == "Goons" and not n] for md in ("regular", "pve")], [[0.2], [0.3]])
eq("BTR 예상: 정류장이 바뀐 맵은 내지 않고 그대로인 맵은 냄", [bool(R._btr_model_loc({"stops": {"p1": {"name": "A"}, "p2": {"name": "B"}}}, {"btrStops": [{"name": f"X/{k}/Name"} for k in ks]}, {}, None)) for ks in (["p1"], ["p1", "p2"])], [False, True])
print("실패", fails)
raise SystemExit(1 if fails else 0)
