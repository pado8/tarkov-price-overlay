"""radar.py 시험 — 네트워크·게임 없이 돈다.  실행: .venv/Scripts/python.exe test_radar.py

시험 데이터의 파일명·로그 줄은 개발 PC의 실제 EFT 스크린샷·로그에서 그대로 가져왔다.
"""
import math
import time

import radar as r

r._CONTAINERS_FILL = {}  # 가짜 지도로 도는 시험 — 실제 맵용 보충 상자는 섞지 않는다
r._BOSS_USER = {}  # 사용자가 찍은 보스 구역 파일(data/boss_user.json)이 있어도 아래 시험은 게임 자료 계산만 본다
r._MAP_USER = {}  # 탈출구·위험 구역 고침 기록(data/map_user.json)도 마찬가지

fails = 0


def eq(name, got, want, tol=None):
    global fails
    if tol is not None and isinstance(got, (int, float)) and isinstance(want, (int, float)):
        ok = abs(got - want) <= tol
    else:
        ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


# 1) 파일명 파싱 — 실제 파일명
p = r.parse_shot_name("2026-10-26[01-30]_30.24, 1.62, 21.55_0.00000, 0.97307, 0.00000, 0.23051_15.47 (0).png")
eq("좌표 x·y·z", (p["x"], p["y"], p["z"]), (30.24, 1.62, 21.55))
eq("쿼터니언", (p["qx"], p["qy"], p["qz"], p["qw"]), (0.0, 0.97307, 0.0, 0.23051))
p2 = r.parse_shot_name("2026-10-26[01-03]_-261.45, 2.28, -127.38_0.00680, -0.99256, 0.06936, 0.09983_19.37 (0).png")
eq("음수 좌표", (p2["x"], p2["z"]), (-261.45, -127.38))
eq("한 자리 시각도", r.parse_shot_name("2026-10-26[1-03]_1.0, 2.0, 3.0_0, 0, 0, 1_0.0 (0).png") is not None, True)
eq("좌표 없는 스크린샷은 None", r.parse_shot_name("2026-10-26[01-30] (0).png"), None)
eq("다른 이미지는 None", r.parse_shot_name("screenshot.png"), None)

# 2) 방향 — 정면(+z)=0, 오른쪽(+x)=90
eq("회전 없음 = 0도", r.heading_deg(0, 0, 0, 1), 0.0, tol=1e-6)
s = math.sin(math.radians(45)); c = math.cos(math.radians(45))
eq("y축 90도 회전 = 90도", r.heading_deg(0, s, 0, c), 90.0, tol=1e-6)
eq("y축 180도 회전 = 180도", r.heading_deg(0, 1, 0, 0), 180.0, tol=1e-6)
eq("y축 -90도 회전 = 270도", r.heading_deg(0, -s, 0, c), 270.0, tol=1e-6)
# 실제 값 (0, 0.97307, 0, 0.23051): y축으로 2·acos(0.23051) = 153.35도
eq("실제 스크린샷 방향", r.heading_deg(0, 0.97307, 0, 0.23051), 2 * math.degrees(math.acos(0.23051)), tol=0.01)
# 고개를 숙이고 찍어도(피치) 수평 방향은 그대로여야 한다: y축 90도 후 x축 30도
qy = (0, s, 0, c); qx = (math.sin(math.radians(15)), 0, 0, math.cos(math.radians(15)))
def qmul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return (aw*bx + ax*bw + ay*bz - az*by, aw*by - ax*bz + ay*bw + az*bx, aw*bz + ax*by - ay*bx + az*bw, aw*bw - ax*bx - ay*by - az*bz)
eq("피치가 있어도 수평 방향 유지", r.heading_deg(*qmul(qy, qx)), 90.0, tol=0.01)
eq("수직으로 내려다보면 None", r.heading_deg(math.sin(math.radians(45)), 0, 0, math.cos(math.radians(45))), None)

# 3) 상대 각도 — 0 정면, +90 오른쪽, -90 왼쪽
eq("정면 10m", r.relative(0, 0, 0.0, 0, 10), (10.0, 0.0))
eq("오른쪽", r.relative(0, 0, 0.0, 10, 0)[1], 90.0, tol=1e-6)
eq("왼쪽", r.relative(0, 0, 0.0, -10, 0)[1], -90.0, tol=1e-6)
eq("뒤", abs(r.relative(0, 0, 0.0, 0, -10)[1]), 180.0, tol=1e-6)
eq("오른쪽을 보고 있으면 오른쪽 대상이 정면", r.relative(0, 0, 90.0, 10, 0)[1], 0.0, tol=1e-6)
eq("방향 모르면 각도 None", r.relative(0, 0, None, 3, 4), (5.0, None))

# 4) 프리셋 → 맵
eq("세관", r.map_from_preset("customs_preset"), "customs")
eq("인터체인지", r.map_from_preset("shopping_mall"), "interchange")
eq("시내", r.map_from_preset("city_preset"), "streets-of-tarkov")
eq("튜토리얼 그라운드 제로", r.map_from_preset("sandbox_start_preset"), "ground-zero")
eq("야간 공장", r.map_from_preset("factory_night_preset"), "night-factory")
eq("모르는 프리셋 추측(터미널)", r.map_from_preset("terminal_preset_v2"), "terminal")
eq("완전히 모르면 None", r.map_from_preset("hideout_preset"), None)

# 5) 로그 줄 — 실제 줄
LOG = """2026-10-26 00:32:23.252|1.2.5.0.48146|Info|application|Session mode: Pve
2026-10-26 00:41:51.227|1.2.5.0.48146|Info|application|scene preset path:maps/customs_preset.bundle rcid:bigmap.scenespreset.asset
2026-10-26 00:42:13.330|1.2.5.0.48146|Info|application|LocationLoaded:19.03 real:22.92 diff:3.88
2026-10-26 01:29:34.543|1.2.5.0.48146|Info|application|scene preset path:maps/factory_day_preset.bundle rcid:factory_day.scenespreset.asset"""
evs = r.parse_preset_lines(LOG)
eq("로딩 2건", [(e[1], e[2]) for e in evs], [("customs_preset", "customs"), ("factory_day_preset", "factory")])
t_customs = time.mktime(time.strptime("2026-10-26 00:41:51", "%Y-%m-%d %H:%M:%S"))
t_factory = time.mktime(time.strptime("2026-10-26 01:29:34", "%Y-%m-%d %H:%M:%S"))
eq("시각은 현지 시각", evs[0][0], t_customs)
# 실제 스크린샷 시각: 01:03 세관, 01:30 공장
eq("01:03 스크린샷 = 세관", r.map_at(evs, t_customs + 21 * 60)[0], "customs")
eq("01:30 스크린샷 = 공장", r.map_at(evs, t_factory + 40)[0], "factory")
eq("로딩 직전 4초는 새 맵(여유 5초)", r.map_at(evs, t_factory - 4)[0], "factory")
eq("첫 로딩 전 스크린샷 = 모름", r.map_at(evs, t_customs - 60)[0], None)
eq("2시간 넘게 지나면 = 모름", r.map_at(evs, t_factory + 3 * 3600)[0], None)

# 6) 대상 만들기 — 작은 가짜 데이터
maps_doc = {
    "M1": {"normalizedName": "factory", "name": "M1 Name", "extracts": [
        {"name": "ex_a", "faction": "pmc", "position": {"x": 0, "y": 0, "z": 100}},
        {"name": "ex_b", "faction": "scav", "position": {"x": 30, "y": 5, "z": 0}, "switches": ["s1"]},
        {"name": "Gate m", "faction": "pmc", "position": {"x": 0, "y": 0, "z": -500},
         "transferItem": {"item": {"id": "5449016a4bdc2d6f028b456f"}, "count": 5000}},
    ], "transits": [{"description": "tr_x", "map": "M2", "position": {"x": -40, "y": -6, "z": 0}}]},
    "M2": {"normalizedName": "woods", "name": "M2 Name"},
    "M3": {"normalizedName": "night-factory", "name": "M3 Name", "extracts": []},
}
loc = {"M1 Name": "공장", "M2 Name": "삼림", "ex_a": "Gate 3", "ex_b": "Office", "tr_x": "삼림으로 이동"}
tasks = {"T1": {"name": "T1 name", "objectives": [
    {"description": "o1", "zones": [{"map": "M1", "position": {"x": 10, "y": 0, "z": 10}}]},
    {"description": "o2", "possibleLocations": [{"map": "M1", "positions": [{"x": 300, "y": 0, "z": 0}, {"x": 5, "y": 0, "z": -5}]}]},
    {"description": "o3", "zones": [{"map": "M2", "position": {"x": 1, "y": 0, "z": 1}}]},
]}, "T2": {"name": "T2 name", "objectives": [{"description": "o4", "zones": [{"map": "M1", "position": {"x": 1, "y": 0, "z": 1}}]}]}}
loc_t = {"T1 name": "첫 퀘스트", "o1": "구역 방문", "o2": "상자 찾기", "o3": "다른 맵"}
pose = {"x": 0.0, "y": 0.0, "z": 0.0, "heading": 0.0}
tg = r.build_targets(maps_doc, "factory", loc, tasks, loc_t, {"T1"}, pose)
eq("대상 수(탈출 3 + 트랜짓 1 + 퀘스트 2 + 후보 자리 1)", len(tg), 7)
eq("가까운 순 정렬", [t["dist"] for t in tg], sorted(t["dist"] for t in tg))
q = [t for t in tg if t["kind"] == "quest"]
eq("다른 맵 목표는 빠짐", sorted(t["objective"] for t in q if not t.get("alt")), ["구역 방문", "상자 찾기"])
eq("후보 위치 중 가까운 곳", next(t for t in q if t["objective"] == "상자 찾기")["dist"], round(math.hypot(5, 5), 1))
eq("진행 중이 아닌 퀘스트(T2)는 빠짐", any(t.get("task") == "T2" for t in tg), False)
# 목록의 열쇠를 누르려면 이름과 함께 id 가 온다(대체 열쇠는 각각 · 같은 열쇠는 한 번 · 이름을 모르는 열쇠는 빠짐 · 열쇠 없는 목표는 None)
_tk = {"T1": {"name": "T1 name", "objectives": [
    {"description": "o1", "requiredKeys": [["K1", "K2"], ["K1"], ["K9"]], "zones": [{"map": "M1", "position": {"x": 10, "y": 0, "z": 10}}]},
    {"description": "o2", "zones": [{"map": "M1", "position": {"x": 90, "y": 0, "z": 10}}]}]}}
_kq = {t["objective"]: t for t in r.build_targets(maps_doc, "factory", loc, _tk, loc_t, {"T1"}, pose, key_names={"K1": "열쇠1", "K2": "열쇠2"}) if t["kind"] == "quest"}
eq("퀘스트 열쇠 이름", _kq["구역 방문"]["keys"], ["열쇠1 / 열쇠2", "열쇠1"])
eq("퀘스트 열쇠 id", _kq["구역 방문"]["key_alts"], [{"id": "K1", "name": "열쇠1"}, {"id": "K2", "name": "열쇠2"}])
eq("열쇠 없는 목표", _kq["상자 찾기"].get("key_alts"), None)
ex_b = next(t for t in tg if t["name"] == "Office")
eq("데이터 switches 는 조건으로 안 씀(맵 전체 스위치가 모든 탈출구에 붙어 있음)", (ex_b["faction"], ex_b["switch"], ex_b["cond"], ex_b["rel"], ex_b["dy"]), ("scav", False, [], 90.0, 5.0))
gm = next(t for t in tg if t["name"] == "Gate m")
eq("위키 표: 공장 의료 텐트 = 열쇠, 돈 제출 = 유료", (gm["cond"], gm["paid"], gm["switch"]), (["key", "paid"], True, False))
tg_nf = r.build_targets({**maps_doc, "M3": {**maps_doc["M3"], "extracts": [{"name": "Cellars", "position": {"x": 1, "y": 0, "z": 1}}]}},
                        "night-factory", loc, tasks, loc_t, set(), pose)
eq("야간 공장도 공장 표 사용", next(t for t in tg_nf if t["kind"] == "extract")["cond"], ["key"])
trn = next(t for t in tg if t["kind"] == "transit")
eq("트랜짓 이름·목적지·아래 6m", (trn["name"], trn["dest"], trn["dy"], trn["rel"]), ("삼림으로 이동", "삼림", -6.0, -90.0))
tg_n = r.build_targets(maps_doc, "night-factory", loc, tasks, loc_t, {"T1"}, pose)
eq("야간 공장에서도 공장 퀘스트 구역이 보임", sorted(t["objective"] for t in tg_n if t["kind"] == "quest" and not t.get("alt")), ["구역 방문", "상자 찾기"])
eq("없는 맵이면 빈 목록", r.build_targets(maps_doc, "nowhere", loc, tasks, loc_t, {"T1"}, pose), [])
# 탈출 목표(구역 좌표 없음) → exitName 이 맞는 탈출구 자리에 퀘스트 점(그라운드 제로 '불타는 바퀴')
tasks_x = {**tasks, "T3": {"name": "T3 name", "objectives": [
    {"description": "o5", "type": "extract", "exitName": " ex_b", "maps": ["M1"]},           # 앞 공백 섞인 데이터
    {"description": "o6", "type": "extract", "exitName": "ex_a", "maps": ["M2"]},            # 다른 맵 목표
    {"description": "o7", "type": "extract", "exitName": "no_such_exit", "maps": ["M1"]},
    {"description": "o8", "type": "extract", "maps": ["M1"]},                                # 아무 탈출구나 = 위치 없음
]}}
qx = [t for t in r.build_targets(maps_doc, "factory", loc, tasks_x, loc_t, {"T3"}, pose) if t["kind"] == "quest"]
eq("탈출 목표 = 지정 탈출구 자리 하나(다른 맵·없는 이름·지정 없음은 빠짐)", [(t["objective"], t["x"], t["z"]) for t in qx], [("", 30.0, 0.0)])

