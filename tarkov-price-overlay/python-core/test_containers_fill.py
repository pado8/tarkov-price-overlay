"""radar — 받은 상자 자료에 빠진 상자를 보충 표(data/containers_fill.json)로 채우는 규칙"""
import math

import radar


def _loot(fill):
    radar._CONTAINERS_FILL = fill
    radar._map_cache.clear()
    return radar.map_features("interchange", "ko", "regular")["loot"]


def test_fill_adds_missing_and_skips_overlaps_and_bad_rows():
    base = _loot({})
    first = base[0]
    got = _loot({"interchange": [
        {"p": [600.0, 28.0, 70.0], "k": "weapon-box"},   # 받은 상자가 없는 자리 → 들어감
        {"p": first[:3], "k": "weapon-box"},              # 받은 상자와 같은 자리 → 받은 것만
        {"p": "x"}, {"p": [1, 2]}, "bad",                  # 모양이 틀린 줄 → 버림
    ]})
    assert len(got) == len(base) + 1
    assert got[-1][:3] == [600.0, 28.0, 70.0] and got[-1][4] == "weapon-box" and got[-1][3] == radar.loot_group("weapon-box")


def test_shipped_table_fills_the_east_side_of_interchange():
    radar._CONTAINERS_FILL = None
    base_n = len(_loot({}))
    radar._CONTAINERS_FILL = None
    radar._map_cache.clear()
    loot = radar.map_features("interchange", "ko", "regular")["loot"]
    assert len(loot) > base_n
    # 동쪽 강가(Path to River 쪽)에 상자가 생긴다 — 받은 자료만으로는 300m 안에 하나도 없던 곳
    assert sum(1 for c in loot if math.hypot(c[0] - 614, c[2] - 71) < 150) >= 3
    kinds = {c.get("normalizedName") for c in ((radar._doc("regular/maps") or {}).get("lootContainers") or {}).values()}
    assert all(r["k"] in kinds for r in radar._containers_fill()["interchange"])


def test_shipped_table_fills_the_tents_on_customs():
    radar._CONTAINERS_FILL = {}
    radar._map_cache.clear()
    base = radar.map_features("customs", "ko", "regular")["loot"]
    radar._CONTAINERS_FILL = None
    radar._map_cache.clear()
    loot = radar.map_features("customs", "ko", "regular")["loot"]
    # 남서쪽 천막 자리에 상자가 늘어난다
    near = lambda rows: sum(1 for c in rows if math.hypot(c[0] + 267, c[2] + 221) < 12)
    assert near(loot) - near(base) >= 4
    assert len(loot) == len(base) + len(radar._containers_fill()["customs"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    radar._CONTAINERS_FILL = None
