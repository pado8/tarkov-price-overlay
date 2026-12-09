"""가방이 가득 찼을 때 가운데 '공간 부족 (아이템)' 띠 글자 읽기(12-09).
실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_nospace_ocr.py
(같은 띠를 고친 파생판 matt14509/tarkov-price-overlay(MIT) 의 시험 항목을 참고해 우리 문구에 맞춤)
"""
import sys
import types

if "easyocr" not in sys.modules:  # OCR 모델 없이 문자열 처리만 본다
    stub = types.ModuleType("easyocr")
    stub.Reader = object
    sys.modules["easyocr"] = stub

import ocr  # noqa: E402

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


# 한국어(07-08 사용자 스크린샷으로 확인한 문구) + 바뀔 수 있는 표기
eq("KO 공간 부족", ocr.unwrap_nospace_item("공간 부족 (프로피탈)"), "프로피탈")
eq("KO 공간이 부족", ocr.unwrap_nospace_item("공간이 부족 (프로피탈)"), "프로피탈")
eq("KO 공간 없음", ocr.unwrap_nospace_item("공간 없음 (프로피탈)"), "프로피탈")
eq("KO 괄호가 ㅁ·| 로 읽힘", ocr.unwrap_nospace_item("공간 부족 ㅁ프로피탈|"), "프로피탈")
# 영어
eq("EN NO SPACE", ocr.unwrap_nospace_item("NO SPACE (LEDX)"), "LEDX")
# 러시아어 — 대문자 띠를 라틴 글자로 읽는 경우·앞이 잘린 경우
eq("RU НЕТ МЕСТА", ocr.unwrap_nospace_item("НЕТ МЕСТА (ЭСЛ)"), "ЭСЛ")
eq("RU 라틴으로 읽힌 HET MECTA", ocr.unwrap_nospace_item("HET MECTA (ЭCЛ)"), "ЭCЛ")
eq("RU 섞여 읽힘", ocr.unwrap_nospace_item("HЕT МECТA (Видеокарта)"), "Видеокарта")
eq("RU 앞이 잘림 МЕСТА (", ocr.unwrap_nospace_item("МЕСТА (ЭСЛ)"), "ЭСЛ")
eq("RU Недостаточно места", ocr.unwrap_nospace_item("Недостаточно места (ЭСЛ)"), "ЭСЛ")
# 상태 줄 거르기와 겹치지 않기
eq("RU 띠는 상인 상태 줄로 지우지 않음", ocr.is_price_or_status_line("Недостаточно места (ЭСЛ)"), False)
eq("RU 상인 상태 줄은 그대로 지움", ocr.is_price_or_status_line("Недостаточно денег"), True)
eq("KO 상인 상태 줄은 그대로 지움", ocr.is_price_or_status_line("이 아이템을 판매할 수 없습니다"), True)
# 진짜 이름은 건드리지 않음(전체 목록 ko·en·ru 14,489개로도 걸리는 이름 0 — 12-09 확인)
eq("괄호 든 진짜 이름", ocr.unwrap_nospace_item("9x19mm ammo pack (50 pcs)"), None)
eq("앞머리만 있는 글자", ocr.unwrap_nospace_item("Места"), None)
eq("빈 글자", ocr.unwrap_nospace_item(""), None)

print("\n" + ("전부 통과" if not fails else f"{fails}건 실패"))
sys.exit(1 if fails else 0)