# 6-1) 탈출구 조건 표(extract_conditions) — 가이드와 레이더가 같이 쓴다
import extract_conditions as xc
eq("조건 없는 탈출구", xc.conditions("customs", {"name": "ex_customs_scav_gasstation", "switches": ["s"]})[:2], (set(), None))
eq("세관 ZB-1013 = 레버+열쇠", xc.conditions("customs", {"name": "ex_customs_pmc_zb1013"})[0], {"lever", "key"})
eq("아이템 제출 = item(유료 아님)", xc.conditions("customs", {"name": "ex_customs_secret_voron_boat", "transferItem": {"item": {"id": "675aaab74bca0b001d02f356"}, "count": 1}})[0], {"item"})
eq("유로 = paid·기호", xc.conditions("icebreaker", {"name": "Heli", "transferItem": {"item": "569668774bdc2da2298b4568", "count": 2400}})[2]["money"], "€")
eq("그라운드 제로 21+ 도 같은 표", xc.conditions("ground-zero-21", {"name": "Sniper_exit"})[0], {"flare"})


# 7) 스크린샷 폴더 직접 지정 — 저장·복원·없는 폴더 거부·자동 복귀 (설정 파일은 임시 폴더로 돌림)
import tempfile, os, json as _json
from pathlib import Path as _P
_tmp = _P(tempfile.mkdtemp())
_orig_settings = r._settings_path
r._settings_path = lambda: _tmp / "radar.json"
try:
    svc = r.RadarService()
    eq("처음엔 자동 탐색", svc.folder_info()["source"], "auto")
    shots = _tmp / "shots"; shots.mkdir()
    info = svc.set_folder(str(shots))
    eq("직접 지정 반영", (info["source"], info["folder"]), ("manual", str(shots)))
    eq("설정 파일에 저장", _json.loads((_tmp / "radar.json").read_text(encoding="utf-8"))["folder"], str(shots))
    eq("state()에도 출처 표시", r.RadarService().state("ko").get("folder_source"), "manual")
    try:
        svc.set_folder(str(_tmp / "없는폴더")); eq("없는 폴더 거부", "예외 없음", "ValueError")
    except ValueError:
        eq("없는 폴더 거부", True, True)
    eq("빈 문자열 → 자동", svc.set_folder("")["source"], "auto")
    eq("따옴표·공백 섞인 경로도 허용", svc.set_folder(f'  "{shots}"  ')["source"], "manual")
    (_tmp / "radar.json").write_text(_json.dumps({"folder": str(_tmp / "사라진")}), encoding="utf-8")
    eq("저장된 폴더가 사라지면 자동으로", r.RadarService().folder_info()["source"], "auto")

    # 9) 전체 지도 좌표 추리기(compact_map_features) — 가짜 맵 문서, 네트워크 없음
    fake = {"normalizedName": "customs", "name": "Customs", "coordinateToCardinalRotation": 180,
            "extracts": [{"name": "ex_a", "faction": "pmc", "position": {"x": 10, "y": 1, "z": 20}, "outline": [{"x": 9, "z": 19}, {"x": 11, "z": 19}, {"x": 11, "z": 21}], "switches": ["s1"]},
                     {"name": "ex_bad", "position": None}],
            "transits": [{"description": "tr_a", "position": {"x": -5, "y": 0, "z": 5}, "outline": []}],
            "hazards": [{"name": "mine", "hazardType": "minefield", "position": {"x": 0, "y": 0, "z": 0}, "outline": [{"x": -1, "z": -1}, {"x": 1, "z": -1}, {"x": 1, "z": 1}]}],
            "locks": [{"lockType": "door", "position": {"x": 3, "y": 2, "z": 3}}],
            "lootContainers": [{"position": {"x": 1.26, "y": 0.5, "z": 2.74}}, {"position": {"x": 2, "y": 0, "z": 2}}],
            "spawns": [{"position": {"x": 7, "y": 0, "z": 7}, "sides": ["pmc"], "categories": ["player"]},
                   {"position": {"x": 8, "y": 0, "z": 8}, "sides": ["scav"], "categories": ["boss"]},
                   {"position": {"x": 9, "y": 0, "z": 9}, "sides": ["scav"], "categories": ["bot"]}],
            "stationaryWeapons": [{"position": {"x": 4, "y": 0, "z": 4}}], "switches": []}
    d = r.compact_map_features(fake, {"ex_a": "탈출 A", "tr_a": "트랜짓 A", "Customs": "세관"})
    eq("맵 이름 번역", d["name"], "세관")
    eq("탈출구: 위치 없는 것 제외·번역·스위치·윤곽", (len(d["extracts"]), d["extracts"][0]["name"], d["extracts"][0]["switch"], d["extracts"][0]["outline"]), (1, "탈출 A", False, [[9, 19], [11, 19], [11, 21]]))
    eq("좌표 소수 1자리로 압축", d["containers"][0], [1.3, 0.5, 2.7])
    eq("스폰 종류 코드 p/b/s", [s[3] for s in d["spawns"]], ["p", "b", "s"])
    eq("위험 구역 윤곽", len(d["hazards"][0]["outline"]), 3)
    eq("경계 상자", d["bounds"], {"minx": -5, "maxx": 10, "minz": 0, "maxz": 20})
    eq("회전값 전달", d["rot"], 180)
    eq("빈 맵은 경계 None", r.compact_map_features({"normalizedName": "x"}, {})["bounds"], None)
    # 9b) 보스 구역 — 좌표 있는 구역은 그대로, 비어 있으면 spawns 의 zoneName 으로, PMC 는 제외, 같은 구역의 보스는 합침
    fb = {"normalizedName": "customs", "spawns": [{"position": {"x": 1, "y": 0, "z": 1}, "zoneName": "ZoneDorm", "categories": ["player"]},
                                                  {"position": {"x": 3, "y": 0, "z": 3}, "zoneName": "ZoneDorm", "categories": ["boss"]}],
          "bosses": [{"mob": "bossBully", "spawnChance": 0.75, "spawnLocations": [{"name": "ZoneDorm", "spawnKey": "ZoneDorm", "chance": 0.5, "positions": []},
                                                                                   {"name": "ZoneGas", "spawnKey": "ZoneGas", "chance": 0.5, "positions": [{"x": 9, "y": 0, "z": 9}]}]},
                     {"mob": "bossKnight", "spawnChance": 0.25, "spawnLocations": [{"name": "ZoneDorm", "spawnKey": "ZoneDorm", "chance": 1, "positions": []}]},
                     {"mob": "pmcBEAR", "spawnChance": 1, "spawnLocations": [{"name": "ZoneDorm", "spawnKey": "ZoneDorm", "chance": 1, "positions": []}]},
                     {"mob": "bossNowhere", "spawnChance": 1, "spawnLocations": [{"name": "ZoneNone", "spawnKey": "ZoneNone", "chance": 1, "positions": []}]}]}
    bz = r.compact_map_features(fb, {"bossBully": "르샬라", "ZoneDorm": "기숙사"})["bosses"]
    eq("보스 구역 수(좌표 없는 구역 제외)", sorted(z["name"] for z in bz), ["ZoneGas", "기숙사"])
    d1 = next(z for z in bz if z["name"] == "기숙사")
    eq("구역 좌표는 spawns 로 보충", d1["pts"], [[1, 1], [3, 3]])
    eq("같은 구역 보스 합침·확률 큰 순·PMC 제외", [(b["name"], b["chance"]) for b in d1["bosses"]], [("르샬라", 0.38), ("bossKnight", 0.25)])
# 8) 자동 정리 — 좌표 스크린샷만, 최신 N장 유지, 휴지통으로(실제 Windows 휴지통 사용; 작은 더미 파일)
    svc2 = r.RadarService()
    pr = _tmp / "prune"; pr.mkdir()
    svc2.set_folder(str(pr))
    names = [f"2026-10-26[01-0{i}]_{i}.0, 1.0, 2.0_0, 0, 0, 1_0.0 (0).png" for i in range(5)]
    for i, nm in enumerate(names):
        (pr / nm).write_bytes(b"x"); os.utime(pr / nm, (1000 + i, 1000 + i))
    (pr / "normal_screenshot.png").write_bytes(b"x")   # 좌표 없는 일반 스크린샷 — 건드리면 안 됨
    eq("정리 끔이면 아무것도 안 지움", svc2._prune(pr), 0)
    eq("set_prune 저장", svc2.set_prune(2)["prune_keep"], 2)
    eq("설정 파일에 prune_keep", _json.loads((_tmp / "radar.json").read_text(encoding="utf-8"))["prune_keep"], 2)
    n = svc2._prune(pr)
    eq("최신 2장 밖 3장 정리", n, 3)
    eq("남은 좌표 파일 = 최신 2장", sorted(p.name for p in pr.iterdir() if "]_" in p.name), sorted(names[3:]))
    eq("일반 스크린샷은 그대로", (pr / "normal_screenshot.png").exists(), True)
    eq("state()가 새 샷마다 한 번만 정리", svc2.state("ko").get("folder_source"), "manual")
    eq("재로드 시 prune_keep 복원", r.RadarService().folder_info()["prune_keep"], 2)
    eq("0이면 끔", svc2.set_prune(0)["prune_keep"], None)
    try:
        svc2.set_prune(-1); eq("음수 거부", "예외 없음", "ValueError")
    except ValueError:
        eq("음수 거부", True, True)
finally:
    r._settings_path = _orig_settings

# 보스 구역 — 한 구역 이름 아래 멀리 떨어진 점 무리는 따로 낸다(해안선 '기상 관측소' 1km 갈라짐)
bm = {"bosses": [
    {"mob": "bossKnight", "spawnChance": 0.18, "spawnLocations": [{"spawnKey": "ZoneMeteoStation", "name": "Weather Station", "chance": 1,
        "positions": [{"x": 459, "z": 56}, {"x": 373, "z": 76}, {"x": -582, "z": 110}, {"x": 460, "z": 92}, {"x": -575, "z": 129}]}]},
    {"mob": "bossSanitar", "spawnChance": 0.5, "spawnLocations": [{"spawnKey": "ZoneA", "name": "A", "chance": 1,
        "positions": [{"x": 0, "z": 0}, {"x": 90, "z": 0}, {"x": 180, "z": 0}]}]},  # 90m 씩 이어진 사슬(너비 180m) = 한 마을(묶기 100m·너비 220m 안)
], "spawns": []}
bz = r.boss_zones(bm, {})
ws = [z for z in bz if z["name"] == "Weather Station"]
eq("갈라진 구역은 마을 단위 무리로(100m)", sorted(len(z["pts"]) for z in ws), [2, 3])
eq("이름표 무리(main)는 구역마다 하나 = 점이 가장 많은 무리", sorted((len(z["pts"]), z["main"]) for z in ws), [(2, False), (3, True)])
# 기준점 표(BOSS_SPOTS): 구역 이름과 원본 점이 어긋난 구역은 게임 자료 기준점 반경 안의 점만 — 삼림 슈트르만 배지가 USEC 캠프에 붙지 않게
def _bz(slug, mob, key, pts):
    return r.boss_zones({"normalizedName": slug, "spawns": [], "bosses": [{"mob": mob, "spawnChance": 1, "spawnLocations": [
        {"spawnKey": key, "name": key, "chance": 1, "positions": [{"x": x, "z": z} for x, z in pts]}]}]}, {}, {}, cult=mob in r.CULT_MOBS)
_wc = [(299, -566), (-273, -498), (-2, -75), (126, 5), (311, -538), (312, -490), (103, -152), (135, -174), (-302, -394), (-267, -489), (297, -434), (-299, -389)]
eq("삼림 슈트르만 = 제재소 한 곳(USEC 캠프·벙커 점은 뺌)", [(z["pts"], z["main"]) for z in _bz("woods", "bossKojaniy", "ZoneWoodCutter", _wc)], [([[-2.0, -75.0]], True)])
eq("기준점 표는 그 맵에만(다른 맵이면 12점 그대로)", sum(len(z["pts"]) for z in _bz("customs", "bossKojaniy", "ZoneWoodCutter", _wc)), 12)
eq("반경 안에 점이 없으면 기준점에 배지(해안선 군즈 = 기상 관측소)", [(z["pts"], z["main"]) for z in _bz("shoreline", "bossKnight", "ZoneMeteoStation", [(459, 56), (373, 76), (-582, 110), (-575, 129)])], [([[-483.8, 248.8]], True)])
eq("해안선 산차르 별장 = 600m 떨어진 2점은 뺌", [len(z["pts"]) for z in _bz("shoreline", "bossSanitar", "ZoneGreenHouses", [(128, 77), (161, 62), (122, 93), (109, 96), (-632, -240), (-655, -164)])], [4])
_cs = _bz("customs", "bossBully", "ZoneScavBase", [(125, -146), (103, -115), (106, -114), (78, -108), (42, -144)])
eq("세관 스캐브 기지 = 원본 5점 + 요새를 한 구역으로", [(len(z["pts"]), [202.7, -126.8] in z["pts"], z["main"]) for z in _cs], [(6, True, True)])
_rb = _bz("reserve", "bossGluhar", "ZoneBarrack", [(226, 31), (23, -128)])
eq("리저브 막사 = K 건물 쪽 1점 + 보탠 막사 자리, 배지는 둘 다", sorted((len(z["pts"]), z["main"]) for z in _rb), [(1, True), (2, True)])
_bv = _bz("woods", "sectantPriest", "ZoneBrokenVill", [(-680, 106), (-690, 110), (-700, 120), (-84, -608), (-118, -729)])
eq("r 없는 기준점 = 점은 그대로, 배지만 기준점 쪽 무리(점 적은 쪽이어도)", sorted((len(z["pts"]), z["main"]) for z in _bv), [(1, False), (1, True), (3, False)])
# 넓은 마을(220m 초과)은 60m 로 다시 나눔: 0·90·180·270 사슬(너비 270m) → 60m 로 4개
wide = r.boss_zones({"bosses": [{"mob": "bossKojaniy", "spawnChance": 1, "spawnLocations": [{"spawnKey": "W", "name": "W", "chance": 1,
    "positions": [{"x": 0, "z": 0}, {"x": 90, "z": 0}, {"x": 180, "z": 0}, {"x": 270, "z": 0}]}]}], "spawns": []}, {})
