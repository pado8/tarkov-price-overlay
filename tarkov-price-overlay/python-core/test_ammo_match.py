"""탄약 이름 맞추기 시험 — 구경과 탄 이름 단어가 글에 있는 탄만 고른다.
실행: .venv/Scripts/python.exe test_ammo_match.py"""
from __future__ import annotations

import os
import sys
import tempfile

os.environ["TPO_CATALOG_DIR"] = tempfile.mkdtemp(prefix="tpo-ammo-")
sys.path.insert(0, os.path.dirname(__file__))
import tarkov_api as ta  # noqa: E402

FAILS = 0
EN = ["9x19mm Pst gzh", "9x19mm PSO gzh", "9x19mm RIP", "9x18mm PM PSO gzh", "9x18mm PM Pst gzh", "9x18mm PM P gzh", "9x18mm PM PSV",
      "9x18mm PM PSO gzh ammo pack (50 pcs)", "9x18mm PM PSV ammo pack (50 pcs)", "9x19mm Pst gzh ammo pack (50 pcs)",
      "7.62x54mm R PS gzh ammo pack (20 pcs)", "7.62x54mm R BS ammo pack (20 pcs)", "7.62x54mm R T-46M gzh", "7.62x54mm R BT gzh",
      "7.62x54mm R SP BT", "9x21mm P gzh", "9x39mm BP gs", "7.62x39mm SP", "7.62x51mm TCW SP", "5.45x39mm BT gs", "5.45x39mm T gs",
      "5.45x39mm FMJ", "5.56x45mm FMJ", "5.56x45mm FMJ ammo pack (50 pcs)", "5.56x45mm FMJ ammo pack (100 pcs)", "5.56x45mm M856",
      "5.56x45mm M856A1", "4.6x30mm JSP SX", "SR-2M Veresk 9x21 submachine gun"]
RU = ["9x19мм Пст гж", "9x18мм ПМ ПСО гж", "9x18мм ПМ Пст гж", "5.45x39мм ПС гс", "Пачка патронов 9x18мм ПМ ПСО гж (50 штук)",
      "Пачка патронов 9x18мм ПМ ПСВ (50 штук)"]


def item(name: str) -> dict:
    return {"id": name, "name": name, "shortName": name, "types": ["ammo"], "properties": {"caliber": "Caliber"}, "avg24hPrice": 1,
            "width": 1, "height": 1, "weight": 0.1, "sellFor": [{"vendor": {"name": "Flea Market"}, "priceRUB": 1000}]}


CUR = {"en": [item(n) for n in EN], "ru": [item(n) for n in RU]}
ta._json_fetch_catalog = lambda lang, mode: (CUR[lang], {}, [])
ta._graphql_fetch_items = lambda lang, mode: CUR[lang]
for lg in CUR:
    ta._refresh_one(lg, "regular")

for lang, text, want in [
    ("en", "특수 슬릇 9xigmm Pst (M62 GPS gzh", "9x19mm Pst gzh"),
    ("en", "9xigmm PM PSO ammo pack (50 pcs] gzh", "9x18mm PM PSO gzh ammo pack (50 pcs)"),
    ("en", "762x54mm R PS ammo pack (2D pEs) gzh", "7.62x54mm R PS gzh ammo pack (20 pcs)"),
    ("en", "매물 762x54mm RT-46M gzh 3zh", "7.62x54mm R T-46M gzh"),
    ("en", "7.62x54mm R BT gzh SP", "7.62x54mm R BT gzh"),
    ("en", "확인중 005 762x39mm SP TCW SP", "7.62x39mm SP"),
    ("en", "D/3D 0/30 gx2lmm P SR-2M gzh", "9x21mm P gzh"),
    ("en", "556x45mm FMJ ammo pack (IDO pcs)", "5.56x45mm FMJ ammo pack (100 pcs)"),
    ("en", "56 556x45mm M856 세한 1000)", "5.56x45mm M856"),
    ("en", "즐겨찾기 545x39mm bt", "5.45x39mm BT gs"),
    # 구경 숫자를 한 자리 잘못 읽어도 맞던 것은 그대로
    ("en", "9x18mm Pst gzh", "9x19mm Pst gzh"),
    ("en", "9x19mm PM PSO gzh", "9x18mm PM PSO gzh"),
    ("en", "9x38mm BP gs", "9x39mm BP gs"),
    ("en", "5.56x39mm FMJ", "5.56x45mm FMJ"),
    ("en", "46x3Dmm JSP", "4.6x30mm JSP SX"),
    # 상자 글자가 깨지거나 뒤가 잘려도 낱알 탄으로 바뀌지 않는다
    ("en", "gxigmm Pst @zh ammD Dack (5C", "9x19mm Pst gzh ammo pack (50 pcs)"),
    ("en", "9xigmm Pst gzh amrno gack (50", "9x19mm Pst gzh ammo pack (50 pcs)"),
    ("en", "9xigmm Pst gzh (2)", "9x19mm Pst gzh"),
    # 구경도 이름도 안 맞으면 다른 탄을 보이지 않는다
    ("en", "556x45mm MI pack (50 pcs)", None),
    ("en", "5.45x39mm RIP", None),
    # 총 이름은 이 규칙과 상관없다
    ("en", "SR-2M Veresk 9x2l submachine gun", "SR-2M Veresk 9x21 submachine gun"),
    ("ru", "675 9xigмм Пст гж (M62", "9x19мм Пст гж"),
    ("ru", "Пачка патронов 9xi8мм ПМ ПСО (50 штук) гж", "Пачка патронов 9x18мм ПМ ПСО гж (50 штук)"),
]:
    r = ta._cache_lookup(text, lang, "regular", None)
    got = r.get("id") if r else None
    if got != want:
        FAILS += 1
    print(("OK   " if got == want else "FAIL ") + f"{text!r} → {got!r}" + ("" if got == want else f" (기대 {want!r})"))

print("전부 통과" if FAILS == 0 else f"{FAILS}건 실패")
sys.exit(1 if FAILS else 0)
