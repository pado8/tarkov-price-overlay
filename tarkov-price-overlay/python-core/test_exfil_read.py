"""탈출구 목록 읽기 시험. 실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_exfil_read.py
앞부분은 글자 읽기 없이 맞추기 규칙만, 끝은 이 PC 의 실제 사진(있을 때만, 코어 2개·낮은 우선순위)."""
import os
from pathlib import Path

import radar

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


names = ["Klimov Street (Flare)", "Klimov Shopping Mall Exfil", "Pinewood Basement (Co-Op)", "Courtyard", "Primorsky Ave Taxi V-Ex", "Crash Site"]
eq("원문 'Klimov Street (Flare)' ↔ 한국어 화면 'Klimov Street (조명탄 탈출구)'",
   radar.match_exfils(["탈출지점05 Klimov Street (조명단 탈출구)"], names), {"Klimov Street (Flare)"})
eq("괄호까지 같은 이름은 그대로", radar.match_exfils(["06 Pinewood Basement (Co-Op)"], names), {"Pinewood Basement (Co-Op)"})
eq("한두 글자 틀림(Caurtyard)은 비슷한 이름으로", radar.match_exfils(["탈출지점01 Caurtyard ??:??:??"], names), {"Courtyard"})
dup = ["Smugglers' Path (Co-op)", "Smugglers' Path"]
eq("괄호 빼면 다른 탈출구와 같아지는 이름은 괄호 뺀 열쇠를 안 만듦", radar.match_exfils(["Smugglers' Path"], dup), {"Smugglers' Path"})


class R:  # readtext 결과 흉내: (상자, 글자, 신뢰도)
    @staticmethod
    def box(x, y):
        return [[x, y], [x + 50, y], [x + 50, y + 20], [x, y + 20]]


res = [(R.box(300, 100), "V-Ex", 0.9), (R.box(10, 101), "42x/:02 Primorsky Ave", 0.9), (R.box(200, 99), "Taxi", 0.9),
       (R.box(10, 150), "03 Crash Site", 0.9), (R.box(10, 200), "흐림", 0.1)]
lines = radar._join_rows(res, tol=8)
eq("같은 높이 조각을 x 순서로 한 줄로", lines, ["42x/:02 Primorsky Ave Taxi V-Ex", "03 Crash Site"])
eq("이은 줄로 'Primorsky Ave Taxi V-Ex' 맞춤", radar.match_exfils(lines, names), {"Primorsky Ave Taxi V-Ex", "Crash Site"})
# 두 줄로 접힌 긴 이름(시내 스캐브): 아랫줄 'Parking' 이 같은 줄로 붙어 앞에 오면 안 된다
wrap = [(R.box(10, 300), "게임종료03 Cardinal Apartment Complex", 0.9), (R.box(10, 322), "Parking", 0.9), (R.box(10, 360), "게임종료04 Klimov Shopping Mall Exfil", 0.9)]
wl = radar._join_rows(wrap)
eq("접힌 아랫줄은 따로(글자 높이 절반 기준)", wl[1], "Parking")
eq("접힌 이름은 이웃 줄 이어 붙여 맞춤", radar.match_exfils(wl, ["Cardinal Apartment Complex Parking", "Klimov Shopping Mall Exfil"]),
   {"Cardinal Apartment Complex Parking", "Klimov Shopping Mall Exfil"})

eq("단어 순서가 바뀐 줄(실측 'rarking Cardinal Apartment Complex')도 맞춤",
   radar.match_exfils(["게임종료03 rarking Cardinal Apartment Complex"], ["Cardinal Apartment Complex Parking", "Courtyard"]),
   {"Cardinal Apartment Complex Parking"})
eq("단어 맞추기는 이웃 줄을 이은 것엔 안 씀(서로 다른 탈출구 단어가 섞인 오탐 방지)",
   radar.match_exfils(["01 Smugglers Boat", "02 Path to Lighthouse"], ["Smugglers' Path", "Smugglers' Boat", "Path to Lighthouse"]),
   {"Smugglers' Boat", "Path to Lighthouse"})

