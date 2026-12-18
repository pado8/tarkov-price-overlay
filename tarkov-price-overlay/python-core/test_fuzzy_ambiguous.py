"""퍼지 매칭 애매함 시험(2026-12-18 주말 점검) — 애매하면 고르지 않고, 앞부분 일치·짧은 후보·ru 닮은꼴·미확인 문구를 바르게.
숫자 한 자리를 뺀 시험에서 en 102·ko 89·ru 96개가 다른 아이템에 붙던 것(→ 6·5·26), ru 닮은꼴 라틴 122개(→ 0).
실행: .venv/Scripts/python.exe test_fuzzy_ambiguous.py"""
from __future__ import annotations

import os
import sys
import tempfile

os.environ["TPO_CATALOG_DIR"] = tempfile.mkdtemp(prefix="tpo-fuzzy-")  # 실제 스냅샷을 건드리지 않게
sys.path.insert(0, os.path.dirname(__file__))
import tarkov_api as ta  # noqa: E402

FAILS = 0


def check(name: str, cond: bool) -> None:
    global FAILS
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        FAILS += 1


def item(i: str, name: str, short: str) -> dict:
    return {"id": i, "name": name, "shortName": short, "types": ["misc"], "avg24hPrice": 1000, "width": 1, "height": 1, "weight": 0.1,
            "sellFor": [{"vendor": {"name": "Flea Market"}, "priceRUB": 1000}]}


EN = [
    item("d314", "Dorm room 314 key", "314"),
    item("d315", "Dorm room 315 key", "315"),
    item("cofdm", "Military COFDM Wireless Signal Transmitter", "COFDM"),
    item("cable", "Military cable", "Cable"),
    item("g36e", "HK G36 5.56x45 assault rifle E", "G36E"),
    item("g36e2", "HK G36 5.56x45 assault rifle E2", "G36E2"),
    item("ukey", "Unknown key", "Key"),
    item("bolts", "Bolts", "Bolts"),
    # 12-18 동점 가르기(진단 기록 재생에서 본 실제 OCR)
    item("m20", "30-round AK-74 5.45x39 6L20 magazine", "6L20"),
    item("m23", "30-round AK-74 5.45x39 6L23 magazine", "6L23"),
    item("sj9", "SJ9 TGLabs combat stimulant injector", "SJ9"),
    item("sj6", "SJ6 TGLabs combat stimulant injector", "SJ6"),
    item("orb1", "RB-ORB1 key", "ORB1"),
    item("orb3", "RB-ORB3 key", "ORB3"),
    item("gp25", "GP-25 attachment for the Kalashnikov system", "GP-25"),
    item("micron", "MDR Micron M-LOK handguard (FDE)", "Micron"),
    # 12-18 숫자 덩어리 동점 가르기(1.4.0 대 dev 진단 기록 재생 — 진단 그림 = 게임 화면 'Dorm room 203 key')
    item("d203", "Dorm room 203 key", "203"),
    item("d204", "Dorm room 204 key", "204"),
]
RU = [
    item("prs", "5.45x39мм ПРС гс", "ПРС"),
    item("ps", "5.45x39мм ПС гс", "ПС"),
    item("bt", "5.45x39мм БТ гс", "БТ"),
]
# 12-18 한글 자모 동점 가르기(진단 그림 2장 = 게임 화면 '(블랙)')
KO = [
    item("altb", "Altyn 헬멧피 (블랙)", "Altyn"),
    item("altr", "Altyn 헬멧피 (레토)", "Altyn"),
    item("zhb", "AK Magpul Zhukov-U 총열덮개 (블랙)", "Zhukov-U"),
    item("zhp", "AK Magpul Zhukov-U 총열덮개 (플럼)", "Zhukov-U"),
    item("zhf", "AK Magpul Zhukov-U 총열덮개 (FDE)", "Zhukov-U"),
    item("mos1", "Mosin 7.62x54R 볼트액션 소총 (저격)", "Mosin"),
    item("mos2", "Mosin 7.62x54R 볼트액션 소총 (보병)", "Mosin"),
    # 12-18 숫자 덩어리 동점 가르기(진단 그림 = 게임 화면 '10발, SVD 7.62x54R 탄창')
    item("sr30", "30발, SR-2M 9x21 탄창", "SR-2M"),
    item("sr20", "20발, SR-2M 9x21 탄창", "SR-2M"),
    item("svd10", "10발, SVD 7.62x54R 탄창", "SVD"),
    item("svd20", "20발, SVD 7.62x54R 탄창", "SVD"),
]
CUR = {"en": EN, "ru": RU, "ko": KO}
ta._json_fetch_catalog = lambda lang, mode: (CUR[lang], {}, [])
ta._graphql_fetch_items = lambda lang, mode: CUR[lang]
ta._refresh_one("en", "regular")
ta._refresh_one("ru", "regular")
ta._refresh_one("ko", "regular")


