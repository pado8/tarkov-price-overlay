"""12-05 붓으로 칠한 위험 구역(data/hazard_paint.json): 기존 계산·편집 결과 위에 덧칠(add)은 더하고 지운 곳(erase)은 뺀다.
닿지 않은 영역·점 표시(저격수)는 그대로. 캐시 자료가 없으면 건너뜀."""
import sys

import radar as R

real = R.hazard_paint_doc
fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


def doc_with(paint):
    R.hazard_paint_doc = lambda: paint
    with R._data_lock:
        R._map_cache.clear()
    return R.map_features("woods", "ko")


try:
    base = doc_with({})  # 기준 = 칠한 것이 없을 때(실제 파일에 삼림이 칠해져 있어도)
    if not base:
        print("건너뜀 — 지도 자료 없음")
        sys.exit(0)
    is_area = lambda h: h.get("type") in R.HZ_UNIFY_TYPES
    areas0 = [h for h in base["hazards"] if is_area(h)]
    points0 = [h for h in base["hazards"] if not is_area(h)]
    keys0 = sorted(str(h.get("k")) for h in areas0)
    far = max(q[0] for h in areas0 for q in h["outline"]) + 500  # 어느 영역과도 안 닿는 자리
    sq = {"outline": [[far, 0], [far + 100, 0], [far + 100, 100], [far, 100]], "holes": [[[far + 40, 40], [far + 60, 40], [far + 60, 60], [far + 40, 60]]]}

    d = doc_with({"woods": {"saved": "t", "add": [sq], "erase": []}})
    a1 = [h for h in d["hazards"] if is_area(h)]
    new = [h for h in a1 if h.get("paint")]
    eq("떨어진 곳에 덧칠 → 영역 하나 추가", (len(a1), len(new)), (len(areas0) + 1, 1))
    eq("기존 영역은 그대로(키·종류)", sorted(str(h.get("k")) for h in a1 if not h.get("paint")), keys0)
    eq("덧칠한 영역에 구멍이 남음", len(new[0].get("holes") or []), 1)
    eq("점 표시는 그대로", len([h for h in d["hazards"] if not is_area(h)]), len(points0))

    big = max(areas0, key=lambda h: len(h["outline"]))
    xs = [q[0] for q in big["outline"]]
    zs = [q[1] for q in big["outline"]]
    cover = {"outline": [[min(xs) - 5, min(zs) - 5], [max(xs) + 5, min(zs) - 5], [max(xs) + 5, max(zs) + 5], [min(xs) - 5, max(zs) + 5]], "holes": []}
    inside = [h for h in areas0 if all(min(xs) - 5 <= q[0] <= max(xs) + 5 and min(zs) - 5 <= q[1] <= max(zs) + 5 for q in h["outline"])]
    d = doc_with({"woods": {"saved": "t", "add": [], "erase": [cover]}})
    a2 = [h for h in d["hazards"] if is_area(h)]
    eq("통째로 지운 영역은 사라짐", str(big.get("k")) in [str(h.get("k")) for h in a2], False)
    eq("지우개가 덮은 범위 밖 영역 수는 그대로", len([h for h in a2 if not h.get("paint")]) >= len(areas0) - len(inside) - len([h for h in a2 if h.get("paint")]), True)

    import numpy as np
    x0, z0, W, H = far - 20, -20, 200, 200
    m = R._rings_mask([sq], x0, z0, W, H)
    dl = R.paint_deltas(base, m, x0, z0)
    eq("차이 계산: 떨어진 곳 칠 = 덧칠 1곳·지움 0곳", (len(dl["add"]), len(dl["erase"])), (1, 0))
    eq("칠한 것이 없으면 그대로", len(doc_with({})["hazards"]), len(base["hazards"]))
    R.PAINT_OFF = True
    eq("PAINT_OFF 면 칠한 것을 뺀 모양", len(doc_with({"woods": {"add": [sq], "erase": []}})["hazards"]), len(base["hazards"]))
finally:
    R.PAINT_OFF = False
    R.hazard_paint_doc = real
    with R._data_lock:
        R._map_cache.clear()
print("전부 통과" if not fails else f"실패 {fails}")
sys.exit(1 if fails else 0)