RES = ["Armored Train", "Heating Pipe", "Exit to Woods", "Hole in the Wall by the Mountains", "Cliff Descent", "Sewer Manhole", "D-2",
       "Checkpoint Fence", "Bunker Hermetic Door", "Scav Lands (Co-Op)", "Depot Hermetic Door"]
eq("12-04 리저브 실사진 글자 — 6개 전부(접힌 'Hole in the Wall…' 포함)", radar.match_exfils(
    ["게임종료01 Armored Train ??:??:??", "게임종료02 Scav Lands (Co-Op)", "게임종료03 Sewer Manhale", "게임종료04 Maentaing Hale in the Wall by the",
     "게임종료05 Depot Hermetic Daor", "게임종료06 Checkpaint Fence", "지역이동01 세관으로 이동", "지역이동02 삼림으로 이동"], RES),
   {"Armored Train", "Scav Lands (Co-Op)", "Sewer Manhole", "Hole in the Wall by the Mountains", "Depot Hermetic Door", "Checkpoint Fence"})
eq("단어 하나가 아예 다르면 안 맞춤", radar.match_exfils(["04 Path to Shoreline"], ["Path to Lighthouse", "Armored Train"]), set())

# 실제 사진(시내 PvE, 같은 레이드 두 장) — 있을 때만
S = Path(os.environ.get("USERPROFILE", "")) / "Documents" / "Escape from Tarkov" / "Screenshots"
shots = [p for tag in ("20-39", "20-46") for p in S.glob(f"2026-11-08[[]{tag}]*") if radar.exfil_banner(p)]
if shots:
    import ctypes

    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.SetPriorityClass(k.GetCurrentProcess(), 0x40)  # 게임보다 늘 뒤
    import torch

    torch.set_num_threads(2)
    truth = {"Courtyard", "Primorsky Ave Taxi V-Ex", "Crash Site", "Damaged House", "Klimov Street (Flare)", "Pinewood Basement (Co-Op)"}
    all_names = radar.exfil_names("streets-of-tarkov")
    alias = radar.exfil_aliases("streets-of-tarkov", "ko")  # 앱과 같은 길 — 사진 속 옛 이름은 지도 자료의 새 이름으로 읽힌다
    truth = {alias.get(n, n) for n in truth}
    for p in shots:
        got = radar.match_exfils(radar.read_exfil_lines(p, "ko"), all_names, alias)
        eq(f"실제 사진 {p.name[:17]} 한국어 게임 → 6개 전부", got, truth)
else:
    print("   (실제 사진 없음 — 건너뜀)")

# 한국어판 O 목록은 ko 자료 문자열 — 영어판 이름으로만 맞추면 'Warehouse 17' 이 다른 탈출구 'Warehouse 4' 로 맞는다
cus = ["Warehouse 4", "Gate Near Medblock", "Reserve Checkpoint", "Railroad to Reserve", "Crossroads"]
cus_alias = {"Warehouse 17": "Gate Near Medblock", "Scav checkpoint": "Reserve Checkpoint", "Railroad To Military Base": "Railroad to Reserve"}
eq("한국어판 'Warehouse 17' → Gate Near Medblock(Warehouse 4 아님)",
   radar.match_exfils(["게임종료01 Warehouse 17", "게임종료02 Scav checkpoint"], cus, cus_alias), {"Gate Near Medblock", "Reserve Checkpoint"})
eq("한국어판 'Railroad To Military Base' → Railroad to Reserve", radar.match_exfils(["03 Railroad To Military Base"], cus, cus_alias), {"Railroad to Reserve"})
eq("영어 화면 이름은 별칭이 있어도 그대로", radar.match_exfils(["01 Gate Near Medblock", "02 Crossroads"], cus, cus_alias), {"Gate Near Medblock", "Crossroads"})
loc_ko, loc_en = {"k1": "Scav checkpoint", "k2": "Klimov Street (조명탄 탈출구)"}, {"k1": "Reserve Checkpoint", "k2": "Klimov Street (Flare)"}
eq("한국어 화면 표시 = ko 자료 문자열(한글 없어도)", [radar._disp_name(loc_ko, loc_en, "k1", "ko"), radar._disp_name(loc_ko, loc_en, "k2", "ko")],
   ["Scav checkpoint", "Klimov Street (조명탄 탈출구)"])