eq("220m 넘게 이어진 마을은 60m 로 다시 나눔", len(wide), 4)
# 광신도는 보스에서 빼고 cultists 로 · 자리 없는 보스(파르티잔)는 맵 전역 하나
cm = {"bosses": [{"mob": "sectantPriest", "spawnChance": 0.2, "spawnLocations": [{"spawnKey": "C", "name": "C", "chance": 1, "positions": [{"x": 5, "z": 5}]}]},
                 {"mob": "bossPartisan", "spawnChance": 0.25, "spawnLocations": []},
                 {"mob": "bossBully", "spawnChance": 0.4, "spawnLocations": [{"spawnKey": "D", "name": "D", "chance": 1, "positions": [{"x": 0, "z": 0}]}]}],
      "spawns": [{"zoneName": "D", "position": {"x": 0, "y": 0, "z": 0}}, {"zoneName": "E", "position": {"x": 100, "y": 0, "z": 50}}]}
eq("광신도는 보스 구역에 없음", sorted(b["name"] for z in r.boss_zones(cm, {}, {}) for b in z["bosses"]), ["bossBully", "bossPartisan"])
eq("광신도만 따로", [(b["name"], b["chance"]) for z in r.boss_zones(cm, {}, {}, cult=True) for b in z["bosses"]], [("sectantPriest", 0.2)])
eq("파르티잔 = 맵 전역 점 하나(스폰 무게 중심)", [(z["anywhere"], z["pts"]) for z in r.boss_zones(cm, {}, {}) if z["bosses"][0]["name"] == "bossPartisan"], [(True, [[50.0, 25.0]])])
eq("무리마다 보스·확률 그대로", all(z["bosses"] == [{"name": "bossKnight", "chance": 0.18}] for z in ws), True)
# 사용자가 고친 탈출구·환승·위험 구역(map_user.json) — 항목별 고침 기록
def _ud():
    return {"extracts": [{"name": "A 탈출구", "en": "Exit A", "p": [10.0, 2.0, 20.0], "faction": "pmc", "switch": False, "outline": [[9.0, 19.0], [11.0, 19.0], [11.0, 21.0]]},
                         {"name": "B", "en": "Exit B", "p": [50.0, 0.0, 50.0], "faction": "scav", "switch": False, "outline": []},
                         {"name": "B", "en": "Exit B", "p": [70.0, 0.0, 70.0], "faction": "scav", "switch": False, "outline": []}],
            "transits": [{"name": "환승", "p": [5.4, 1.0, -5.6], "outline": []}],
            "hazards": [{"name": "지뢰", "type": "minefield", "p": None, "outline": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]},
                        {"name": "저격수", "type": "sniper", "p": [100.2, 9.0, 200.7], "outline": []}]}
r._MAP_USER = {}
_u0 = r.apply_map_user(_ud(), "m", "ko")
eq("고침 기록: 키 = 탈출구 영어 이름(같으면 #n)·그 밖은 종류+자리", [x["k"] for L in r.MAP_USER_LAYERS for x in _u0[L]], ["ex:Exit A", "ex:Exit B", "ex:Exit B#1", "tr:5,-6", "minefield:5,5", "sniper:100,201"])
r._MAP_USER = {"maps": {"m": {"extracts": {"patch": {"ex:Exit A": {"p": [15, 30], "label": "내 이름"}, "ex:Exit B": {"hide": True}, "ex:Exit B#1": {"kind": "shared", "outline": [[1, 1], [2, 2], [3, 1]]}},
                                           "add": [{"id": "n1", "kind": "scav", "label": "새 탈출구", "p": [1, 2], "y": 7}]},
                              "hazards": {"patch": {"sniper:100,201": {"kind": "minefield", "p": [0, 0]}}, "add": [{"id": "n2", "kind": "sniper", "p": [3, 4]}, {"kind": "x"}]}}}}
_u1 = r.apply_map_user(_ud(), "m", "ko")
eq("고침 기록: 옮기면 윤곽도 같이·높이는 그대로·이름은 한국어만", (_u1["extracts"][0]["p"], _u1["extracts"][0]["outline"], _u1["extracts"][0]["name"], r.apply_map_user(_ud(), "m", "en")["extracts"][0]["name"]),
   ([15.0, 2.0, 30.0], [[14.0, 29.0], [16.0, 29.0], [16.0, 31.0]], "내 이름", "A 탈출구"))
eq("고침 기록: 숨김은 빠지고·종류·윤곽 바꿈·새 탈출구", [(x["k"], x["faction"], x["outline"], x["p"]) for x in _u1["extracts"][1:]],
   [("ex:Exit B#1", "shared", [[1.0, 1.0], [2.0, 2.0], [3.0, 1.0]], [70.0, 0.0, 70.0]), ("add:n1", "scav", [], [1.0, 7.0, 2.0])])
eq("고침 기록: 위험 구역 종류를 바꾸면 이름도 그 종류로·새 항목 이름은 같은 종류에서·망가진 추가는 건너뜀", [(x["type"], x["name"], x["p"]) for x in _u1["hazards"]],
   [("minefield", "지뢰", None), ("minefield", "지뢰", [0.0, 9.0, 0.0]), ("sniper", "저격수", [3.0, 0.0, 4.0])])  # 새 저격수 = 우리 말 이름(영어 종류 이름 아님)
eq("고침 기록: 손대지 않은 층은 그대로", _u1["transits"], [{"name": "환승", "p": [5.4, 1.0, -5.6], "outline": [], "k": "tr:5,-6"}])
r._MAP_USER = {"maps": {"m": {"hazards": {"add": [{"id": "z1", "kind": "zone", "p": [0, 0], "outline": [[-10, -10], [10, -10], [10, 10], [-10, 10]]}]}}}}
eq("고침 기록: 빨간 박스(zone)는 이름 없이 영역만", [(x["type"], x["name"], len(x["outline"])) for x in r.apply_map_user(_ud(), "m", "ko")["hazards"] if x["type"] == "zone"], [("zone", "", 4)])
# 사용자가 한국어로 적은 새 위험 구역 이름('로그')은 한국어 화면에서만 — en·ru·zh 는 같은 종류 게임 이름의 종류 부분만.
# 새 탈출구의 한국어 이름은 대신 쓸 이름이 없어 그대로
def _ud_rogue():
    d = _ud(); d["hazards"].append({"name": "Rogue · Chalet 100%", "type": "rogue", "p": [1.0, 0.0, 1.0], "outline": []}); return d
r._MAP_USER = {"maps": {"m": {"hazards": {"add": [{"id": "g1", "kind": "rogue", "label": "로그", "p": [5, 5]}]},
                              "extracts": {"add": [{"id": "n1", "kind": "scav", "label": "새 탈출구", "p": [1, 2]}]}}}}
eq("고침 기록: 한국어로 적은 새 위험 구역 이름은 한국어 화면에서만", [[x["name"] for x in r.apply_map_user(_ud_rogue(), "m", l)["hazards"] if str(x.get("k", "")).startswith("add:")] for l in ("ko", "en")],
   [["로그"], ["Rogue"]])
eq("고침 기록: 새 탈출구 한국어 이름은 영어 화면에서도 그대로", [x["name"] for x in r.apply_map_user(_ud(), "m", "en")["extracts"] if x["k"].startswith("add:")], ["새 탈출구"])
r._MAP_USER = {}
# 맵 밖 저격 구역(hazard_border.json) — 표에서 border 인 sniper 구역은 'border'(위험 구역), 키는 원래 종류(sniper) 그대로,
# 사용자가 옮긴 것은 저격수로 돌아옴, 맵 밖 구역 옆 저격수 스폰은 지우지 않음
r._HAZARD_BORDER = {"maps": {"hb": {"100,200": {"border": True}, "300,0": {"border": False}}}}
_hb = r.compact_map_features({"normalizedName": "hb", "hazards": [
    {"name": "ScavRole/Marksman", "hazardType": "sniper", "position": {"x": 100.2, "y": 5, "z": 200.4}, "outline": [{"x": 90, "z": 190}, {"x": 110, "z": 190}, {"x": 110, "z": 210}]},
    {"name": "ScavRole/Marksman", "hazardType": "sniper", "position": {"x": 300, "y": 5, "z": 0}, "outline": []},
    {"name": "Mines", "hazardType": "minefield", "position": {"x": 0, "y": 0, "z": 0}, "outline": [{"x": 0, "z": 0}, {"x": 5, "z": 0}, {"x": 5, "z": 5}]}],
    "spawns": [{"position": {"x": 110, "y": 5, "z": 205}, "categories": ["sniper"], "sides": ["scav"]},
               {"position": {"x": 310, "y": 5, "z": 5}, "categories": ["sniper"], "sides": ["scav"]}]},
    {"ScavRole/Marksman": "저격수", "Mines": "지뢰밭"})["hazards"]
eq("맵 밖 저격 구역 = 위험 구역, 맵 안 저격 구역은 빠짐, 지뢰 그대로", [(h["type"], h.get("ktype")) for h in _hb[:2]], [("border", "sniper"), ("minefield", None)])
eq("저격수 아이콘은 스폰에서만 — 구역 옆 스폰도 남음", [(h["type"], h["p"][0]) for h in _hb[2:]], [("sniper", 110.0), ("sniper", 310.0)])
_mv_saved = dict(r._MOVED_HZ)
r._MOVED_HZ.update({"maps": {"hb": {"sniper:300,0"}}})
r._MOVED_HZ["mt"] = (_P(r.__file__).resolve().parent / "data" / "map_user.json").stat().st_mtime if (_P(r.__file__).resolve().parent / "data" / "map_user.json").exists() else None
_hbk = r.compact_map_features({"normalizedName": "hb", "hazards": [{"name": "ScavRole/Marksman", "hazardType": "sniper", "position": {"x": 300, "y": 5, "z": 0}, "outline": []}]}, {})["hazards"]
eq("사용자가 옮긴 맵 안 저격 구역은 저격수로 남음", [h["type"] for h in _hbk], ["sniper"])
r._MOVED_HZ.clear(); r._MOVED_HZ.update(_mv_saved)
_hbd = {"hazards": [dict(h, outline=list(h["outline"])) for h in _hb]}
eq("맵 밖 구역 고침 키 = 원래 종류(sniper)", [h["k"] for h in r.apply_map_user({"hazards": [dict(h) for h in _hb]}, "hb", "ko")["hazards"]][:1], ["sniper:100,200"])
r._MAP_USER = {"maps": {"hb": {"hazards": {"patch": {"sniper:100,200": {"p": [500, 500]}}}}}}
_hbm = r.apply_map_user(_hbd, "hb", "ko")["hazards"][0]
eq("사용자가 옮긴 맵 밖 구역 = 저격수(윤곽 없이·저격수 이름)", (_hbm["type"], _hbm["outline"], _hbm["name"], _hbm["p"][0]), ("sniper", [], "저격수", 500.0))
r._MAP_USER = {}
# 같은 종류 위험 구역 합치기(이름표가 너무 많아지지 않게 하나로)
_sq = lambda x, z, s=10: [[x, z], [x + s, z], [x + s, z + s], [x, z + s]]
_mz = r.merge_hazards({"hazards": [
    {"name": "지뢰", "type": "minefield", "p": [5, 1, 5], "outline": _sq(0, 0), "k": "minefield:5,5"},
    {"name": "지뢰", "type": "minefield", "p": [14, 3, 5], "outline": _sq(9, 0), "k": "minefield:14,5"},
    {"name": "지뢰", "type": "minefield", "p": [205, 0, 5], "outline": _sq(200, 0), "k": "minefield:205,5"},
    {"name": "맵 밖", "type": "border", "p": [505, 0, 505], "outline": _sq(500, 500, 20), "k": "sniper:505,505"},
    {"name": "맵 밖", "type": "border", "p": [515, 0, 515], "outline": _sq(510, 510, 20), "k": "sniper:515,515"},
    {"name": "", "type": "zone", "p": [515, 0, 515], "outline": _sq(498, 498, 34), "k": "add:z"},
    {"name": "저격수", "type": "sniper", "p": [1, 0, 1], "outline": [], "k": "sniper:1,1"}]}, "nomap", "ko")["hazards"]
eq("위험 구역 합치기: 겹친 지뢰 2 → 1(표시 하나), 떨어진 지뢰·저격수·빨간 박스는 그대로, 박스와 겹친 맵 밖 구역은 뺌",
   sorted((h["type"], h.get("parts", 1)) for h in _mz), [("minefield", 1), ("minefield", 2), ("sniper", 1), ("zone", 1)])
