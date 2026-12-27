"""게임 로그의 프리셋 이름 → 맵. 지금 게임에 있는 이름은 전과 같게 읽고,
옛 맵 낱말이 섞인 처음 보는 이름(새 맵)은 추측하지 않는다."""
import radar as R

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


# 게임 1.3.x 에 들어 있는 맵 묶음 이름 전부 — 새 규칙이 이것들을 전과 같게 읽어야 한다
NOW = {
    "arena_preset": None, "city_preset": "streets-of-tarkov", "customs_preset": "customs", "develop_preset": None,
    "factory_day_preset": "factory", "factory_event_preset": "factory", "factory_night_preset": "night-factory",
    "icebreaker": "icebreaker", "laboratory_dark_preset": "the-lab", "laboratory_event_preset": "the-lab",
    "laboratory_preset": "the-lab", "labyrinth_preset": "the-labyrinth", "lighthouse_preset": "lighthouse",
    "rezerv_base_preset": "reserve", "sandbox_high_preset": "ground-zero-21", "sandbox_preset": "ground-zero",
    "sandbox_start_preset": "ground-zero", "shopping_mall": "interchange", "shoreline_preset": "shoreline",
    "terminal_preset": "terminal", "woods_preset": "woods",
}
for p, want in NOW.items():
    eq(f"지금 있는 이름 {p}", R.map_from_preset(p), want)
eq("새 맵 End of the Line", R.map_from_preset("end_of_line_preset"), "end-of-the-line")
eq("새 맵: 지도 자료가 아직 없어도 오류 없이 None", R.map_features("end-of-the-line", "en", "regular") if not any(
    m.get("normalizedName") == "end-of-the-line" for m in ((R._doc("regular/maps") or {}).get("maps") or {}).values()) else None, None)
eq("대문자", R.map_from_preset("Customs_Preset"), "customs")
eq("변형 낱말 + 숫자", R.map_from_preset("woods2_night_preset"), "woods")
# 새 맵일 수 있는 이름 — 옛 맵 낱말이 들어 있어도 추측하지 않는다
for p in ("rezerv_bunker_preset", "terminal_line_preset", "factory_underground_preset", "end_of_the_line_preset",
          "bunker_preset", "city_metro_preset", "sandbox_bunker", "rezervbunker"):
    eq(f"새 이름 {p} → 모름", R.map_from_preset(p), None)
eq("빈 값", R.map_from_preset(""), None)
eq("새 맵 이름 자리", R.NEW_MAP_NAMES.get("end-of-the-line"), "End of the Line")
lines = R.parse_preset_lines("2026-12-27 00:10:00.123|1.4.0.0|Info|application|scene preset path:maps/rezerv_bunker_preset.bundle rcid:x")
eq("로그 줄: 프리셋 이름은 남기고 맵은 비움", [(x[1], x[2]) for x in lines], [("rezerv_bunker_preset", "")])
# 번역 문서에 이름이 아직 없는 새 맵도 맵 목록에 slug 대신 이름으로 보인다
real_doc = R._doc


def fake_doc(path):
    d = real_doc(path)
    if path == "regular/maps" and d:
        return dict(d, maps=dict({k: v for k, v in (d.get("maps") or {}).items() if v.get("normalizedName") != "end-of-the-line"},
                                 zz_new={"normalizedName": "end-of-the-line", "name": "zz_new Name"}))
    return d


try:
    R._doc = fake_doc
    st = R.RadarService().state("en", "regular", full=True)
finally:
    R._doc = real_doc
if st and st.get("maps"):
    eq("맵 목록의 새 맵 이름", [m["name"] for m in st["maps"] if m["id"] == "end-of-the-line"], ["End of the Line"])
else:
    print("건너뜀 — 맵 목록을 만들 자료 없음")
print("실패", fails)
raise SystemExit(1 if fails else 0)
