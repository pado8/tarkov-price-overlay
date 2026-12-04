"""12-05 낮 공장 지도에도 야간 공장의 광신도를 '야간에만' 표시와 함께 넣는다. 캐시 자료가 없으면 건너뜀."""
import sys

import radar as R

f = R.map_features("factory", "ko")
n = R.map_features("night-factory", "ko")
if not f or not n:
    print("건너뜀 — 지도 자료 없음")
    sys.exit(0)
if not n.get("cultists"):
    print("건너뜀 — 야간 공장 자료에 광신도 없음")
    sys.exit(0)
ok = (len(f["cultists"]) == len(n["cultists"]) and all(z.get("note") == "night" for z in f["cultists"])
      and all(not z.get("note") for z in n["cultists"]) and [z["bosses"] for z in f["cultists"]] == [z["bosses"] for z in n["cultists"]])
print(f"공장 광신도 {len(f['cultists'])} · 야간 공장 {len(n['cultists'])}")
print("전부 통과" if ok else "실패")
sys.exit(0 if ok else 1)
