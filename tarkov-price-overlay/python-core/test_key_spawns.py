"""열쇠 '나오는 곳' 시험 — 네트워크 없이 맵·아이템 문서를 흉내 낸다. 실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_key_spawns.py
① 아이템 id → 맵별 자리 색인 ② 변형 맵(밤 공장·어두운 연구소)은 본 맵으로 합치고 같은 자리는 한 번
③ 이벤트 맵(오염된 연구소)도 본 맵으로 ④ 내 위치 기준 가까운 순·거리·방향 ⑤ 지금 맵 + 다른 맵별 개수(많은 순)
⑥ 좌표 없는 열쇠 = no_coords ⑦ 열쇠 아님 = not_key ⑧ 문서에 없는 아이템 = not_key(문서가 비면 None)."""
import radar as R

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


def spot(x, y, z, *items):
    return {"position": {"x": x, "y": y, "z": z}, "items": list(items)}


KEY_A, KEY_B, KEY_C, GUN = "keyA", "keyB", "keyC", "gun1"
MAPS = {
    "m1": {"normalizedName": "customs", "name": "Customs", "lootLoose": [
        spot(100, 1, 100, KEY_A, GUN), spot(10, 1, 10, KEY_A), spot(50, 2, 50, KEY_A)]},
    "m2": {"normalizedName": "factory", "name": "Factory", "lootLoose": [spot(5, 0, 5, KEY_B)]},
    "m3": {"normalizedName": "night-factory", "name": "Night Factory", "lootLoose": [
        spot(5.1, 0, 5.1, KEY_B), spot(30, 0, 30, KEY_B, KEY_A)]},  # 첫 자리 = 본 맵과 같은 자리(0.5m 안)
    "m4": {"normalizedName": "the-lab-dark", "name": "Lab dark", "lootLoose": [spot(1, 1, 1, KEY_A)]},
    "m5": {"normalizedName": "infected-lab", "name": "Lab infected", "lootLoose": [spot(2, 2, 2, KEY_A)]},
    "m6": {"normalizedName": "the-lab", "name": "The Lab", "lootLoose": []},
    "m7": {"normalizedName": "woods", "name": "Woods", "lootLoose": [{"position": {"x": "?"}, "items": [KEY_A]}]},  # 깨진 좌표는 건너뜀
}
ITEMS = {KEY_A: {"types": "['keys']", "shortName": "KA short"}, KEY_B: {"types": ["keys"]}, KEY_C: {"types": "['keys']"}, GUN: {"types": "['gun', 'wearable']"}}
DOCS = {"regular/maps": {"maps": MAPS}, "regular/items": {"items": ITEMS},
        "regular/maps_ko": {"Customs": "세관", "Factory": "공장", "The Lab": "연구소"}, "regular/maps_en": {},
        "regular/items_en": {"KA short": "Dorm 220"}}
R._doc = lambda path: DOCS.get(path)

idx = R.build_spawn_index(MAPS)
eq("① 세관 열쇠A 3곳", len(idx[KEY_A]["customs"]), 3)
eq("① 총도 색인엔 있음", sorted(idx[GUN]), ["customs"])
eq("② 밤 공장 → 공장, 같은 자리 하나", len(idx[KEY_B]["factory"]), 2)
eq("② 밤 공장 자리의 열쇠A → 공장", idx[KEY_A].get("factory"), [[30.0, 0.0, 30.0]])
eq("③ 어두운·오염된 연구소 → 연구소", sorted(map(tuple, idx[KEY_A]["the-lab"])), [(1.0, 1.0, 1.0), (2.0, 2.0, 2.0)])
eq("② 변형 맵 이름은 색인에 없음", {"night-factory", "the-lab-dark", "infected-lab"} & set(idx[KEY_A]), set())
eq("깨진 좌표 건너뜀", "woods" in idx[KEY_A], False)

rows = R.spawn_rows(idx[KEY_A]["customs"], {"x": 0.0, "y": 1.0, "z": 0.0, "heading": 0.0})
eq("④ 가까운 순", [r["p"][0] for r in rows], [10.0, 50.0, 100.0])
eq("④ 거리", rows[0]["dist"], 14.1)
eq("④ 방향(북동 = 오른쪽 45°)", rows[0]["rel"], 45.0)
eq("④ 높이 차", rows[1]["dy"], 1.0)
eq("④ 위치 없으면 거리 None", R.spawn_rows([[1, 2, 3]], None)[0]["dist"], None)


class Svc(R.RadarService):
    def __init__(self):  # 스크린샷·로그 감시 없이 state 만 흉내
        pass

    def state(self, lang="ko", game_mode="regular", **kw):
        return {"map": {"id": "customs", "name": "세관"}, "shot": {"x": 0.0, "y": 1.0, "z": 0.0, "heading": 0.0}}


