"""12-04 퀘스트 구역 점 자리 보정(radar.ZONE_SPOT_FIX) — 네트워크 없이. python test_zone_spot_fix.py"""
import copy

import radar

RES = "5704e5fad2720bc05b8b4567"
MAPS = {RES: {"id": RES, "normalizedName": "reserve", "name": "r"}}


def task(zid, x, z):
    return {"t": {"id": "t", "name": "벙커", "objectives": [
        {"id": "o", "type": "visit", "description": "d", "maps": [RES],
         "zones": [{"id": zid, "map": RES, "position": {"x": x, "y": -9.0, "z": z}}]}]}}


def spots(tasks):
    got = radar.build_targets(MAPS, "reserve", {}, tasks, {}, {"t"}, {"x": -147.0, "y": -8.9, "z": 60.0, "heading": 0.0})
    return sorted((t["x"], t["z"]) for t in got if t["kind"] == "quest")


def main():
    for zid, fx in radar.ZONE_SPOT_FIX.items():
        tasks = task(zid, *fx["old"])
        before = copy.deepcopy(tasks)
        assert spots(tasks) == sorted((x, z) for x, _y, z in fx["spots"]), zid
        assert tasks == before, "받아 둔 원본 문서를 바꾸면 안 된다"
        # 원본이 고쳐지면(자리가 바뀌면) 원본을 그대로 쓴다
        assert spots(task(zid, fx["old"][0] + 5, fx["old"][1])) == [(round(fx["old"][0] + 5, 1), round(fx["old"][1], 1))], zid
    assert (-147.0, 67.3) in spots(task("prapor_025_area_3", -149.41, 50.0)), "사용자가 '부가 목표 달성'을 본 자리"
    assert spots(task("other", -149.41, 50.0)) == [(-149.4, 50.0)], "다른 구역은 그대로"
    print("OK zone spot fix")


if __name__ == "__main__":
    main()
