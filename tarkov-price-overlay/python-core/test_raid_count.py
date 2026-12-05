"""raid_count.py 단위 테스트 — 가짜 로그 읽기 결과로 맵별·모드별 레이드 수를 본다.
실행: PYTHONIOENCODING=utf-8 .venv\\Scripts\\python.exe test_raid_count.py
"""
from __future__ import annotations

import sys

import raid_count as rc

FAILS = 0


def check(name: str, cond: bool, extra: object = "") -> None:
    global FAILS
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra != "" else ""))
    if not cond:
        FAILS += 1


T0 = 1_000_000.0
# _LogMaps._read 한 폴더 결과 꼴: [(로딩 [(시각, 프리셋, slug)], 진영 [], 표시 [(시각, 'started'|'menu'|'end')])]
rows = [(
    [(T0, "customs_preset", "customs"), (T0 + 2000, "factory4_night", "night-factory"), (T0 + 9000, "x", "")],
    [],
    [(T0 + 60, "started"), (T0 + 900, "menu"), (T0 + 2080, "started"), (T0 + 2900, "menu"),
     (T0 + 9000 + 4000, "started")],  # 로딩 뒤 30분 넘어 시작 → 맵 모름
)]

seen: set = set()
out = rc.count_folder(rows, "pve", T0 - 10, seen, "f1")
check("세관 1", out.get("rqcu") == 1, out)
check("밤 공장은 공장으로", out.get("rqfa") == 1, out)
check("로딩과 30분 넘게 떨어지면 rqxx", out.get("rqxx") == 1, out)
check("PVE 3", out.get("rmv") == 3, out)
check("PVP·시즌 없음", "rmp" not in out and "rmz" not in out, out)

again = rc.count_folder(rows, "pve", T0 - 10, seen, "f1")
check("한 번 센 레이드는 다시 안 셈", again == {}, again)

out2 = rc.count_folder(rows, "season", T0 + 1000, set(), "f2")
check("엔진이 뜨기 전 시작은 뺌(since)", out2.get("rqcu") is None and out2.get("rqfa") == 1, out2)
check("시즌은 rmz", out2.get("rmz") == 2, out2)

out3 = rc.count_folder(rows, "mixed", T0 - 10, set(), "f3")
check("모드를 모르면 모드 키 없음", not any(k.startswith("rm") for k in out3), out3)

check("맵 키는 모두 2글자", all(len(v) == 2 for v in rc.MAP_KEY.values()))

print("실패", FAILS)
sys.exit(1 if FAILS else 0)
