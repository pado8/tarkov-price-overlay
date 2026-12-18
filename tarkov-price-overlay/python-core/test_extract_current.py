"""extract_current — 우리 탈출구 표(data/extracts_ours.json)로 tarkov.dev 탈출구를 거르는 규칙(11-10 위키 표에서 갈아냄)"""
import extract_current as ec


def test_table_loaded_has_main_maps():
    t = ec.table()
    for slug in ("woods", "customs", "streets-of-tarkov", "ground-zero-21", "factory", "night-factory"):
        assert slug in t and len(t[slug]) >= 6


def test_exact_and_faction():
    keep, fac, key = ec.lookup("woods", "ZB-014")
    assert keep and fac == "pmc" and key == "zb014"
    keep, fac, _ = ec.lookup("woods", "Outskirts")
    assert keep and fac == "shared"
    # 그라운드 제로는 tarkov.dev 진영이 None — 표 값으로 채워진다
    keep, fac, _ = ec.lookup("ground-zero-21", "Mira Ave (Flare)")
    assert keep and fac == "pmc"


def test_removed_extracts_are_dropped():
    # 11-27 'Beyond Fuel Tank' 은 뺌 — 없어진 목록(evidence.removed)에도 지금 tarkov.dev 자료에도 없는 이름이라, 새 규칙(처음 보는
    # 이름은 남김)에선 남는다. 실제 자료 162줄은 고치기 전후 판정이 모두 같음(11-27 대조).
    for old in ("Old Road Gate", "Sniper Roadblock", "Factory Shacks", "Warehouse 4"):
        assert ec.lookup("customs", old)[0] is False
    assert ec.lookup("shoreline", "Rock Passage")[0] is False


def test_alias_and_the_prefix():
    # 우리 표는 tarkov.dev 이름 그대로 — 예전 위키 별칭(Smugglers' Tunnel) 없이 바로 맞고, 예외 목록으로 '모두'
    assert ec.lookup("interchange", "Hole in the Fence") == (True, "shared", "holeinthefence")
    keep, fac, key = ec.lookup("woods", "The Boat")
    assert keep and key == "boat"
    assert ec.lookup("woods", "Boat")[2] == "boat"  # 앞의 'The' 빼고도 같은 키


def test_new_extract_on_known_map_is_kept():
    # 11-27 시즌 2 대비: 표에도 '없어진 목록'에도 없는 새 탈출구는 남긴다(진영은 문서 값) — 전엔 버려 지도에서 사라졌다
    assert ec.lookup("customs", "Brand New Season Exit") == (True, None, "brandnewseasonexit")
    assert ec.lookup("customs", "") == (False, None, "")


def test_unknown_map_is_not_filtered():
    assert ec.lookup("some-new-map", "Anything") == (True, None, "")


def test_dedupe_key_same_for_pmc_and_scav_rows():
    # 같은 탈출구의 PMC/스캐브 두 줄 → 같은 정규 키(호출 쪽에서 하나만 남김)
    assert ec.lookup("customs", "Crossroads")[2] == ec.lookup("customs", "Crossroads")[2] == "crossroads"


def test_shared_exceptions_and_pair_rule():
    # 예외 목록(근거 적은 SHARED) → '모두' · PMC·스캐브 두 줄 규칙 → '모두'
    assert ec.lookup("customs", "Smugglers' Boat")[1] == "shared"
    assert ec.lookup("customs", "Crossroads")[1] == "shared"


def test_extra_extracts_mode():
    """12-18 표에 손으로 더한 탈출구(등대 V-Ex, PvE 에서만 확인) — PvE 에서만 나오고 PvP·시즌에선 안 나온다."""
    pve = [e["name"] for e in ec.extra_extracts("lighthouse", "pve")]
    assert "Road to Military Base V-Ex" in pve, pve
    assert ec.extra_extracts("lighthouse", "pve")[0]["position"]["z"] == -809.5
    assert not [e for e in ec.extra_extracts("lighthouse", "regular") if "Military" in e["name"]]
    assert not [e for e in ec.extra_extracts("lighthouse", "pvp-season") if "Military" in e["name"]]
    assert ec.extra_extracts("customs", "pve") == []
    ok, fac, _k = ec.lookup("lighthouse", "Road to Military Base V-Ex")
    assert ok and fac == "pmc"


if __name__ == "__main__":  # 스크립트로 돌려도 실제로 시험하게(11-10: 함수만 있어 아무것도 안 돌던 것)
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            n += 1
    print(f"전부 통과 ({n}개)")