eq("ru·zh 화면 = 그 언어 자료 문자열", [radar._disp_name({"k1": "Старая заправка"}, loc_en, "k1", "ru"), radar._disp_name({"k1": "老加油站"}, loc_en, "k1", "zh")],
   ["Старая заправка", "老加油站"])
eq("자료가 비면 영어판", radar._disp_name({}, loc_en, "k1", "ru"), "Reserve Checkpoint")
eq("다른 언어(예: de)는 예전대로 영어판", radar._disp_name({"k1": "Scav checkpoint"}, loc_en, "k1", "de"), "Reserve Checkpoint")

# 세관 옛 주유소는 스캐브 줄(ko 'Old Gas Station Gate')·PMC 줄(ko 'Old Gas Station')이 하나로 합쳐진다 —
# 두 한국어 이름이 다르면 합친 공용 하나엔 영어판 이름(사이트와 같음). 스캐브 줄이 먼저여도 'Gate' 가 남지 않게
# 이름은 사이트(guide_static.current_extracts)와 같은 줄 — 첫 줄, 첫 줄에 조건이 없고 뒷줄에 있으면 뒷줄
# (세관 PMC 주유소 줄에만 조명탄 조건, extract_conditions.py) → ko 'Old Gas Station' · zh '老加油站' · ru 첫 줄 그대로
gas_m = {"normalizedName": "customs", "extracts": [
    {"name": "ex_customs_scav_gasstation", "faction": "scav", "position": {"x": 1, "y": 0, "z": 1}},
    {"name": "ex_customs_pmc_gasstation", "faction": "pmc", "position": {"x": 1, "y": 0, "z": 1}}]}
gas_en = {"ex_customs_scav_gasstation": "Old Gas Station", "ex_customs_pmc_gasstation": "Old Gas Station"}
def _gas(loc, lang, m=gas_m):
    return [x["name"] for x in radar.compact_map_features(m, loc, gas_en, lang).get("extracts") or []]
eq("두 줄 이름이 다르면 조건 있는 PMC 줄 이름(ko)", _gas({"ex_customs_scav_gasstation": "Old Gas Station Gate", "ex_customs_pmc_gasstation": "Old Gas Station"}, "ko"), ["Old Gas Station"])
eq("zh 도 같은 줄 = '老加油站'(영어로 돌리지 않음)", _gas({"ex_customs_scav_gasstation": "老加油站铁路门", "ex_customs_pmc_gasstation": "老加油站"}, "zh"), ["老加油站"])
eq("PMC 줄이 먼저여도 같은 이름", _gas({"ex_customs_scav_gasstation": "老加油站铁路门", "ex_customs_pmc_gasstation": "老加油站"}, "zh",
   {"normalizedName": "customs", "extracts": list(reversed(gas_m["extracts"]))}), ["老加油站"])
road_m = {"normalizedName": "shoreline", "extracts": [
    {"name": "Scav Road to Customs", "faction": "scav", "position": {"x": 1, "y": 0, "z": 1}},
    {"name": "Road to Customs", "faction": "pmc", "position": {"x": 1, "y": 0, "z": 1}}]}
eq("둘 다 조건 없으면 첫 줄(ru 'Дорога на Таможню', 사이트와 같음)",
   [x["name"] for x in radar.compact_map_features(road_m, {"Scav Road to Customs": "Дорога на Таможню", "Road to Customs": "Дорога На Таможню"},
    {"Scav Road to Customs": "Road to Customs", "Road to Customs": "Road to Customs"}, "ru").get("extracts") or []], ["Дорога на Таможню"])

print("\n" + ("전부 통과" if not fails else f"실패 {fails}"))
raise SystemExit(1 if fails else 0)
