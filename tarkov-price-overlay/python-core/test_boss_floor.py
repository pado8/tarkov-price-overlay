"""12-05 보스 구역의 층(floor): boss_user.json 구역에 floor 가 있으면 앱 문서의 그 구역에 그대로 실린다(없으면 키 없음).
캐시 자료가 없으면 건너뜀."""
import sys

import radar as R

real = R.boss_user_doc
fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


try:
    R.boss_user_doc = lambda: {"maps": {"reserve": [
        {"kind": "boss", "mobs": [{"mob": "bossGluhar", "chance": 0.15}], "zone": "", "label": "", "pts": [[0, 0], [10, 0], [10, 10]], "shape": "poly", "floor": "Bunkers"},
        {"kind": "boss", "mobs": [{"mob": "bossGluhar", "chance": 0.15}], "zone": "", "label": "", "pts": [[50, 0], [60, 0], [60, 10]], "shape": "poly", "floor": "base"},
        {"kind": "boss", "mobs": [{"mob": "bossGluhar", "chance": 0.15}], "zone": "", "label": "", "pts": [[90, 0], [99, 0], [99, 10]], "shape": "poly"}]}}
    with R._data_lock:
        R._map_cache.clear()
    d = R.map_features("reserve", "ko")
    if not d:
        print("건너뜀 — 지도 자료 없음")
        sys.exit(0)
    eq("층 값이 구역에 실림(지하·지상·없음)", [z.get("floor") for z in d["bosses"]], ["Bunkers", "base", None])
    eq("그 층이 지도 그림 층 목록에 있음", "Bunkers" in [l["g"] for l in (d.get("img") or {}).get("layers") or []], True)
finally:
    R.boss_user_doc = real
    with R._data_lock:
        R._map_cache.clear()
print("전부 통과" if not fails else f"실패 {fails}")
sys.exit(1 if fails else 0)