_mm = next(h for h in _mz if h.get("parts") == 2)
eq("합친 지뢰: 키 = mz:종류:가장 작은 구성원 키 · 자리는 영역 안", (_mm["k"], 0 <= _mm["p"][0] <= 19 and 0 <= _mm["p"][2] <= 10), ("mz:minefield:minefield:14,5", True))
# 지도 그림 경계에 맞추기(튀어나간 건 들어가게, 모자란 건 채운다)
r._HAZARD_BORDER = {"limits": {"lm": [[[0, 0], [200, 0], [200, 200], [0, 200]]]}}
r._MAP_LIMIT = {}
_rect = lambda xa, za, xb, zb: [[xa, za], [xb, za], [xb, zb], [xa, zb]]
_mid = {"name": "지뢰", "type": "minefield", "p": [100, 0, 100], "outline": _rect(90, 90, 110, 110), "k": "minefield:100,100"}
_fit = {}  # 하나씩 맞춤(a·b·c 는 서로 25 m 안이라 같이 넣으면 한 영역으로 합쳐짐 — 실제로는 merge_hazards 가 먼저 합침)
for _h in [
    {"name": "맵 밖", "type": "border", "p": [0, 1, 100], "outline": _rect(-30, 80, 30, 120), "k": "a"},     # 그림 밖으로 30 m 튀어나감
    {"name": "맵 밖", "type": "border", "p": [30, 1, 40], "outline": _rect(15, 140, 45, 160), "k": "b"},     # 그림 끝과 15 m 틈
    {"name": "맵 밖", "type": "border", "p": [-25, 1, 160], "outline": _rect(-40, 30, -10, 50), "k": "c"},    # 통째로 밖(끝에서 10 m)
    {"name": "맵 밖", "type": "border", "p": [-175, 1, 100], "outline": _rect(-200, 90, -150, 110), "k": "d"},  # 통째로 밖·멀리
        _mid, {"name": "", "type": "zone", "p": [0, 0, 0], "outline": _rect(-50, -50, 10, 10), "k": "add:z"}]:
    _fit.update({_o["k"]: _o for _o in r.fit_hazards_to_map({"hazards": [_h]}, "lm")["hazards"]})
_xs = lambda k: [q[0] for q in _fit[k]["outline"]]
_area = lambda ol: abs(sum(ol[i][0] * ol[i - 1][1] - ol[i - 1][0] * ol[i][1] for i in range(len(ol)))) / 2
_zs = lambda k: [q[1] for q in _fit[k]["outline"]]
# (끝과 만나는 모서리는 둥글게 메워져 넓이가 조금 늘어남)
eq("그림 맞추기: 튀어나간 건 그림 끝에서 잘림(넓이 ≈ 그림 안쪽 30×40)", (min(_xs("a")) >= -0.5, max(_xs("a")) <= 31, 1150 < _area(_fit["a"]["outline"]) < 1500), (True, True, True))
eq("그림 맞추기: 그림 끝과 사이 좁은 틈은 끝까지 채움", (min(_xs("b")) <= 1.0, max(_xs("b")) <= 46), (True, True))
eq("그림 맞추기: 통째로 밖이면 가장자리 10 m 띠로 들여놓고(그 자리만), 멀면 뺌",
   (min(_xs("c")) <= 1.0, 6 <= max(_xs("c")) <= 16, min(_zs("c")) >= 5, max(_zs("c")) <= 75, "d" in _fit), (True, True, True, True, False))
eq("그림 맞추기: 그림 끝에서 먼 지뢰·빨간 박스는 그대로", (_fit["minefield:100,100"] is _mid, _fit["add:z"]["outline"]), (True, _rect(-50, -50, 10, 10)))
eq("그림 맞추기: 표시 자리는 맞춘 영역 안·높이 그대로", [(0 <= _fit[k]["p"][0] <= 45, _fit[k]["p"][1]) for k in "abc"], [(True, 1)] * 3)
# 해안선: 합칠 땐 8 m 넘게 떨어진 지뢰 둘이 그림 끝까지 채워지며 겹침 → 한 영역으로
_rj = r.fit_hazards_to_map({"hazards": [
    {"name": "지뢰", "type": "minefield", "p": [130, 2, 185], "outline": _rect(120, 180, 140, 190), "k": "mz:minefield:minefield:130,185", "parts": 2},
    {"name": "지뢰", "type": "minefield", "p": [159, 4, 185], "outline": _rect(149, 180, 169, 190), "k": "minefield:159,185"},
    dict(_mid)]}, "lm")["hazards"]
_rjm = [h for h in _rj if h["type"] == "minefield" and h["k"] != "minefield:100,100"]
eq("그림 맞추기 뒤 겹친 같은 종류는 한 영역(키 = 가장 작은 구성원·구성원 수 합·그림 안)",
   (len(_rjm), _rjm[0]["k"], _rjm[0]["parts"], max(q[1] for q in _rjm[0]["outline"]) <= 200.5, 120 <= _rjm[0]["p"][0] <= 169),
   (1, "mz:minefield:minefield:130,185", 3, True, True))
r._HAZARD_BORDER = {}
r._MAP_LIMIT = {}
eq("그림 경계가 없는 맵은 그대로", r.fit_hazards_to_map({"hazards": [dict(_mid)]}, "lm")["hazards"][0]["outline"], _mid["outline"])
eq("표에 맵 밖 판정이 없는 저격 구역은 빠짐", [h["type"] for h in r.compact_map_features({"normalizedName": "hb", "hazards": [{"name": "s", "hazardType": "sniper", "position": {"x": 100, "z": 200}}]}, {})["hazards"]], [])
# BTR 정류장: 이름은 지금 언어 → 영어 → "BTR", 좌표 없는 것은 뺌
eq("BTR 정류장", r.compact_map_features({"normalizedName": "x", "btrStops": [{"name": "k1", "x": 1, "y": 2, "z": 3}, {"name": "k2", "x": 5, "z": 6}, {"name": "k3", "x": None, "z": 1}, {"name": "k4", "x": 7, "z": 8}]},
                                       {"k1": "정류장"}, {"k2": "Stop"})["btr"],
   [{"name": "정류장", "p": [1.0, 2.0, 3.0]}, {"name": "Stop", "p": [5.0, 0.0, 6.0]}, {"name": "BTR", "p": [7.0, 0.0, 8.0]}])
# ko 자료가 영어 그대로인 정류장·구역·보스 이름은 한국어로(영어 화면·한글 이름·사용자 이름표·OLI 는 그대로)
_fn = lambda lang: r.fallback_names({"btr": [{"name": "Pinewood Hotel"}, {"name": "정류장"}, {"name": "Stop"}],
                                     "bosses": [{"name": "Car Dealership", "bosses": [{"name": "Kaban"}]}, {"name": "OLI", "bosses": [{"name": "킬라"}]}],
                                     "cultists": [{"name": "Rundown Village", "label": "광신도 오두막", "bosses": [{"name": "Goons"}]}]}, lang)
_fk = _fn("ko")
eq("영어로 남은 지도 이름 → 한국어", ([b["name"] for b in _fk["btr"]], [(z["name"], z["bosses"][0]["name"]) for z in _fk["bosses"]], _fk["cultists"][0]["name"]),
   (["Pinewood Hotel", "정류장", "Stop"], [("자동차 대리점", "카반"), ("OLI", "킬라")], "광신도 오두막"))  # BTR 정류장은 게임 표기(영어) 그대로
_fe = _fn("en")
eq("영어 화면은 그대로", ([b["name"] for b in _fe["btr"]][0], _fe["bosses"][0]["name"], _fe["bosses"][0]["bosses"][0]["name"], _fe["cultists"][0]["name"]),
   ("Pinewood Hotel", "Car Dealership", "Kaban", "Rundown Village"))
# 탈출구 이름은 게임 한국어판 표기(영어) 그대로. 게임 번역이 있는 것(조명탄)만 그 번역
_xm = {"normalizedName": "x", "extracts": [
    {"name": "ex1", "faction": "pmc", "position": {"x": 1, "y": 0, "z": 1}},
    {"name": "ex2", "faction": "scav", "position": {"x": 5, "y": 0, "z": 5}},
    {"name": "ex3", "faction": "pmc", "position": {"x": 9, "y": 0, "z": 9}},
    {"name": "ex4", "faction": "pmc", "position": {"x": 12, "y": 0, "z": 12}}]}
_xko = {"ex1": "Old Gas Station", "ex2": "Klimov Street (조명탄 탈출구)", "ex3": "ZB-1011", "ex4": "새 이름"}
_xen = {"ex1": "Old Gas Station", "ex2": "Klimov Street (Flare)", "ex3": "ZB-1011", "ex4": "Brand New Exit"}
_xk = r.compact_map_features(_xm, _xko, _xen, "ko")["extracts"]
eq("탈출구 이름 = 게임 표기(영어) · 게임 번역이 있으면 그 번역 · 코드 이름 그대로",
   [(x["name"], x["en"]) for x in _xk],
   [("Old Gas Station", "Old Gas Station"), ("Klimov Street (조명탄 탈출구)", "Klimov Street (Flare)"), ("ZB-1011", "ZB-1011"), ("새 이름", "Brand New Exit")])
eq("영어 화면은 영어 · 언어를 안 넘겨도 한국어 화면과 같음", ([x["name"] for x in r.compact_map_features(_xm, _xen, _xen, "en")["extracts"]][:2],
                              [x["name"] for x in r.compact_map_features(_xm, _xko, _xen)["extracts"]][:2]),
   (["Old Gas Station", "Klimov Street (Flare)"], [x["name"] for x in _xk][:2]))
eq("고침 기록 키는 영어 이름", [x["k"] for x in r.apply_map_user({"extracts": [dict(x) for x in _xk]}, "x", "ko")["extracts"]][:1], ["ex:Old Gas Station"])
_xt = [t for t in r.build_targets({"M": {**_xm, "name": "M"}}, "x", _xko, {}, {}, set(), pose, loc_en=_xen, lang="ko") if t["kind"] == "extract"]
eq("레이더 목록도 같은 이름 + 게임 표기", sorted((t["name"], t["en"]) for t in _xt),
   sorted((x["name"], x["en"]) for x in _xk))
eq("한국어 보충 표는 없음", hasattr(r, "EXTRACT_NAME_FALLBACK"), False)
# 군즈: Knight 가 Big Pipe·Birdeye 를 데리고 나오는 맵에서만 무리 이름으로
_gm = {"normalizedName": "x", "spawns": [], "bosses": [{"mob": "bossKnight", "spawnChance": 0.2, "escorts": [{"mob": "followerBigPipe"}, {"mob": "followerBirdEye"}],
       "spawnLocations": [{"spawnKey": "G", "name": "G", "chance": 1, "positions": [{"x": 1, "z": 1}]}]}]}
eq("군즈: 호위가 Big Pipe·Birdeye 면 'Goons'", [b["name"] for z in r.boss_zones(_gm, {"bossKnight": "Knight"}, {}) for b in z["bosses"]], ["Goons"])
_s2 = {"normalizedName": "end-of-the-line", "spawns": [], "bosses": [{"mob": mb, "spawnChance": 1, "spawnLocations": [{"spawnKey": "Z", "name": "Z", "chance": 1, "positions": [{"x": 1, "z": 2}]}]} for mb in ("untarPatrolman", "untarQRF", "untarSecurity", "untarSniper", "gifter", "followerPovadyr", "followerPovadyrPhantom", "bossPovadyr")]}
eq("시즌 2: UN 병사·산타·새 보스 호위는 보스 구역에 없고, 번역이 코드 그대로인 새 보스는 공지의 이름", sorted({b["name"] for z in r.boss_zones(_s2, {"bossPovadyr": "bossPovadyr", "followerPovadyr": "경호원"}, {"bossPovadyr": "bossPovadyr"}) for b in z["bosses"]}), ["Povodyr"])
eq("시즌 2: 번역이 생기면 그 이름", r.boss_name({}, "bossPovadyr", {"bossPovadyr": "포보디르"}, {}), "포보디르")
_gm["bosses"][0]["escorts"] = [{"mob": "ExUsec"}]
eq("군즈: 호위가 다르면(쇄빙선) Knight 그대로", [b["name"] for z in r.boss_zones(_gm, {"bossKnight": "Knight"}, {}) for b in z["bosses"]], ["Knight"])
eq("군즈: 한국어 이름", r.BOSS_NAME_FALLBACK["ko"]["Goons"], "군즈")
# 열쇠 이름 표: 퀘스트 문서가 아직 없을 때(빈 dict)나 아이템 문서를 못 받았을 때의 빈 결과는 기억하지 않는다 — 기억하면 문서가 온 뒤에도 열쇠가 안 나온다
_kn_jdoc, _kn_tasks = r._jdoc, {"t": {"objectives": [{"requiredKeys": [["KID"]]}]}}
r._jdoc = lambda jm, suf: {"items": {"KID": {"name": "KID Name", "shortName": "KID ShortName"}}} if suf == "items" else {"KID Name": "열쇠 이름"}
r._key_names_cache.clear()
eq("열쇠 이름: 퀘스트 문서가 비었으면 빈 결과", r.quest_key_names("qa", "ko", {}), {})
eq("열쇠 이름: 빈 결과를 기억하지 않아 문서가 오면 나온다", r.quest_key_names("qa", "ko", _kn_tasks), {"KID": "열쇠 이름"})
r._key_names_cache.clear()
def _kn_fail(jm, suf):
    raise RuntimeError("mapdata fetch failed")
