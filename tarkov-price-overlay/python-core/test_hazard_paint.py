"""12-05 붓으로 칠한 위험 구역(data/hazard_paint.json): 칠한 맵은 계산한 위험 영역 대신 칠한 모양만, 점 표시(저격수)는 그대로.
캐시 자료가 없으면 건너뜀."""
import sys

import radar as R

real = R.hazard_paint_doc
R.hazard_paint_doc = lambda: {}  # 기준은 칠한 것이 없을 때의 계산 모양(실제 파일에 삼림이 칠해져 있어도)
with R._data_lock:
    R._map_cache.clear()
base = R.map_features("woods", "ko")
if not base:
    print("건너뜀 — 지도 자료 없음")
    sys.exit(0)
fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


points = [h for h in base["hazards"] if h.get("type") not in R.HZ_UNIFY_TYPES]
try:
    R.hazard_paint_doc = lambda: {"woods": {"saved": "t", "areas": [
        {"outline": [[0, 0], [100, 0], [100, 100], [0, 100]], "holes": [[[40, 40], [60, 40], [60, 60], [40, 60]]], "at": [10, 10], "area": 9600},
        {"outline": [[200, 0], [210, 0], [210, 10]], "holes": [], "area": 50}]}}
    with R._data_lock:
        R._map_cache.clear()
    d = R.map_features("woods", "ko")
    areas = [h for h in d["hazards"] if h.get("type") in R.HZ_UNIFY_TYPES]
    eq("칠한 맵: 위험 영역은 칠한 2개뿐", len(areas), 2)
    eq("모두 칠한 표시·지뢰 종류", all(h.get("paint") and h["type"] == "minefield" for h in areas), True)
    eq("구멍이 그대로 들어감", areas[0].get("holes"), [[[40.0, 40.0], [60.0, 40.0], [60.0, 60.0], [40.0, 60.0]]])
    eq("표시 자리 = 저장한 자리", [areas[0]["p"][0], areas[0]["p"][2]], [10.0, 10.0])
    eq("작은 조각은 영역만(nomark)", [bool(h.get("nomark")) for h in areas], [False, True])
    eq("저격수 같은 점 표시는 그대로", len([h for h in d["hazards"] if h.get("type") not in R.HZ_UNIFY_TYPES]), len(points))
    R.hazard_paint_doc = lambda: {}
    with R._data_lock:
        R._map_cache.clear()
    d2 = R.map_features("woods", "ko")
    eq("칠한 것이 없으면 계산한 모양 그대로", len(d2["hazards"]), len(base["hazards"]))
finally:
    R.hazard_paint_doc = real
    with R._data_lock:
        R._map_cache.clear()
print("전부 통과" if not fails else f"실패 {fails}")
sys.exit(1 if fails else 0)