R._spawn_cache.clear()
svc = Svc()
r = svc.key_spawns(KEY_A, "ko", "regular")
eq("⑤ 지금 맵 자리", len(r["spawns"]), 3)
eq("⑤ 가장 가까운 거리", r["spawns"][0]["dist"], 14.1)
eq("⑤ 다른 맵(많은 순, 이름 번역)", [(o["name"], o["n"]) for o in r["others"]], [("연구소", 2), ("공장", 1)])
eq("⑤ 전체 개수", r["total"], 6)
eq("⑤ reason 없음", r["reason"], None)
eq("⑤ 아이콘 글자(영문 짧은 이름)", r["short"], "Dorm 220")
r = svc.key_spawns(KEY_A, "ko", "regular", map_slug="night-factory")
eq("⑤ 변형 맵으로 물어도 본 맵 자리", (len(r["spawns"]), r["spawns"][0]["dist"]), (1, None))
r = svc.key_spawns(KEY_A, "ko", "regular", map_slug="customs")
eq("⑤ 지금 맵과 같은 맵을 지정하면 거리 있음", (len(r["spawns"]), r["spawns"][0]["dist"], r["map"]["name"]), (3, 14.1, "세관"))
eq("⑥ 좌표 없는 열쇠", svc.key_spawns(KEY_C)["reason"], "no_coords")
eq("⑦ 총 = 열쇠 아님", svc.key_spawns(GUN)["reason"], "not_key")
eq("⑧ 문서에 없는 아이템", svc.key_spawns("nope")["reason"], "not_key")
eq("빈 id", svc.key_spawns("")["reason"], "no_item")
DOCS["regular/items"] = {"items": {}}
eq("⑧ 아이템 문서가 비면 판정 보류(None)", R.is_key_item(KEY_A), None)

# ⑨ 열쇠 무더기(한 지점 후보 열쇠 KEY_PILE_MIN 종 이상)는 열쇠 스폰 자리로 안 친다 — 기숙사 114호가 시내 무더기로 찍히지 않게
PILE = [f"pk{i}" for i in range(R.KEY_PILE_MIN - 1)]
PILE_ITEMS = {i: {"types": ["keys"]} for i in PILE + ["k114", "kboth"]}
PILE_ITEMS["food"] = {"types": ["provisions"]}
PMAPS = {
    "s": {"normalizedName": "streets-of-tarkov", "lootLoose": [
        spot(1, 0, 1, *PILE, "k114", "food", "kboth"),  # 열쇠 21종 = 무더기
        spot(5, 0, 5, *PILE[:R.KEY_PILE_MIN - 2], "kboth")]},  # 열쇠 19종 = 무더기 아님(경계)
    "c": {"normalizedName": "customs", "lootLoose": [spot(9, 0, 9, "kboth")]},
}
pidx = R.build_spawn_index(PMAPS, R.key_ids_of(PILE_ITEMS))
eq("⑨ 무더기에만 있던 열쇠 = 자리 없음", pidx.get("k114"), None)
eq("⑨ 무더기 지점의 열쇠 아닌 아이템은 그대로", sorted(pidx.get("food") or {}), ["streets-of-tarkov"])
eq("⑨ 19종 지점은 남고 무더기 지점만 빠짐", (len(pidx["kboth"]["streets-of-tarkov"]), len(pidx["kboth"]["customs"])), (1, 1))
eq("⑨ key_ids 를 안 주면 예전처럼 전부", len(R.build_spawn_index(PMAPS)["k114"]["streets-of-tarkov"]), 1)
DOCS["regular/maps"] = {"maps": PMAPS}
DOCS["regular/items"] = {"items": PILE_ITEMS}
R._spawn_cache.clear()
_r = svc.key_spawns("k114", map_slug="streets-of-tarkov")
eq("⑨ 무더기에만 있던 열쇠 → 무더기 지점을 대신 알려 줌(pile 표시)", (_r["reason"], _r.get("pile"), _r["total"], len(_r["spawns"])), (None, True, 1, 1))
_r = svc.key_spawns("kboth", map_slug="streets-of-tarkov")
eq("⑨ 전용 자리가 있는 열쇠는 무더기 지점을 섞지 않음", (_r.get("pile"), _r["total"]), (None, 2))
PILE_ITEMS["knone"] = {"types": ["keys"]}
eq("⑨ 어디에도 없는 열쇠는 그대로 no_coords", svc.key_spawns("knone")["reason"], "no_coords")
eq("⑨ 기준 숫자 = 사이트와 같은 20", R.KEY_PILE_MIN, 20)

# ⑩ 직접 확인한 자리의 층(SPAWN_FLOOR_FIX) — 시내 파인우드 호텔 2층 로비(높이 약 5 m)
eq("⑩ 호텔 2층 로비 자리 = 2층", R.spawn_floor("streets-of-tarkov", [-40.86, 5.04, 41.91]), "Second_Floor")
eq("⑩ 같은 자리라도 높이가 다르면(1층) 보정 안 함", R.spawn_floor("streets-of-tarkov", [-40.86, 0.5, 41.91]), None)
eq("⑩ 다른 맵·먼 자리는 None", (R.spawn_floor("customs", [-40.86, 5.04, 41.91]), R.spawn_floor("streets-of-tarkov", [0, 5, 0])), (None, None))
eq("⑩ 줄마다 floor 칸", [r["floor"] for r in R.spawn_rows([[-40.86, 5.04, 41.91], [10, 1, 10]], None, "streets-of-tarkov")], ["Second_Floor", None])


print("전부 통과" if not fails else f"실패 {fails}")
raise SystemExit(1 if fails else 0)