r._jdoc = _kn_fail
eq("열쇠 이름: 아이템 문서를 못 받으면 빈 결과", r.quest_key_names("qa", "ko", _kn_tasks), {})
r._jdoc = lambda jm, suf: {"items": {"KID": {"name": "KID Name", "shortName": "KID ShortName"}}} if suf == "items" else {"KID Name": "열쇠 이름"}
eq("열쇠 이름: 받기 실패도 기억하지 않는다", r.quest_key_names("qa", "ko", _kn_tasks), {"KID": "열쇠 이름"})
r._jdoc = _kn_jdoc
r._key_names_cache.clear()
# 같은 자리 목표를 합칠 때 열쇠 id 목록(key_alts)도 합친다 — 화면은 key_alts 로 칩을 그려, 안 합치면 둘째 목표의 열쇠가 목록에서 빠진다
_mk = r._merge_same_task_spots([
    {"kind": "quest", "task": "T", "x": 0.0, "y": 0.0, "z": 0.0, "objective": "A", "obj": "o1", "keys": ["열쇠1"], "key_alts": [{"id": "K1", "name": "열쇠1"}]},
    {"kind": "quest", "task": "T", "x": 1.0, "y": 0.5, "z": 1.0, "objective": "B", "obj": "o2", "keys": ["열쇠2", "열쇠1"], "key_alts": [{"id": "K2", "name": "열쇠2"}, {"id": "K1", "name": "열쇠1"}]},
    {"kind": "quest", "task": "T", "x": 1.0, "y": 0.5, "z": 1.5, "objective": "C", "obj": "o3"}])
eq("같은 자리 목표 합치기: 열쇠 이름과 열쇠 id 가 같이 합쳐짐", (len(_mk), _mk[0]["keys"], [a["id"] for a in _mk[0]["key_alts"]]), (1, ["열쇠1", "열쇠2"], ["K1", "K2"]))
# 사용자가 직접 찍은 구역(boss_user.json) — 그 맵은 게임 자료 계산 대신 이것만
r._BOSS_USER = {"maps": {"woods": [
    {"kind": "boss", "mobs": [{"mob": "bossBully", "chance": 0.3}, {"mob": "bossKnight", "chance": 0.5}], "zone": "ZoneDorm", "label": "기숙사 뒤",
     "pts": [[0, 0], [10, 0], [10, 10.04]], "shape": "poly", "main": True, "at": [5, 5]},
    {"kind": "boss", "mobs": [{"mob": "bossBully", "chance": 0.1}], "pts": [[1, 1], [2, 2]], "shape": "round", "main": False},
    {"kind": "boss", "mobs": [], "pts": [[1, 1]]},
    {"kind": "boss", "mobs": [{"mob": "bossBully", "chance": 0.1}], "pts": []},
    {"kind": "boss", "mobs": [{"mob": "bossPartisan", "chance": 0.25}], "pts": [[0, 0], [100, 50]], "shape": "any", "main": False, "at": [1, 1]},
    {"kind": "cult", "mobs": [{"mob": "sectantPriest", "chance": 0.2}], "zone": "Zone9", "pts": [[50, 50]], "shape": "hull"},
    {"kind": "cult", "mobs": [{"mob": "sectantWarrior", "chance": 0.1}], "pts": [], "shape": "any"},
    {"kind": "cult", "mobs": [{"mob": "sectantPriest", "chance": 0.3}], "pts": [[0, 0], [40, 0], [40, 40], [0, 40]], "shape": "round", "r": 300}],
    "reserve": [{"kind": "boss", "mobs": [{"mob": "bossKojaniy", "chance": 1}], "pts": [[0, 0]], "shape": "any"}]}}
_um = {"normalizedName": "woods", "spawns": [], "bosses": [{"mob": "bossKojaniy", "spawnChance": 1, "spawnLocations": [{"spawnKey": "ZoneWoodCutter", "name": "W", "chance": 1, "positions": [{"x": -2, "z": -75}]}]}]}
_uz = r.boss_zones(_um, {"bossBully": "르샬라", "ZoneDorm": "기숙사"}, {})
eq("사용자 구역: 그 맵은 게임 자료 대신 사용자 것만(보스·점이 빈 구역은 건너뜀)", len(_uz), 3)
# 표를 만든 뒤 생긴 보스(표 어느 맵에도 없는 코드)만 게임 자료로 더한다 — 표의 다른 맵에 있는 보스(위 bossKojaniy)는 더하지 않는다
_um2 = dict(_um, bosses=_um["bosses"] + [{"mob": "bossNewOne", "spawnChance": 0.4, "spawnLocations": [{"spawnKey": "ZoneNew", "name": "N", "chance": 0.5, "positions": [{"x": 7, "z": 8}]}]},
                                         {"mob": "pmcBotNew", "spawnChance": 1, "spawnLocations": []}, {"mob": "Sentry", "spawnChance": 1, "spawnLocations": []}])
_uz2 = r.boss_zones(_um2, {"bossBully": "르샬라", "ZoneDorm": "기숙사"}, {})
eq("사용자 구역: 표에 없는 새 보스만 더함(사용자 구역은 그대로 앞에)", (_uz2[:3] == _uz, [(z["pts"], z["bosses"]) for z in _uz2[3:]]), (True, [([[7.0, 8.0]], [{"name": "bossNewOne", "chance": 0.2}])]))
eq("사용자 구역: 광신도는 새 보스를 더하지 않음", len(r.boss_zones(_um2, {}, {}, cult=True)), len(r.boss_zones(_um, {}, {}, cult=True)))
eq("사용자 구역: 찍은 점 그대로 + 다각형·아이콘 자리·이름 키 번역·확률 큰 순", _uz[0],
   {"name": "기숙사", "pts": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]], "bosses": [{"name": "bossKnight", "chance": 0.5}, {"name": "르샬라", "chance": 0.3}],
    "anywhere": False, "main": True, "poly": True, "at": [5.0, 5.0], "label": "기숙사 뒤"})
eq("사용자 구역: 3점 미만은 다각형 아님(둘레 윤곽), 아이콘 끔", (_uz[1].get("poly"), _uz[1]["main"]), (None, False))
eq("사용자 구역: 맵 전역은 가운데 점 하나·아이콘 항상·아이콘 자리 무시", (_uz[2]["anywhere"], _uz[2]["pts"], _uz[2]["main"], _uz[2].get("at")), (True, [[50.0, 25.0]], True, None))
eq("사용자 구역: 광신도는 따로 + 코드형 이름은 비움 · 맵 전역은 점이 없어도 됨", [(z["name"], z["pts"], z["main"], z["anywhere"]) for z in r.boss_zones(_um, {}, {}, cult=True)],
   [("", [[50.0, 50.0]], True, False), ("", [[0.0, 0.0]], True, True), ("", [[0.0, 0.0], [40.0, 0.0], [40.0, 40.0], [0.0, 40.0]], True, False)])
eq("사용자 구역: 모서리 둥글게 = 다각형 + 반경(m, 80 까지) · 3점 미만이면 둥글기 없음", [(z.get("poly"), z.get("round")) for z in r.boss_zones(_um, {}, {}, cult=True)] + [(_uz[1].get("poly"), _uz[1].get("round"))],
   [(None, None), (None, None), (True, 80.0), (None, None)])
eq("사용자 구역: 파일에 없는 맵은 게임 자료 그대로", [z["pts"] for z in r.boss_zones({**_um, "normalizedName": "customs"}, {}, {})], [[[-2.0, -75.0]]])
r._BOSS_USER = {}
eq("먼 무리는 서로 안 섞임", sorted(sorted(p[0] for p in z["pts"]) for z in ws), [[-582, -575], [373, 459, 460]])
eq("100m 안으로 이어진 220m 이하 사슬은 한 마을", [len(z["pts"]) for z in bz if z["name"] == "A"], [3])

# 저격 스캐브 자리 — 스폰 목록의 'Snipe' 구역도 저격수 표시로(해안선 요양원 북쪽)
sm = {"normalizedName": "", "hazards": [{"name": "ScavRole/Marksman", "hazardType": "sniper", "position": {"x": 0, "y": 0, "z": 0}, "outline": []}],
      "spawns": [
          {"zoneName": "ZoneBunkeSniper", "categories": ["bot"], "sides": ["scav"], "position": {"x": -153.3, "y": 10, "z": -269.4}},
          {"zoneName": "ZoneBunkeSniper", "categories": ["bot"], "sides": ["scav"], "position": {"x": -152.3, "y": 10, "z": -269.4}},  # 1m 옆 = 하나로
          {"zoneName": "ZoneX", "categories": ["bot", "sniper"], "sides": ["scav"], "position": {"x": 10, "y": 0, "z": 10}},  # 기존 저격 구역 25m 안 = 생략
          {"zoneName": "ZoneRoad", "categories": ["bot"], "sides": ["scav"], "position": {"x": 300, "y": 0, "z": 300}},  # 일반 스캐브 = 아님
      ]}
sf = r.compact_map_features(sm, {"ScavRole/Marksman": "저격수"}, {})
sn = [h for h in sf["hazards"] if h["type"] == "sniper"]
# 맵 안 저격 구역(Marksman)은 아이콘도 영역도 없이 빠짐 — 저격수 아이콘은 스폰에서만(구역 근처 스폰도 그대로 남음)
eq("스폰 목록 저격 자리만 저격수(겹침은 하나로·맵 안 구역은 빠짐)", [(h["name"], h["p"][0], h["p"][2]) for h in sn], [("저격수", -153.3, -269.4), ("저격수", 10.0, 10.0)])
eq("맵 안 저격 구역은 위험 구역으로도 안 남음", [h for h in sf["hazards"] if h.get("ktype") == "sniper"], [])

# 메인(스토리) 퀘스트 — tarkov.dev 가 'story' 를 공개하면 상인 퀘스트와 함께 읽는다
td = {"tasks": {"a": {"id": "a", "name": "trader"}}, "story": [{"id": "ch1", "tasks": [{"id": "s1", "name": "story1"}, {"id": "a", "name": "dup"}]}]}
at = r.all_tasks(td)
_sup = set(__import__("missing_tasks").tasks())  # 빠진 퀘스트 보충은 빼고 비교
eq("스토리 퀘스트 합침", sorted(k for k in at if k not in _sup), ["a", "s1"])
eq("id 겹치면 상인 퀘스트 우선", at["a"]["name"], "trader")
eq("story 없으면 그대로", sorted(k for k in r.all_tasks({"tasks": {"a": {}}}) if k not in _sup), ["a"])

# 스토리 챕터 목표 — 고른 챕터만, 맵 변형(ground-zero-21 등)은 대표 맵으로, 구역은 중심 하나, 이름은 번역표
_orig_story = r._STORY
r._STORY = {"chapters": [{"id": "tour", "questId": "Q1", "name": "Tour", "order": 1}, {"id": "batya", "questId": "Q2", "name": "Batya", "order": 2}],
            "marks": [{"id": "o1", "chapter": "tour", "quest": "s1", "en": "Use the intercom", "points": [{"map": "shoreline", "kind": "pin", "floor": -1, "pts": [[-917.0, 265.6]]}]},
                      {"id": "o2", "chapter": "tour", "quest": "s2", "en": "Search the server room", "points": [{"map": "the-lab", "kind": "area", "floor": 0, "pts": [[0, 0], [10, 0], [10, 10], [0, 10]]}]},
                      {"id": "o3", "chapter": "batya", "quest": "s3", "en": "Locate the ambush spot", "points": [{"map": "woods", "kind": "pin", "floor": -1, "pts": [[100, 200]]}]},
                      {"id": "o4", "chapter": "batya", "quest": "s4", "en": "Find the camp", "points": [{"map": "ground-zero", "kind": "pin", "floor": -1, "pts": [[5, 5]]}]}]}
loc = {"Q1 name": "투어", "o1": "항구 내 경비 병력과 교신하기 위해 인터콤 사용하기"}
pose = {"x": -900.0, "y": 10.0, "z": 265.6, "heading": 0.0}
st = r.story_targets("tour", "shoreline", pose, loc)
eq("고른 챕터·그 맵의 목표만", [(x["task"], x["name"], x["objective"]) for x in st], [("o1", "투어", "항구 내 경비 병력과 교신하기 위해 인터콤 사용하기")])
eq("퀘스트 대상 모양(kind·story·거리)", (st[0]["kind"], st[0]["story"], st[0]["dist"], st[0]["dy"]), ("quest", "tour", 17.0, 0.0))
lab = r.story_targets("tour", "the-lab-dark", {"x": 0, "y": 0, "z": 0, "heading": None}, {})
eq("맵 변형은 대표 맵으로 · 구역은 중심 · 번역 없으면 영어", [(x["x"], x["z"], x["objective"]) for x in lab], [(5.0, 5.0, "Search the server room")])
eq("'all' 은 모든 챕터", sorted(x["task"] for x in r.story_targets("all", "ground-zero-21", pose, {})), ["o4"])
eq("챕터 안 고르면 없음", r.story_targets("", "shoreline", pose, loc), [])
eq("챕터 목록은 순서대로·번역 이름", r.story_chapters(loc), [{"id": "tour", "name": "투어"}, {"id": "batya", "name": "Batya"}])
r._STORY["marks"] += [{"id": "o5", "chapter": "tour", "quest": "s5", "en": "Reach the engine room", "points": [{"map": "shoreline", "kind": "pin", "floor": 5, "pts": [[-917.3, 265.7]]}]},
                      {"id": "o6", "chapter": "tour", "quest": "s6", "en": "Obtain the keycard", "points": [{"map": "shoreline", "kind": "pin", "floor": 5, "pts": [[-916.7, 265.9]]}]}]
dup = r.story_targets("tour", "shoreline", pose, loc)
eq("같은 자리 목표는 한 점으로 합치고 문구는 ' / '", [(x["task"], x["objective"]) for x in dup], [("o1", "항구 내 경비 병력과 교신하기 위해 인터콤 사용하기 / Reach the engine room / Obtain the keycard")])
eq("안 쓰는 payload 없음", [k for k in dup[0] if k in ("floor", "outline")], [])
eq("맵 별칭 표 공유(infected-lab→the-lab)", r.MAP_BASE.get("infected-lab"), "the-lab")
eq("지도 그림 별칭도 같은 표", r._IMG_ALIAS is r.MAP_BASE, True)
r._STORY = _orig_story

