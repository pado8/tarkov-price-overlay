"""12-19 주말 점검 map-022·map-017 시험.
- map-022: 그라운드 제로 개별 지뢰 2곳(손 자료 HAND_HAZARDS — 테라그룹 (-45,32) 는 12-05 사용자 결정으로 뺌)이 두 맵(GZ·GZ 21+)에 똑같이 들어가고 이름은 같은 맵 지뢰 이름을 따른다.
- map-017: 게임 자료에 조건 키가 있는 환승만 cond=1(조건 문구는 짓지 않는다).
실행: .venv/Scripts/python.exe -X utf8 test_map_hand.py"""
import radar

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


def mine_map(slug):
    return {"normalizedName": slug, "hazards": [
        {"name": "MINE_KEY", "hazardType": "minefield", "position": {"x": 0, "y": 0, "z": 0},
         "outline": [{"x": 0, "z": 0}, {"x": 5, "z": 0}, {"x": 5, "z": 5}]}]}


for slug in ("ground-zero", "ground-zero-21"):
    hz = radar.compact_map_features(mine_map(slug), {"MINE_KEY": "지뢰"}, {"MINE_KEY": "Landmine"}, "ko")["hazards"]
    mf = [h for h in hz if h["type"] == "minefield"]
    eq(f"{slug}: 자료 지뢰 1 + 손 자료 2", len(mf), 3)
    eq(f"{slug}: 손 자료 자리", sorted(tuple(h["p"]) for h in mf[1:]), sorted([(60.4, 23.6, 170.8), (91.9, 22.9, -39.5)]))
    eq(f"{slug}: 이름은 같은 맵 지뢰 이름", {h["name"] for h in mf}, {"지뢰"})
    eq(f"{slug}: 팔각형 윤곽", [len(h["outline"]) for h in mf[1:]], [8, 8])
eq("다른 맵엔 손 자료 없음", len(radar.compact_map_features(mine_map("woods"), {}, {}, "ko")["hazards"]), 1)

tr_map = {"normalizedName": "shoreline", "transits": [
    {"description": "D1", "position": {"x": 1, "y": 0, "z": 1}, "conditions": "SHO_TRANSIT_25_COND"},
    {"description": "D2", "position": {"x": 2, "y": 0, "z": 2}, "conditions": None},
    {"description": "D3", "position": {"x": 3, "y": 0, "z": 3}}]}
tr = radar.compact_map_features(tr_map, {"D1": "터미널로 이동", "D2": "등대로 이동", "D3": "x"}, {}, "ko")["transits"]
eq("조건 키가 있는 환승만 cond=1", [t.get("cond") for t in tr], [1, None, None])
eq("이름은 그대로(문구를 짓지 않음)", tr[0]["name"], "터미널로 이동")

print("\n" + ("전부 통과" if not fails else f"실패 {fails}"))
raise SystemExit(1 if fails else 0)
