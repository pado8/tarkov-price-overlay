# 11-29 단어 순서가 뒤바뀐 OCR 구제(tarkov_api._token_sort_match)와 화폐 영어 별칭(data/item_alias.json)
#   python test_token_sort.py
import json
from pathlib import Path

import tarkov_api as T

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


names = ["20x1mm toy gun", "20x1mm toy gun 기본", "Bolts 볼트", "Toy gun 20x1mm 20-round magazine", "Gas analyzer", "Gas mask air filter"]
T._TOKSORT_CACHE.clear()
eq("뒤바뀐 순서 + 0/D 오독 구제", T._token_sort_match("2Dxlmm gun toy", names), "20x1mm toy gun")
eq("앞에 잡문자 하나", T._token_sort_match("5 2Dxlmm gun toy", names), "20x1mm toy gun")
eq("완전히 다른 이름은 안 고름", T._token_sort_match("Gun oil bottle", names), None)
eq("1·2등이 비슷하면 안 고름", T._token_sort_match("gas filter", ["Gas filter A", "Gas filter B"]), None)

alias = json.loads((Path(__file__).resolve().parent / "data" / "item_alias.json").read_text(encoding="utf-8"))["ko"]
eq("달러 영어 별칭", (alias.get("Dollars"), alias.get("USD")), ("5696686a4bdc2da3298b456a", "5696686a4bdc2da3298b456a"))
eq("유로·루블 영어 별칭", (alias.get("Euros"), alias.get("Roubles")), ("569668774bdc2da2298b4568", "5449016a4bdc2d6f028b456f"))

print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
raise SystemExit(1 if fails else 0)