# 보스 구역 — '아무 스캐브 스폰'은 상자 대신 맵 전역 표식(점 하나), 코드형 구역 이름은 비움
am = {"bosses": [{"mob": "sectantPriest", "spawnChance": 0.2, "spawnLocations": [{"spawnKey": "ZoneSandbox", "name": "Any scav spawn", "chance": 1,
        "positions": [{"x": 0, "z": 0}, {"x": 400, "z": 0}, {"x": 0, "z": 400}, {"x": 400, "z": 400}]}]},
    {"mob": "bossKilla", "spawnChance": 0.8, "spawnLocations": [{"spawnKey": "2BDPort28", "name": "2BDPort28", "chance": 1, "positions": [{"x": 10, "z": 10}]}]}], "spawns": []}
az = r.boss_zones(am, {}, {"Any scav spawn": "Any scav spawn", "2BDPort28": "2BDPort28"})
eq("맵 전역은 점 하나·anywhere(광신도는 cultists 쪽)", [(z["anywhere"], z["pts"]) for z in r.boss_zones(am, {}, {"Any scav spawn": "Any scav spawn"}, cult=True)], [(True, [[200.0, 200.0]])])
eq("코드형 구역 이름은 비움", [z["name"] for z in az if z["bosses"][0]["name"] == "bossKilla"], [""])  # 블랙 디비전은 보스 구역에서 빠져 킬라로
# 원본에 없는 스폰 장소 보충(등대 군즈 정수장) — 같은 보스의 맵 확률, 정수장 스폰 구역 점들
lh = {"normalizedName": "lighthouse",
      "spawns": [{"zoneName": "Zone_TreatmentBeach", "position": {"x": 59, "y": 0, "z": -610}},
                 {"zoneName": "Zone_TreatmentRocks", "position": {"x": -40, "y": 0, "z": -640}},
                 {"zoneName": "Zone_Chalet", "position": {"x": -100, "y": 0, "z": -55}}],
      "bosses": [{"mob": "bossKnight", "spawnChance": 0.18, "spawnLocations": [{"spawnKey": "Zone_Chalet", "name": "Chalet", "chance": 1}]}]}
lz = r.boss_zones(lh, {}, {})
eq("등대 군즈 = 별장 + 정수장(103m 떨어진 두 점 = 상자 2개, 묶기 100m)", sorted(z["name"] for z in lz), ["Chalet", "Water Treatment Plant", "Water Treatment Plant"])
eq("정수장 확률 = 보스 맵 확률", [z["bosses"][0]["chance"] for z in lz if z["name"] == "Water Treatment Plant"], [0.18, 0.18])
eq("다른 맵엔 보충 안 함", [z["name"] for z in r.boss_zones({**lh, "normalizedName": "woods"}, {}, {})], ["Chalet"])
eq("이벤트 맵은 일반 맵 데이터로", (r.EVENT_MAPS.get("infected-lab"), r.EVENT_MAPS.get("infected-factory")), ("the-lab", "factory"))
# 레이더(PmcBot)는 보스가 아니다 — 보스 구역에서 뺀다
lab = {"normalizedName": "the-lab", "spawns": [],
       "bosses": [{"mob": "PmcBot", "spawnChance": 0.6, "spawnLocations": [{"spawnKey": "BotZoneFloor1", "name": "First Floor", "chance": 1, "positions": [{"x": -200, "y": 0, "z": -300}]}]},
                  {"mob": "bossTagilla", "spawnChance": 0.3, "spawnLocations": [{"spawnKey": "Z", "name": "Z", "chance": 1, "positions": [{"x": -210, "y": 0, "z": -310}]}]}]}
eq("레이더는 보스 구역에서 제외", [b["name"] for z in r.boss_zones(lab, {}, {}) for b in z["bosses"]], ["bossTagilla"])
# 로그는 보스 구역에서 빼고 저격수처럼 조준점 — 40m 안 점은 한 표식, 확률 = 그 구역 최대
rg = {"normalizedName": "lighthouse", "spawns": [],
      "bosses": [{"mob": "exUsecFree", "spawnChance": 0.87, "spawnLocations": [{"spawnKey": "Zone_Chalet", "name": "Chalet", "chance": 1,
                   "positions": [{"x": 0, "y": 5, "z": 0}, {"x": 20, "y": 5, "z": 0}, {"x": 300, "y": 2, "z": 0}]}]},
                 {"mob": "exUsecFree", "spawnChance": 0.44, "spawnLocations": [{"spawnKey": "Zone_Chalet", "name": "Chalet", "chance": 1, "positions": []}]}]}
eq("로그는 보스 구역에 없음", r.boss_zones(rg, {}, {}), [])
rs = r.rogue_spots(rg, {}, {})
eq("로그 조준점 = 무리마다 하나", [(h["type"], h["p"]) for h in rs], [("rogue", [10.0, 5.0, 0.0]), ("rogue", [300.0, 2.0, 0.0])])
eq("로그 이름·확률(최대) — 번역표 없으면 Rogue", rs[0]["name"], "Rogue · Chalet 87%")
eq("지도 문서 위험 구역에 로그 포함", sum(1 for h in r.compact_map_features({**rg, "extracts": [], "transits": [], "hazards": []}, {}, {})["hazards"] if h["type"] == "rogue"), 2)

# 내 탈출구: 탈출구 목록 사진 OCR 줄 → 이 맵 탈출구 영어 이름(실사진 OCR 그대로)
names = ["Entrance to Catacombs", "Ventilation Shaft", "Sewer Manhole", "Klimov Shopping Mall Exfil",
         "Pinewood Basement (Co-Op)", "Damaged House", "Crash Site", "Primorsky Ave Taxi V-Ex"]
ocr_lines = ["0.38.56", "7183201 Entrance to Catacombs", "7183202 Ventilation Shaft", "7183203 Sewer Manhole",
             "7183304 Klimov Shopping Mall Exfil", "7183205 Pinewood Basement (Co-Op)"]
eq("목록 사진 → 다섯 개", sorted(r.match_exfils(ocr_lines, names)), sorted(names[:5]))
eq("탈출구 안 '머무르십시오' 띠 → 하나(앱은 2개 미만이면 목록으로 안 봄)", sorted(r.match_exfils(["4270 422442", "0.23.37", "AT", "7183203 Sewer Manhole"], names)), ["Sewer Manhole"])
eq("오독 한 글자는 비슷한 이름으로", sorted(r.match_exfils(["Ventllation Shaft"], names)), ["Ventilation Shaft"])
eq("상관없는 글자는 안 맞춤", sorted(r.match_exfils(["0.12.00", "AT"], names)), [])
# 영어 공장 'Gate 0' 이 'Gate @' 로 읽혀도 Gate 2 를 고르지 않는다
_fac = ["Gate 2", "Gate 0", "Gate 3", "Cellars", "Med Tent Gate", "Courtyard Gate"]
eq("'Gate @' → Gate 0 (전: Gate 2)", sorted(r.match_exfils(["42*/:03 Gate @"], _fac)), ["Gate 0"])
eq("번호 없는 'Gate' 는 Gate 0·2·3 이 같은 점수라 안 고름", sorted(r.match_exfils(["Gate"], _fac)), [])
evs = [(100.0, "p1", "woods"), (5000.0, "p2", "customs"), (9000.0, "p3", "woods")]
eq("레이드 로딩 사건(시각=레이드 열쇠)", r.map_event_at(evs, 5600.0), (5000.0, "p2", "customs"))
eq("map_at 은 그대로", r.map_at(evs, 9100.0), ("woods", "p3"))

# 레이드 진영: 본 프로필(로그인) = 레이드 프로필이면 PMC, 다르면 스캐브 — 실제 로그 줄 모양(id 는 가짜)
PMC, SCAV = "a" * 24, "b" * 24
SL = (f"2026-11-06 22:46:50.100|1.3.0.1|Info|application|PrepareSelectedProfileLocally ProfileId:{PMC} AccountId:123\n"
      f"2026-11-06 22:56:11.020|1.3.0.1|Debug|application|TRACE-NetworkGameCreate profileStatus: 'Profileid: {SCAV}, Status: Busy, RaidMode: Online, Location: TarkovStreets'\n"
      f"2026-11-06 23:40:00.000|1.3.0.1|Info|application|CompleteSelectedProfile ProfileId:{PMC} AccountId:123\n"
      f"2026-11-06 23:52:49.831|1.3.0.1|Debug|application|TRACE-NetworkGameCreate profileStatus: 'Profileid: {PMC}, Status: Busy, RaidMode: Online, Location: Woods'\n"
      f"2026-02-11 20:00:00.000|0.16|Info|application|SelectProfile ProfileId:{PMC} AccountId:123\n")
sev = r.parse_side_lines(SL)
eq("진영 줄 5개 읽음(옛 SelectProfile 포함)", [k for _, k, _ in sev], ["sel", "raid", "sel", "raid", "sel"])
import time as _t
T = lambda s: _t.mktime(_t.strptime(s, "%Y-%m-%d %H:%M:%S"))
eq("다른 프로필로 들어간 레이드 = 스캐브", r.raid_side_at(sev, T("2026-11-06 23:05:00")), "scav")
eq("본 프로필로 들어간 레이드 = PMC", r.raid_side_at(sev, T("2026-11-06 23:58:00")), "pmc")
eq("레이드 기록 전 = 모름", r.raid_side_at(sev, T("2026-11-06 22:50:00")), None)
eq("레이드가 너무 오래 전 = 모름", r.raid_side_at(sev, T("2026-11-07 03:00:00")), None)
eq("본 프로필 기록이 없으면 = 모름", r.raid_side_at([e for e in sev if e[1] == "raid"], T("2026-11-06 23:05:00")), None)

# SVG 그림은 svgBounds 사각형에 깐다(리저브만 bounds 와 다름) — 타일 맵·svgBounds 없는 맵은 bounds
import json as _json
_td = _json.loads((_P(r.__file__).parent / "data" / "td_maps.json").read_text(encoding="utf-8"))["maps"]
eq("리저브 그림 = svgBounds", r.map_image_meta("reserve")["bounds"] == _td["reserve"]["svgBounds"], True)
eq("세관 그림 = bounds(svgBounds 없음)", r.map_image_meta("customs")["bounds"] == _td["customs"]["bounds"], True)
eq("연구소(타일) 그림 = bounds", r.map_image_meta("the-lab")["bounds"] == _td["the-lab"]["bounds"], True)

# 루팅 상자 종류·이름표: 지도 아이콘은 종류로 고르고, 이름표는 그 맵에 나온 종류만 붙인다
_orig_doc = r._doc
r._doc = lambda path: {"lootContainers": {"c1": {"normalizedName": "safe", "name": "c1 Name"}, "c2": {"normalizedName": "drawer", "name": "c2 Name"}}} if path == "regular/maps" else {}
_ld = r.compact_map_features({"normalizedName": "x", "lootContainers": [{"position": {"x": 1, "y": 0, "z": 1}, "lootContainer": "c1"}, {"position": {"x": 2, "y": 0, "z": 2}, "lootContainer": "zz"}]}, {})
eq("상자: 묶음·종류 칸", [c[3:] for c in _ld["loot"]], [["v", "safe"], ["b", ""]])
eq("상자: 돈·귀중품을 나눈 묶음", [r.loot_group(k) for k in ("cash-register", "jacket", "plastic-suitcase", "drawer")], ["v", "j", "s", "f"])
r.annotate_loot(_ld, {"c1 Name": "금고", "c2 Name": "서랍"}, {})
eq("상자: 이 맵에 나온 종류만 이름표", _ld["loot_names"], {"safe": "금고"})
r._doc = _orig_doc


# ── 레버·전원 탈출구 → 스위치 표(extract_conditions.SWITCHES) — 지도에서 탈출구를 누르면 강조
import extract_conditions as ec

eq("스위치 표 10개 탈출구", len(ec.SWITCHES), 10)
eq("세관 ZB-1013 = 레버 1개", [k for _, k in ec.switches_for("customs", "ex_customs_pmc_zb1013")], ["lever"])
eq("리저브 D-2 = 전원 → 버튼 순서", [k for _, k in ec.switches_for("reserve", "EXFIL_Bunker_D2")], ["power", "button"])
eq("인터체인지 대피실 = 전원 → 소변기 → 버튼", [k for _, k in ec.switches_for("interchange", "ex_interchange_pmc_saferoom")], ["power", "urinal", "button"])
eq("연구소 승강기 3곳 = 전원 → 호출 버튼", all([k for _, k in ec.switches_for("the-lab", n)] == ["power", "button"] for n in ("lab_Elevator_Cargo", "lab_Elevator_Med", "lab_Elevator_Main")), True)
eq("변형 맵(어두운 연구소)도 본 맵 표", ec.switches_for("the-lab-dark", "lab_Hangar_Gate"), ec.switches_for("the-lab", "lab_Hangar_Gate"))
eq("스위치 없는 탈출구 = 빈 목록", ec.switches_for("customs", "ex_customs_scav_gasstation"), [])
eq("스위치 id 는 40자 hex", all(len(sid) == 40 and all(c in "0123456789abcdef" for c in sid) for steps in ec.SWITCHES.values() for sid, _ in steps), True)
# compact_map_features: 스위치 좌표가 탈출구에 붙고(sw), 표에 없는 스위치 id 는 조용히 빠진다
_sw = [{"id": sid, "position": {"x": 1.0 + i, "y": 0.0, "z": 2.0}, "name": "s"} for i, (sid, _) in enumerate(ec.SWITCHES["reserve:EXFIL_Bunker_D2"])]
_m = {"normalizedName": "reserve", "name": "Reserve", "switches": _sw, "extracts": [
    {"name": "EXFIL_Bunker_D2", "faction": "pmc", "position": {"x": 0, "y": 0, "z": 0}},
    {"name": "EXFIL_Bunker", "faction": "pmc", "position": {"x": 5, "y": 0, "z": 5}}]}
