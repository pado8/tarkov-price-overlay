# 11-30 조회 전수 점검 — 한·영 반쪽 이름·단어 묶음 일치·80자 넘는 이름(tarkov_api._finish_install / _cache_lookup)
#   python test_bilingual_halves.py
import tarkov_api as T

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


W = "https://escapefromtarkov.fandom.com/wiki/"


def item(i, name, wiki):
    return {"id": i, "name": name, "short_name": None, "wiki": W + wiki}


LONG = "A.P.의 아파트 잠금장치를 열기 위해 재프로그래밍된 레드 구역 키카드 (Reprogrammed keycard for A.P.'s apartment lock (Red))"
items = [
    item("k303", "기숙사 303호실 열쇠 (Dorm room 303 key)", "Dorm_room_303_key"),
    item("k203", "Dorm room 203 key", "Dorm_room_203_key"),
    item("soap", "Soap 비누", "Soap"),
    item("wire", "전선 묶음 (Bundle of wires)", "Bundle_of_wires"),
    # 앞부분이 총 이름일 뿐인 부품 — 위키 제목과 달라 반쪽을 안 만든다
    item("brake", "PP-19-01 Vityaz 9x19 총구 제동기", "PP-19-01_Vityaz_9x19_muzzle_brake"),
    # 위키를 통과해도 흔한 말('개머리판')은 다른 이름에 들어 있어 빠진다
    item("st1", "AR-15 Phase5 Universal Mini Stock 개머리판", "AR-15_Phase5_Universal_Mini_Stock"),
    item("st2", "TOZ-106 개머리판", "TOZ-106_stock"),
    item("st3", "AR-15 Lead Star Arms Ravage 개머리판(빨간색)", "AR-15_Lead_Star_Arms_Ravage_buttstock"),
    item("st4", "AR-15 Phase5 Universal Mini Stock 개머리판 (빨간색)", "AR-15_Phase5_Universal_Mini_Stock"),
    item("ap", LONG, "Reprogrammed_keycard"),
]
by_name = {e["name"]: e for e in items}
T._finish_install("ko", "unit", by_name, "test")
c = T._price_cache[("ko", "unit")]


def look(q):
    return T.get_item_price(q, lang="ko", game_mode="unit", allow_cold=False).get("id")


eq("영어 반쪽 — 다른 호실 열쇠로 안 감", look("Dorm room 303 key"), "k303")
eq("한국어 반쪽", look("전선 묶음"), "wire")
eq("'English 한국어' 꼴 영어 반쪽", look("Soap"), "soap")
eq("영어가 먼저 읽힘(단어 묶음 일치)", look("Dorm room 303 key 기숙사 303호실 열쇠"), "k303")
eq("총 이름 앞부분은 반쪽이 아님", "PP-19-01 Vityaz 9x19" in c, False)
eq("흔한 말 '개머리판' 은 반쪽 안 됨", "개머리판" in c, False)
eq("띄어쓰기만 다른 '개머리판 (빨간색)' 도 안 됨", "개머리판 (빨간색)" in c, False)
eq("반쪽은 퍼지 후보에서 뺌", "전선 묶음" in T._names_cache["ko"], False)
eq("80자 넘는 정확한 이름", look(LONG), "ap")

# 12-01 QA: 디스크 스냅샷을 거쳐도 반쪽은 반쪽 — 11-30 빌드는 반쪽까지 저장해 다시 읽으면 퍼지 후보에 섞였다
# ('알 수 없는 아이템' → '알 수 없는 열쇠'). 저장엔 반쪽이 없어야 하고, 반쪽이 섞여 저장된 옛 스냅샷도 다시 반쪽으로 본다.
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

items2 = items + [item("uk", "알 수 없는 열쇠 (Unknown key)", "Unknown_key")]
tmp = Path(tempfile.mkdtemp())
T._snapshot_dir = lambda: tmp
by2 = {e["name"]: e for e in items2}
T._finish_install("ko", "unit2", by2, "test")
T._save_snapshot("ko", "unit2", T._price_cache[("ko", "unit2")], None, "json")
saved = set(T._load_snapshot("ko", "unit2")["names"])
eq("스냅샷엔 반쪽 이름을 저장하지 않음", {"알 수 없는 열쇠", "Unknown key", "전선 묶음"} & saved, set())
# 옛 스냅샷 흉내 — 반쪽이 일반 이름으로 섞여 들어온 by_name 으로 설치
old = {e["name"]: e for e in items2}
old["알 수 없는 열쇠"] = old["알 수 없는 열쇠 (Unknown key)"]
old["Unknown key"] = old["알 수 없는 열쇠 (Unknown key)"]
T._finish_install("ko", "unit3", old, "disk")
eq("옛 스냅샷의 반쪽도 반쪽으로 알아봄", {"알 수 없는 열쇠", "Unknown key"} <= T._half_keys_cache[("ko", "unit3")], True)
eq("옛 스냅샷의 반쪽은 퍼지 후보에서 빠짐", "알 수 없는 열쇠" in T._names_cache["ko"], False)
eq("검사 안 한 아이템 글자는 '알 수 없는 열쇠'로 안 감",
   T.get_item_price("알 수 없는 아이템", lang="ko", game_mode="unit3", allow_cold=False).get("id"), None)
eq("반쪽 정확 일치는 그대로", T.get_item_price("알 수 없는 열쇠", lang="ko", game_mode="unit3", allow_cold=False).get("id"), "uk")
eq("한 글자는 여전히 잡문자", look("P"), None)
eq("81자 잡문자열은 여전히 버림", look("x" * 81), None)

print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
raise SystemExit(1 if fails else 0)
