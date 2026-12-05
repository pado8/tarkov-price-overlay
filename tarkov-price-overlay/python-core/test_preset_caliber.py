"""무기 프리셋도 탄 매트릭스가 뜨는지 — 12-06 사용자 'MK17 LB 는 탄 매트릭스가 안 나오고 MDR 7.62 는 나온다'.

'Mk 17 LB'·'MDR 기본' 같은 프리셋(types 에 preset)은 자체 구경이 없어 매트릭스가 안 떴다.
안에 든 첫 총(본체)의 구경을 써야 한다. 방탄복 프리셋·탄약 상자·일반 아이템은 그대로.
실행: python test_preset_caliber.py
"""
from tarkov_api import _build_cache_entry


def _entry(**kw):
    base = {"id": "x", "name": "x", "shortName": "x", "types": [], "properties": {}, "containsItems": []}
    base.update(kw)
    return _build_cache_entry(base, {})


def test_weapon_preset_takes_base_gun_caliber():
    e = _entry(
        id="6193e4a46bb904059c382295", shortName="Mk 17 LB", types=["noFlea", "preset"],
        containsItems=[
            {"count": 1, "item": {"id": "6183afd850224f204c1da514", "name": "FN SCAR-H", "properties": {"__typename": "ItemPropertiesWeapon", "caliber": "Caliber762x51"}}},
            {"count": 1, "item": {"id": "618168dc8004cc50514c34fc", "name": "mag", "properties": {}}},
        ],
    )
    assert e["caliber"] == "Caliber762x51", e["caliber"]
    assert e["caliber_display"] == "7.62x51", e["caliber_display"]
    assert e["ammo_pack_round_id"] is None  # 탄약 상자가 아니므로 '안에 든 탄' 강조는 없다


def test_armor_preset_stays_without_caliber():
    e = _entry(types=["preset"], containsItems=[{"count": 1, "item": {"id": "plate", "name": "plate", "properties": {}}}])
    assert e["caliber"] is None


def test_plain_weapon_and_ammo_box_unchanged():
    w = _entry(types=["gun"], properties={"__typename": "ItemPropertiesWeapon", "caliber": "Caliber762x51"})
    assert w["caliber"] == "Caliber762x51"
    box = _entry(types=["ammoBox"], containsItems=[{"count": 20, "item": {"id": "r1", "name": "M80", "properties": {"caliber": "Caliber762x51"}}}])
    assert box["caliber"] == "Caliber762x51" and box["ammo_pack_round_id"] == "r1"
    part = _entry(types=["mods"], containsItems=[{"count": 1, "item": {"id": "g", "name": "g", "properties": {"caliber": "Caliber762x51"}}}])
    assert part["caliber"] is None  # 프리셋도 탄약 상자도 아니면 안에 든 것을 보지 않는다


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            n += 1
    print(f"ok {n}")