_doc = r.compact_map_features(_m, {}, {})
_ex = {e["name"]: e for e in _doc["extracts"]}
eq("D-2 에 스위치 2개(순서대로)", [w["kind"] for w in _ex["EXFIL_Bunker_D2"].get("sw") or []], ["power", "button"])
eq("D-2 스위치 좌표", [round(w["p"][0]) for w in _ex["EXFIL_Bunker_D2"]["sw"]], [1, 2])
eq("벙커 문은 스위치 좌표가 문서에 없으면 sw 없음", "sw" in _ex["EXFIL_Bunker"], False)
# 스위치 층: 이름 칸 + 여는 탈출구 번호(ex, 짝이 있을 때만)
eq("switches 는 id·좌표·이름(+탈출구 번호)", all({"id", "p", "name"} <= set(w) <= {"id", "p", "name", "ex"} for w in _doc["switches"]), True)
_sw_d2 = [w for w in _doc["switches"] if w["id"] in {x["id"] for x in _ex["EXFIL_Bunker_D2"]["sw"]}]
eq("D-2 스위치는 D-2 탈출구를 가리킴", [_doc["extracts"][w["ex"]]["name"] for w in _sw_d2], ["EXFIL_Bunker_D2"] * len(_sw_d2))
eq("D-2 스위치 2개 다 층에 있음", len(_sw_d2), 2)

# 같은 탈출구 PMC·스캐브 두 줄의 조건 합치기 — 세관 옛 주유소: 스캐브 줄(조건 없음)이 먼저여도 PMC 줄의 조건이 빠지지 않게
_md = (r._doc("regular/maps") or {}).get("maps") or {}
if _md:
    _men = r._doc("regular/maps_en") or {}
    _bt = r.build_targets(_md, "customs", _men, {}, {}, set(), {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}, loc_en=_men)
    _og = [t for t in _bt if t["kind"] == "extract" and "Old Gas" in (t["name"] or "")]
    eq("옛 주유소 한 줄", len(_og), 1)
    eq("옛 주유소 열리는 판만", "sometimes" in (_og[0].get("cond") or []) if _og else None, True)

# 시즌은 pvp-season 문서를 먼저, 빠진 것은 일반 문서로(시즌 문서 실패 = 일반 그대로)
_real_doc = r._doc
_fake = {"regular/tasks": {"tasks": {"a": {"n": "일반 a"}, "b": {"n": "일반 b"}}},
         "pvp-season/tasks": {"tasks": {"b": {"n": "시즌 b"}, "s": {"n": "시즌 전용"}}}}
r._doc = lambda p: _fake.get(p)
r._jdoc_cache.clear()
_m = r._jdoc("pvp-season", "tasks")["tasks"]
eq("시즌 문서 우선 + 일반으로 채움", sorted((k, v["n"]) for k, v in _m.items()), [("a", "일반 a"), ("b", "시즌 b"), ("s", "시즌 전용")])
_fake.pop("pvp-season/tasks")
r._jdoc_cache.clear()
eq("시즌 문서 없으면 일반 그대로", sorted(r._jdoc("pvp-season", "tasks")["tasks"]), ["a", "b"])
eq("일반·PVE 는 그대로", (r._mode_doc("regular"), r._mode_doc("pve"), r._mode_doc("pvp-season")), ("regular", "pve", "pvp-season"))
r._doc = _real_doc
r._jdoc_cache.clear()

# 스토리 목표·챕터 이름 번역(data/story_loc.json) — 번역표에 없는 키만 채우고, 있는 값은 그대로
_sm = r.story_doc()
_mark = _sm["marks"][0]["id"]
_chap = f"{_sm['chapters'][0]['questId']} name"
_ko = r.with_story_loc({}, "ko")
eq("스토리 목표 한국어 채움", bool(r._HANGUL.search(_ko.get(_mark, ""))), True)
eq("스토리 챕터 이름 키 채움", _chap in _ko, True)
eq("번역표에 있는 값은 덮지 않음", r.with_story_loc({_mark: "원래 값"}, "ko")[_mark], "원래 값")
eq("영어는 그대로(같은 dict)", r.with_story_loc({"a": "b"}, "en"), {"a": "b"})
eq("러시아어도 채움", _mark in r.with_story_loc({}, "ru"), True)

# 레이드 시계 — output 로그 GameTimer 줄(실제 로그 모양 그대로)
_G = "{ts}|1.3.5.1|Info|output|GameTimer utcNow:{now} start:{st} escape:{esc} PastTime:{past} stop:01/01/0001 00:00:00 (startTime:{st2}, sessionTime:{ses})"
_c, _b = r.parse_clock_lines(_G.format(ts="2026-12-14 01:09:23.273", now="12/13/2026 16:09:23", st="12/13/2026 16:09:23", esc="12/13/2026 16:49:23", past="00:00:00.0010000", st2="12/13/2026 16:09:23", ses="00:40:00"))
eq("시계: 처음부터 들어간 판 = 40분", round(_c["end"] - _c["ts"]), 2400)
eq("시계: 전체 길이", _c["total"], 2400.0)
_c, _ = r.parse_clock_lines(_G.format(ts="2026-02-06 19:50:03.000", now="02/06/2026 10:50:03", st="02/06/2026 10:32:30", esc="02/06/2026 11:12:30", past="00:17:32.8080000", st2="", ses=""))
eq("시계: PvP 스캐브 늦은 투입 = 22분 27초 남음", round(_c["end"] - _c["ts"]), 22 * 60 + 27)
_c, _ = r.parse_clock_lines(_G.format(ts="2026-12-14 01:54:46.974", now="12/13/2026 16:54:47", st="12/13/2026 16:54:47", esc="", past="00:00:00", st2="", ses=""))
eq("시계: escape 가 빈 줄(메뉴·은신처)은 무시", _c, None)
_c, _ = r.parse_clock_lines(_G.format(ts="2026-12-14 01:00:00.000", now="13.12.2026 16:00:00", st="13.12.2026 16:00:00", esc="13.12.2026 16:35:00", past="00:00:00", st2="", ses=""))
eq("시계: 일.월.연 날짜도", round(_c["end"] - _c["ts"]), 2100)
_c, _ = r.parse_clock_lines(_G.format(ts="2026-12-14 01:00:00.000", now="?? ??", st="?? ??", esc="?? ??", past="00:05:00", st2="", ses="00:40:00"))
eq("시계: 날짜를 못 읽으면 sessionTime − PastTime", round(_c["end"] - _c["ts"]), 2100)
_c, _b = r.parse_clock_lines(_G.format(ts="2026-02-20 16:20:00.000", now="02/20/2026 07:20:00", st="02/20/2026 07:20:00", esc="02/20/2026 08:00:00", past="00:00:00", st2="", ses="00:40:00")
                             + "\n2026-02-20 16:30:00.000|1.0|Info|output|Escape dateTime update to:02/20/2026 07:49:03 from:02/20/2026 08:00:00")
eq("시계: 서버가 끝을 당기면 새 끝으로(10분 지나 19분 3초 남음)", round(_c["end"] - _c["ts"]), 19 * 60 + 3)
_now = time.time()
eq("시계 보냄: 레이드 중·이번 레이드 줄", r.raid_clock_for({"ts": _now - 10, "end": _now + 600, "total": None}, {"state": "raid", "ts": _now - 100}, _now), {"end": round(_now + 600)})
eq("시계 안 보냄: 레이드 밖", r.raid_clock_for({"ts": _now - 10, "end": _now + 600, "total": None}, {"state": "out", "ts": _now - 5}, _now), None)
eq("시계 안 보냄: 지난 레이드 줄", r.raid_clock_for({"ts": _now - 900, "end": _now + 600, "total": None}, {"state": "raid", "ts": _now - 100}, _now), None)
# tarkov.dev 문서에서 빠진 메카닉 퀘스트 보충(받은 문서에 있으면 받은 것)
import missing_tasks as _mt
_mtt = _mt.tasks()
_ret = [k for k, t in _mtt.items() if t.get("retired")]
eq("보충: 82개, 그중 게임에서 없어진 것 16개", (len(_mtt), len(_ret)), (82, 16))
eq("보충: 받은 문서가 비면 그대로(문서를 못 받은 것)", _mt.merge_tasks({}), {})
_got = {"626148251ed3bb5bcc5bd9ed": {"id": "626148251ed3bb5bcc5bd9ed", "name": "받은 것"}, "X": {"id": "X"}}
_mg = _mt.merge_tasks(_got)
eq("보충: 받은 문서에 있는 id 는 받은 것이 이김", _mg["626148251ed3bb5bcc5bd9ed"]["name"], "받은 것")
eq("보충: 없는 것만 더하고 없어진 퀘스트는 뺌", (len(_mg), [k for k in _ret if k in _mg]), (1 + 82 - 16, []))
_mr = _mt.merge_tasks(_got, "regular")
eq("보충: 모드를 주면 시즌 전용은 시즌에서만", ("6b13ebdbf644adbfe16e57c1" in _mr, "6b13ebdbf644adbfe16e57c1" in _mt.merge_tasks(_got, "pvp-season"), "626148251ed3bb5bcc5bd9ed" in _mr), (False, True, True))
eq("시즌판 심판 퀘스트: 게임 번호·앞 퀘스트·시즌에서만", [(_mt.loc("ko").get(k + " name"), _mtt[k]["gameModes"], [q["task"] for q in _mtt[k]["taskRequirements"]]) for k in ("6a5e9a5e11ef8ccb6404a18b", "6a5e9c2d9dd9659e63089e7d")], [("손쉬운 돈벌이 - 파트 1", ["pvp-season"], []), ("손쉬운 돈벌이 - 파트 2", ["pvp-season"], ["6a5e9a5e11ef8ccb6404a18b"])])
eq("새 퀘스트: 크리스마스 저녁은 모드마다 다른 번호(시즌 / 일반·PVE)", (_mtt["6b23950e626dbe7e720e00a7"]["gameModes"], _mtt["6b25cc79c2a8fe1c4a0c3054"]["gameModes"]), (["pvp-season"], ["regular", "pve"]))
_x1, _x2 = "6b23950e626dbe7e720e00a7", "6b25cc79c2a8fe1c4a0c3054"
eq("새 퀘스트: 한 번호로 받았으면 같은 퀘스트의 다른 번호는 추가 목록에서 뺌", [r._twin_done(_mtt, {_x2: "started"}, set()), r._twin_done(_mtt, {_x1: "completed"}, set()), r._twin_done(_mtt, {}, {_x1}), r._twin_done(_mtt, {}, set())], [{_x1}, {_x2}, {_x2}, set()])
_newq = [k for k in _mtt if k[:8] in ("6b23950e", "6b25cc79", "6afff818", "6b15df60")]
_qk = __import__("quest_ko").overlay(_mt.loc("ko"))
eq("새 퀘스트: 9개, 목표 번호가 서로 겹치지 않음", (len(_newq), len({o["id"] for k in _newq for o in _mtt[k]["objectives"]})), (9, sum(len(_mtt[k]["objectives"]) for k in _newq)))
eq("새 퀘스트: 목표마다 영어·한국어 문구", [o["id"] for k in ("6afff81825e7cd0e1237ed7f", "6afff81825e7cd0e1237ebd3", "6afff81825e7cd0e1237ebe4") for o in _mtt[k]["objectives"] if not (_mt.loc("en").get(o["description"]) and any("가" <= c <= "힣" for c in _qk.get(o["description"], "")))], [])
eq("새 퀘스트: 앞 퀘스트가 자료에 있는 번호", [q["task"] for k in ("6afff81825e7cd0e1237ebbb", "6afff81825e7cd0e1237ebd3", "6b15df609298d1d930024d69") for q in _mtt[k]["taskRequirements"] if q["task"] not in _mtt], [])
# 맵을 직접 골랐을 때 내 위치 없이 그 맵만 볼지
eq("직접 고른 맵: 스크린샷 없음 → 맵만", r.browse_only("customs", None, None, _now), True)
eq("직접 고른 맵: 같은 맵에서 찍은 스크린샷 → 그 자리", r.browse_only("customs", {"ts": _now - 86400 * 3}, lambda: (0.0, "p", "customs"), _now), False)
eq("직접 고른 맵: 밤 공장 스크린샷 + 공장 → 그 자리", r.browse_only("factory", {"ts": _now - 10}, lambda: (0.0, "p", "night-factory"), _now), False)
eq("직접 고른 맵: 다른 맵에서 찍은 스크린샷 → 맵만", r.browse_only("customs", {"ts": _now - 10}, lambda: (0.0, "p", "woods"), _now), True)
eq("직접 고른 맵: 맵 모르는 방금 스크린샷 → 그 자리(로그로 맵을 못 잡는 PC)", r.browse_only("customs", {"ts": _now - 10}, lambda: None, _now), False)
eq("직접 고른 맵: 맵 모르는 오래된 스크린샷 → 맵만", r.browse_only("customs", {"ts": _now - r.MAX_RAID_AGE_SEC - 60}, lambda: None, _now), True)
eq("직접 고른 맵: 로그를 못 읽어도 멈추지 않음", r.browse_only("customs", {"ts": _now - 10}, lambda: 1 / 0, _now), False)
# 자리 자료가 없는 이 맵 목표는 점 없이 목록 줄로(처치·탈출 목표는 빼고, 다른 맵 목표는 안 나옴)
_ns_maps = {"M1": {"normalizedName": "customs", "extracts": [], "transits": []}, "M2": {"normalizedName": "woods", "extracts": [], "transits": []}}
_ns_tasks = {"T": {"id": "T", "name": "T name", "objectives": [
    {"id": "o1", "description": "o1 d", "type": "other", "maps": ["M1"]},
    {"id": "o2", "description": "o2 d", "type": "shoot", "maps": ["M1"]},
    {"id": "o3", "description": "o3 d", "type": "other", "maps": ["M2"]},
    {"id": "o4", "description": "o4 d", "type": "other"},
    {"id": "o5", "description": "o5 d", "type": "mark", "maps": ["M1"], "zones": [{"map": "M1", "position": {"x": 5, "y": 0, "z": 0}}]}]}}
