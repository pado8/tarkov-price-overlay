"""12-04 퀘스트 구역 점 자리 보정(radar.ZONE_SPOT_FIX) — 네트워크 없이. python test_zone_spot_fix.py"""
import copy

import radar

RES = "5704e5fad2720bc05b8b4567"
MAPS = {RES: {"id": RES, "normalizedName": "reserve", "name": "r"}}


def task(zid, x, z, outline=None):
    return {"t": {"id": "t", "name": "벙커", "objectives": [
        {"id": "o", "type": "visit", "description": "d", "maps": [RES],
         "zones": [{"id": zid, "map": RES, "position": {"x": x, "y": -9.0, "z": z}, "outline": outline or []}]}]}}


def item(obj, pos, me=(0.0, 0.0)):
    t = {"t": {"id": "t", "name": "물건", "objectives": [{"id": obj, "type": "findQuestItem", "description": "d", "maps": [RES],
         "possibleLocations": [{"map": RES, "positions": [{"x": x, "y": y, "z": z} for x, y, z in pos]}]}]}}
    return radar.build_targets(MAPS, "reserve", {}, t, {}, {"t"}, {"x": me[0], "y": 0.0, "z": me[1], "heading": 0.0})


def box(cx, cz, hx=20.0, hz=10.0):
    return [{"x": cx + a * hx, "y": 0, "z": cz + b * hz} for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def spots(tasks):
    got = radar.build_targets(MAPS, "reserve", {}, tasks, {}, {"t"}, {"x": -147.0, "y": -8.9, "z": 60.0, "heading": 0.0})
    return sorted((t["x"], t["z"]) for t in got if t["kind"] == "quest")


def main():
    for zid, fx in [(k, f) for k, l in radar.ZONE_SPOT_FIX.items() for f in l]:
        tasks = task(zid, *fx["old"])
        before = copy.deepcopy(tasks)
        assert spots(tasks) == sorted((x, z) for x, _y, z in fx["spots"]), (zid, spots(tasks))
        assert tasks == before, "받아 둔 원본 문서를 바꾸면 안 된다"
        # 원본이 고쳐지면(자리가 바뀌면) 원본을 그대로 쓴다
        assert spots(task(zid, fx["old"][0] + 5, fx["old"][1])) == [(round(fx["old"][0] + 5, 1), round(fx["old"][1], 1))], zid
    assert (-147.0, 67.3) in spots(task("prapor_025_area_3", -149.41, 50.0)), "사용자가 '부가 목표 달성'을 본 자리"
    assert spots(task("other", -149.41, 50.0)) == [(-149.4, 50.0)], "다른 구역은 그대로"
    # 자리값이 윤곽 가운데와 3~100m 어긋나면 윤곽 가운데(그라운드 제로 21+ 네 구역), 그 밖에는 그대로
    assert spots(task("z", -15.4, 68.9, box(18.5, 41.0))) == [(18.5, 41.0)], "43.9m 밀린 구역 → 윤곽 가운데"
    assert spots(task("z", 20.0, 41.0, box(18.5, 41.0))) == [(20.0, 41.0)], "1.5m 차이는 그대로"
    assert spots(task("z", 443.0, 67.7, box(886.3, 132.7))) == [(443.0, 67.7)], "윤곽이 깨진 구역(448m)은 그대로"
    # 퀘스트 아이템 후보: 붙은 것은 한 곳, 나머지는 모두 — 가장 가까운 것만 alt 아님
    got = item("o", [(50, 0, 0), (51, 0, 1), (10, 0, 0), (200, 0, 0)])
    assert [(t["x"], t["cand"], t["alt"]) for t in got] == [(10.0, 3, False), (50.0, 3, True), (200.0, 3, True)], got
    got = item("o", [(50, 0, 0), (51, 0, 1), (10, 0, 0), (200, 0, 0)], me=(190.0, 0.0))
    assert [(t["x"], t["alt"]) for t in got] == [(200.0, False), (50.0, True), (10.0, True)], got
    got = item("o", [(50, 0, 0), (52, 0, 1)])
    assert len(got) == 1 and "cand" not in got[0] and "alt" not in got[0], "한 곳으로 모이면 후보 표시 없음"
    got = item("o", [(50, 0, 0), (50, 6, 0)])
    assert len(got) == 2, "높이가 다르면 다른 자리"
    got = item("675c37d2da4b531ba8daaadd", [(46.8, 4.46, -58.1)])
    assert [t["y"] for t in got] == [5.9], "2층 바닥 물건이 1층으로 보이지 않게"
    # '지역 이동하기' 목표 = 이 맵 트랜짓 자리
    mp = {RES: {**MAPS[RES], "transits": [{"id": "17", "description": "tr", "position": {"x": 5, "y": 1, "z": 6}}, {"id": "16", "description": "tr2", "position": {"x": 9, "y": 1, "z": 9}}]}}
    t = {"t": {"id": "t", "name": "이동", "objectives": [{"id": "o", "type": "extract", "description": "d", "exitName": "REZ_TRANSIT_17", "maps": [RES]}]}}
    got = [x for x in radar.build_targets(mp, "reserve", {}, t, {}, {"t"}, {"x": 0.0, "y": 0.0, "z": 0.0, "heading": 0.0}) if x["kind"] == "quest"]
    assert [(x["x"], x["z"]) for x in got] == [(5.0, 6.0)], got
    print("OK zone spot fix")


if __name__ == "__main__":
    main()