def hit(text: str, lang: str = "en") -> str | None:
    r = ta._cache_lookup(text, lang, "regular", None)
    return r.get("id") if r else None


check("동점(방 번호 한 자리 빠짐) 'Dorm room 31 key' → 못 찾음 (예전: 둘 중 하나를 확신)", hit("Dorm room 31 key") is None)
check("한 글자 오독은 그대로 'Dorm room 3l5 key' → 315", hit("Dorm room 3l5 key") == "d315")
check("잘린 긴 이름 'Military COFDM' → 송신기 (예전: Military cable)", hit("Military COFDM") == "cofdm")
check("맞은 글자 수가 같으면 짧은 쪽 'HK G36 5.5x45 assault rifle E' → E", hit("HK G36 5.5x45 assault rifle E") == "g36e")
check("미확인 툴팁 'Unknown item' → 못 찾음 (예전: Unknown key)", hit("Unknown item") is None)
check("정확 일치 'Unknown key' 는 그대로", hit("Unknown key") == "ukey")
check("퍼지 구제 'Bolte' → Bolts 그대로", hit("Bolte") == "bolts")
check("동점이면 OCR 헷갈림을 접어 가름 '30-round AK-74 5.45x39 6L2D magazine' → 6L20 (전: 6L23 또는 모호)", hit("30-round AK-74 5.45x39 6L2D magazine") == "m20")
check("앞부분 일치 후보가 같은 길이의 다른 아이템이면 안 고름 'RB-ORB' (전: ORB1·ORB3 중 하나)", hit("RB-ORB") is None)
check("앞부분 일치 하나면 그대로 'GP-25 attachment' → GP-25", hit("GP-25 attachment") == "gp25")
check("한 단어 화면 글자가 더 짧은 이름에 안 붙음 'Microsoft' (전: Micron 총열덮개)", hit("Microsoft") is None)
check("한 단어 오독은 그대로 'Micr0n' → Micron", hit("Micr0n") == "micron")
check("자모 동점: 'Altyn 헬넷피 (불택)' → (블랙)", hit("Altyn 헬넷피 (불택)", "ko") == "altb")
check("자모 동점: 'Zhukov-U 총열최개 (불렉)' → (블랙)", hit("AK Magpul ZhukoV-U 총열최개 (불렉)", "ko") == "zhb")
check("구분 글자가 잘리면 그대로 모호: Mosin '불트액선 소촌'", hit("Mosin 7.62x54R 불트액선 소촌", "ko") is None)
check("소문자 g 는 9 'SJg TGLabs combat stimulant injector' → SJ9 (전: SJ6)", hit("SJg TGLabs combat stimulant injector") == "sj9")
check("대문자 G 는 6 'SJG TGLabs combat stimulant injector' → SJ6", hit("SJG TGLabs combat stimulant injector") == "sj6")
check("숫자 덩어리: '1/2 30발 SR-ZM 9x21 탄창' → 30발 (전: 30·20 동점 못 찾음)", hit("1/2 30발 SR-ZM 9x21 탄창", "ko") == "sr30")
check("숫자 덩어리: '12323 10발 SVD 762x54R 탄창' → 10발 (1.4.0: 20발)", hit("'12323 10발 SVD 762x54R 탄창", "ko") == "svd10")
check("숫자 덩어리: 'Dorm room 203 W1D4 San key' → 203 (1.4.0: 204)", hit("Dorm room 203 W1D4 San key") == "d203")
check("ru 닮은꼴 라틴 '5.45x39мм ПPC гc' → ПРС (예전: ПС)", hit("5.45x39мм ПPC гc", "ru") == "prs")
check("ru 정확 일치 '5.45x39мм ПС гс' 그대로", hit("5.45x39мм ПС гс", "ru") == "ps")

print("전부 통과" if FAILS == 0 else f"{FAILS}건 실패")
sys.exit(1 if FAILS else 0)