_ns = r.build_targets(_ns_maps, "customs", {}, _ns_tasks, {"T name": "퀘", "o1 d": "하나", "o2 d": "둘", "o3 d": "셋", "o4 d": "넷", "o5 d": "다섯"}, {"T"}, {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None})
eq("자리 모르는 목표: 이 맵 것만 목록 줄로, 점 있는 것 뒤에", [(x.get("obj"), x.get("dist"), x.get("nospot"), "x" in x) for x in _ns], [("o5", 5.0, None, True), ("o1", None, True, False)])
_az = {"T": {"objectives": [{"id": "o1"}, {"id": "o2", "zones": [{"map": "M", "position": {"x": 1, "y": 0, "z": 1}}]}]}}
_mt.add_zones(_az, {"o1": [{"map": "M", "position": {"x": 9, "y": 0, "z": 9}}], "o2": [{"map": "M", "position": {"x": 7, "y": 0, "z": 7}}], "없는 목표": []})
eq("자리 표: 자리 없는 목표에만 붙임", [o["zones"][0]["position"]["x"] for o in _az["T"]["objectives"]], [9, 1])
eq("자리 모르는 목표: 다른 맵에서는 그 맵 것만", [x.get("obj") for x in r.build_targets(_ns_maps, "woods", {}, _ns_tasks, {"o3 d": "셋"}, {"T"}, {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None})], ["o3"])
eq("보충 문구: 한국어 이름 있으면 한국어", _mt.loc("ko").get("625d6ff5ddc94657c21a1625 name"), "네트워크 제공자 - 파트 1")
eq("보충 문구: 한국어 없으면 영어", _mt.loc("ko").get("625d6ffcaa168e51321d69d7 name"), "Assessment - Part 1")
eq("보충 문구: 러시아어가 없으면 영어로", _mt.loc("ru").get("625d6ffcaa168e51321d69d7 name"), "Assessment - Part 1")
eq("새 빛을 향하여: 임시 id 는 24자리 16진수(엔진 id 검사 통과)", all(len(k) == 24 and int(k, 16) >= 0 for k in _mtt), True)
eq("새 빛을 향하여: 한국어 이름", _mt.loc("ko").get("625d700cc48e6c62a440fab5 name"), "빛을 향하여 - 첫 인사")
eq("새 빛을 향하여: 중국어 이름 있음", bool(_mt.loc("zh").get("6a880acc9216d0f5aa078305 name")), True)
eq("새 빛을 향하여: 앞 퀘스트 연결(게임 번호로 옮긴 것)", _mtt["625d700cc48e6c62a440fab5"]["taskRequirements"][0]["task"], "6a88255e8636c03a2d09ba37")
_al = _mt.aliases()
eq("번호 옮김: 옛 임시 id 는 표에만 남고 새 번호로 들어 있음", (len(_al), [k for k in _al if k in _mtt], [v for v in _al.values() if v not in _mtt]), (16, [], []))
eq("치고 빠지기: 게임 번호·스키어·한국어 이름", (_mtt["6b153bb222aeb3a13ef81306"]["trader"], _mt.loc("ko").get("6b153bb222aeb3a13ef81306 name")), ("58330581ace78e27b8b10cee", "[UNTAR Control] 치고 빠지기"))
_hr = [[(q["x"], q["z"]) for l in o.get("possibleLocations") or [] for q in l["positions"]] for o in _mtt["ffffffff0000000000000416"]["objectives"]]
eq("솔직한 리뷰: 정찰 자리 세 목표(하수 처리장은 후보 두 곳), 은신처·대화 목표는 자리 없음", [len(v) for v in _hr], [1, 1, 2, 0, 0])
_hs = __import__("json").loads((_P(r.__file__).parent / "data" / "btr_model.json").read_text(encoding="utf-8"))["maps"]["lighthouse"]["stops"]
eq("솔직한 리뷰: 자리가 BTR 정류장과 같음", _hr[:3], [[(_hs[k]["x"], _hs[k]["z"]) for k in ks] for ks in (("p4",), ("p6",), ("p3", "p2"))])
eq("번호 옮김: 옮긴 뒤에도 이름·목표 문구가 나옴", (_mt.loc("ko").get(_mtt["6a880f5d9438980c42076efe"]["name"]), bool(_mt.loc("en").get(_mtt["6a880f5d9438980c42076efe"]["objectives"][0]["description"]))), ("빛을 향하여 - 거짓된 연락", True))
eq("번호 옮김: 앞 퀘스트가 없는 번호를 가리키지 않음", [(k, q["task"]) for k, t in _mtt.items() for q in t.get("taskRequirements") or [] if isinstance(q.get("task"), str) and q["task"].startswith("ffffffff") and q["task"] not in _mtt], [])
import manual_quests as _mq
eq("번호 옮김: 손 표시의 옛 id 를 새 번호로 읽고 알려 줌", (_mq.set_all({"pvp": ["ffffffff000000000000041d", "625d6ff5ddc94657c21a1625"], "season": ["ffffffff0000000000000501"]}), sorted(_mq.get("pvp")), sorted(_mq.get("season"))),
   ({"ffffffff000000000000041d": "6a880f5d9438980c42076efe", "ffffffff0000000000000501": "6b13eec0a832ab56bd9466c3"}, ["625d6ff5ddc94657c21a1625", "6a880f5d9438980c42076efe"], ["6b13eec0a832ab56bd9466c3"]))
eq("번호 옮김: 옮길 것이 없으면 빈 표", _mq.set_all({"pvp": ["625d6ff5ddc94657c21a1625"]}), {})
_mq.set_all({})
eq("Forklift Certified: 진짜 게임 id(로그 자동 반영)·공장 목표 12개", (_mt.loc("en").get("669fa394e0c9f9fafa082897 name"), len(_mtt["669fa394e0c9f9fafa082897"]["objectives"])), ("Forklift Certified", 12))
eq("Capacity Check: 앞 퀘스트 = Forklift Certified 포함", "669fa394e0c9f9fafa082897" in [q["task"] for q in _mtt["669fa3a1c26f13bd04030f37"]["taskRequirements"]], True)
eq("Capacity Check: 설치 목표 3개 = 공구 세트(카드 '퀘스트에 필요')", [o.get("items") for o in _mtt["669fa3a1c26f13bd04030f37"]["objectives"] if o["type"] == "plantItem"], [["590c2e1186f77425357b6124"]] * 3)
eq("직접 추가: 물건 목표(giveItem·plantItem·findItem)에 items 빈 것 없음", [(k, o["id"]) for k, t in _mtt.items() for o in t["objectives"] if o["type"] in ("giveItem", "plantItem", "findItem") and not o.get("items")], [])
eq("할로윈(끝난 행사) 퀘스트는 안 넣음", any("Halloween" in v or "Rumors" == v for v in _mt.loc("en").values()), False)
eq("스토리 장(Boreas)은 앞 퀘스트로 안 씀", _mtt["ffffffff0000000000000360"]["taskRequirements"], [])
import quest_tracker as _qtm  # noqa: E402

_trk = _qtm.get_tracker()
_trk.all_status = lambda game_mode=None: {}  # 이 PC 의 실제 진행에 따라 결과가 달라지지 않게
_fc = {x["id"]: x for x in r.quest_candidates("ko", "regular", "woods")}
eq("직접 추가: 좌표 없는 보충 퀘스트도 목표 맵이 삼림이면 삼림에서 위로(here)", _fc["ffffffff000000000000050c"]["here"], True)
eq("직접 추가: 게임에서 없어진 퀘스트·시즌 전용은 일반 후보에 없음", [k for k in _ret + ["6b13ebdbf644adbfe16e57c1", "ffffffff0000000000000506"] if k in _fc], [])
_fs = {x["id"]: x for x in r.quest_candidates("ko", "pvp-season", "customs")}
eq("직접 추가: 시즌에서는 심판 퀘스트가 시즌 번호로만", [k in _fs for k in ("6a5e9a5e11ef8ccb6404a18b", "66058cb22cee99303f1ba067", "ffffffff0000000000000506")], [True, False, True])
del _trk.all_status
_cc = {x["id"]: x for x in r.quest_candidates("ko", "regular", "customs")}
eq("직접 추가: 삼림 퀘스트는 세관에서 위로 안 옴", _cc["ffffffff000000000000050c"]["here"], False)
# 진행 중 퀘스트 열쇠 → 앱 '내 열쇠' 자동(대체 열쇠·neededKeys 포함, 진행 중 아닌 퀘스트는 빼고)
_qt = {"T1": {"objectives": [{"requiredKeys": [["K1", "K2"], ["K3"]]}, {"requiredKeys": []}], "neededKeys": [{"keys": [{"id": "K4"}]}]},
       "T2": {"objectives": [{"requiredKeys": [["K9"]]}]}}
eq("퀘스트 열쇠: 진행 중 T1 만", r.quest_key_ids(_qt, {"T1"}), ["K1", "K2", "K3", "K4"])
eq("퀘스트 열쇠: 진행 중 없으면 빈 목록", r.quest_key_ids(_qt, set()), [])
eq("퀘스트 열쇠: 없는 퀘스트 id 는 무시", r.quest_key_ids(_qt, {"T2", "없음"}), ["K9"])
# BTR 출발 신호 — 경고 줄 시각 + 스택 줄 OnReadyToDeparture(실제 로그 모양 그대로)
_W = "{ts}|1.3.5.1.49322|Warn|output|Can not play a disabled audio source\nAudio.ReverbSubsystem.ReverbSimpleSource:StartScheduledPlayback(Double, AudioClip, AudioClip)\nBetterSource:PlayScheduled(Double, AudioClip, AudioClip, Single, Boolean)\nAudio.Vehicles.BTR.BtrSoundController:OnReadyToDeparture(BtrReadyToDepartureEvent)\nEFT.GlobalEvents.BaseEvent:Invoke()\n"
_log = (_W.format(ts="2026-12-16 02:01:25.005") + "2026-12-16 02:02:00.000|1|Info|output|다른 줄\n" + _W.format(ts="2026-12-16 02:04:09.421")
        + _W.format(ts="2026-12-16 02:04:10.000")).encode()
_d, _tail = r.btr_departures_in(_log)
eq("BTR 신호: 시각 2개(2초 안 겹침은 하나)", [time.strftime("%H:%M:%S", time.localtime(x)) for x in _d], ["02:01:25", "02:04:09"])
eq("BTR 신호: 조각 마지막 시각", time.strftime("%H:%M:%S", time.localtime(_tail)), "02:04:10")
_part = b"Audio.Vehicles.BTR.BtrSoundController:OnReadyToDeparture(BtrReadyToDepartureEvent)\n"
eq("BTR 신호: 조각 맨 앞 신호는 앞 조각 마지막 시각", r.btr_departures_in(_part, 1234.0)[0], [1234.0])
eq("BTR 신호: 신호 없으면 빈 목록", r.btr_departures_in(b"2026-12-16 02:00:00.000|1|Info|output|x\n")[0], [])
_rc = r.raid_clock_for({"ts": _now - 900, "end": _now + 600, "total": 2400, "deps": [_now - 800, _now - 300]}, {"state": "raid", "ts": _now - 950}, _now)
eq("시계에 출발 신호 실어 보냄", _rc.get("btr_dep"), [round(_now - 800, 1), round(_now - 300, 1)])
eq("출발 신호 없으면 키 없음", "btr_dep" in r.raid_clock_for({"ts": _now - 10, "end": _now + 600, "total": None}, {"state": "raid", "ts": _now - 100}, _now), False)
# BTR 노선 모델 — 삼림·시내·등대만, 노선 4개씩
eq("BTR 모델: 삼림 노선 4개", len((r.btr_model_for("woods") or {}).get("routes") or []), 4)
eq("BTR 모델: 등대 정차 60~80초(로그와 맞는 값)", (r.btr_model_for("lighthouse") or {}).get("pause"), [60, 80])
eq("BTR 모델: 세관은 없음", r.btr_model_for("customs"), None)

# 새 환승은 번역 문서에 글이 없어 내부 키가 그대로 온다 → 목적지 맵 이름으로(없으면 주어진 말)
_d0 = r._doc
r._doc = lambda path: {"maps": {"M9": {"normalizedName": "end-of-the-line", "name": "M9 Name"}}} if path == "regular/maps" else _d0(path)
eq("환승 이름: 번역 있음 / 키 그대로 → 목적지 맵 이름 / 목적지도 모름 → 주어진 말",
   [r._transit_name({"K": "공장으로 이동"}, {"description": "K"}, "transit"), r._transit_name({"tr_x_DESC": "tr_x_DESC"}, {"description": "tr_x_DESC", "map": "M9"}, "transit"),
    r._transit_name({}, {"description": "tr_x_DESC", "map": {"id": "M9"}}, "transit"), r._transit_name({}, {"description": "tr_y_DESC", "map": "없음"}, "transit")],
   ["공장으로 이동", "End of the Line", "End of the Line", "transit"])
r._doc = _d0
print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
import sys as _sys
_sys.exit(1 if fails else 0)
