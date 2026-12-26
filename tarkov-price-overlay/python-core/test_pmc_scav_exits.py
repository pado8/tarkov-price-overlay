"""시즌 특성으로 그 판에 PMC 에게 열린 스캐브 탈출구: output 로그 줄을 읽어 내부 이름을 뽑고,
이번 레이드 것만 골라 지도 자료의 영어 이름으로 바꾼다. 지도 자료가 없으면 이름 대응은 건너뜀."""
import tempfile
from pathlib import Path

import radar as R

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


LOG = """2026-12-27 02:35:52.125|1.4.0.0.49581|Info|output|application|scene preset path:maps/shopping_mall.bundle rcid:Shopping_Mall.ScenesPreset.asset
2026-12-27 02:37:56.162|1.4.0.0.49581|Info|output|[exfiltration] PMC scav exits applied (000000000000000000000000): [ex_interchange_scav_powerstation]
2026-12-27 03:08:30.840|1.4.0.0.49581|Info|output|application|scene preset path:maps/customs_preset.bundle rcid:bigmap.scenespreset.asset
2026-12-27 03:10:09.275|1.4.0.0.49581|Info|output|[exfiltration] PMC scav exits applied (000000000000000000000000): [ex_customs_scav_milbase_cp, ex_customs_scav_admin]
2026-12-27 03:10:10.000|1.4.0.0.49581|Info|output|[exfiltration] PMC scav exits applied (000000000000000000000000): []
"""
rows = R.parse_pmc_scav_exits(LOG)
eq("줄 3개", [n for _, n in rows], [["ex_interchange_scav_powerstation"], ["ex_customs_scav_milbase_cp", "ex_customs_scav_admin"], []])
t_load = R._clk_line_epoch("2026-12-27 03:08:30.840")
eq("이번 레이드(로딩 뒤) 마지막 줄", R.pmc_scav_exits_for(rows[:2], {"state": "raid", "ts": t_load}), ["ex_customs_scav_milbase_cp", "ex_customs_scav_admin"])
eq("지난 레이드 줄은 안 씀", R.pmc_scav_exits_for(rows[:1], {"state": "raid", "ts": t_load}), [])
eq("레이드 밖이면 없음", R.pmc_scav_exits_for(rows[:2], {"state": "out", "ts": t_load}), [])
eq("빈 목록 줄이 마지막이면 없음", R.pmc_scav_exits_for(rows, {"state": "raid", "ts": t_load}), [])

# 파일에서 새로 붙은 부분만 읽기
d = Path(tempfile.mkdtemp())
f = d / "2026.12.27_2-34-59_1.4.0.0.49581 output_000.log"
half = LOG.index("2026-12-27 03:08")
f.write_bytes(LOG[:half].encode())
c = R._RaidClock()
c.latest(d)
eq("처음 읽기", [n for _, n in c.pex], [["ex_interchange_scav_powerstation"]])
f.write_bytes(LOG.encode())
c.latest(d)
eq("이어 읽기", len(c.pex), 3)

try:
    ok_doc = bool((R._doc("regular/maps") or {}).get("maps"))
except Exception:  # noqa: BLE001
    ok_doc = False
if ok_doc:
    eq("세관 내부 이름 → 영어 이름", R.pmc_scav_exit_names("customs", ["ex_customs_scav_milbase_cp"]), ["Reserve Checkpoint"])
    eq("자료에 없는 이름은 뺌", R.pmc_scav_exit_names("customs", ["ex_no_such_exit"]), [])
    doc = R.map_features("customs", "en", "regular")
    eq("지도 탈출구의 en 과 같은 값", "Reserve Checkpoint" in [x.get("en") for x in doc["extracts"]], True)
else:
    print("건너뜀 — 지도 자료 없음")
print("실패", fails)
raise SystemExit(1 if fails else 0)
