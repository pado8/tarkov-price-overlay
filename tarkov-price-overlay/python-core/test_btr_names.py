"""12-19 주말 점검 6차(지도 세션) — BTR 정류장 이름은 그 언어 게임 자료 그대로, 예상 이름표(노선 모델)도 같은 번역.
- ru·zh 게임 BTR 조종수 대화(Trading/Dialog/PlayerTaxi/…/pN/Name)는 그 언어 — 앱이 영어로 띄우던 것(12-18 1ab542685 부터).
- 한국어 자료는 정류장이 영어 그대로라 한국어 화면은 계속 영어(12-09 사용자).
- 지도 정류장과 예상 이름표가 같은 언어(12-18 '두 언어로 보임'이 다시 생기지 않게).
실행: .venv/Scripts/python.exe -X utf8 test_btr_names.py"""
import radar

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


K1, K2 = "Trading/Dialog/PlayerTaxi/Woods/p5/Name", "Trading/Dialog/PlayerTaxi/Woods/p2/Name"
EN = {K1: "USEC Checkpoint", K2: "Sunken Village"}
RU = {K1: "КПП USEC", K2: "Затопленная деревня"}
KO = {K1: "USEC Checkpoint", K2: "Sunken village"}
m = {"normalizedName": "woods", "btrStops": [{"name": K1, "x": 1, "z": 2}, {"name": K2, "x": 3, "z": 4}]}
model = {"stops": {"p5": {"x": 1, "z": 2, "name": "USEC Checkpoint"}, "p2": {"x": 3, "z": 4, "name": "Sunken Village"}, "p10": {"x": 9, "z": 9, "name": None}}}

ru = radar.compact_map_features(m, RU, EN, "ru")
eq("ru 지도 정류장 = 러시아어 자료", [b["name"] for b in ru["btr"]], ["КПП USEC", "Затопленная деревня"])
ko = radar.compact_map_features(m, KO, EN, "ko")
eq("ko 지도 정류장 = 한국어 자료(영어 그대로)", [b["name"] for b in ko["btr"]], ["USEC Checkpoint", "Sunken village"])
en = radar.compact_map_features(m, EN, EN, "en")
eq("en 그대로", [b["name"] for b in en["btr"]], ["USEC Checkpoint", "Sunken Village"])
eq("자료에 없으면 영어 → 'BTR'", [b["name"] for b in radar.compact_map_features(
    {"normalizedName": "x", "btrStops": [{"name": K1, "x": 1, "z": 1}, {"name": "kz", "x": 2, "z": 2}]}, {}, EN, "ru")["btr"]], ["USEC Checkpoint", "BTR"])

ml = radar._btr_model_loc(model, m, RU, EN)
eq("ru 예상 이름표도 러시아어", {k: v["name"] for k, v in ml["stops"].items()}, {"p5": "КПП USEC", "p2": "Затопленная деревня", "p10": None})
eq("원본 모델은 안 바뀜(캐시 보호)", model["stops"]["p5"]["name"], "USEC Checkpoint")
eq("짝 없는 맵(등대 — btrStops 없음)은 그대로", radar._btr_model_loc(model, {"normalizedName": "lighthouse"}, RU, EN) is model, True)
eq("모델 없으면 None", radar._btr_model_loc(None, m, RU, EN), None)

# 실제 자료: 삼림·시내 지도 정류장과 예상 이름표 이름이 언어마다 같은 집합(두 언어로 보이지 않음)
for lang in ("ko", "en", "ru", "zh"):
    for slug in ("woods", "streets-of-tarkov"):
        d = radar.map_features(slug, lang, "regular")
        if not d or not d.get("btr_model"):
            print("건너뜀(자료 없음)", slug, lang); continue
        names = {b["name"] for b in d["btr"]}
        mnames = {s["name"] for s in d["btr_model"]["stops"].values() if s.get("name")}
        eq(f"실자료 {slug} {lang}: 예상 이름표 ⊂ 지도 정류장 이름", sorted(mnames - names), [])

print("실패", fails)
raise SystemExit(1 if fails else 0)
