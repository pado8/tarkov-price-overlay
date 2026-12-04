"""12-04 그라운드 제로의 위험 구역은 21+ 와 같아야 한다(사용자: 두 맵 차이는 광신도뿐). 캐시 자료가 없으면 건너뜀."""
import json
import sys

import radar as R

a = R.map_features("ground-zero", "ko")
b = R.map_features("ground-zero-21", "ko")
if not a or not b:
    print("건너뜀 — 지도 자료 없음")
    sys.exit(0)
same = json.dumps(a["hazards"], sort_keys=True, ensure_ascii=False) == json.dumps(b["hazards"], sort_keys=True, ensure_ascii=False)
ok = same and not any(h.get("type") == "border" for h in a["hazards"]) and len(a["extracts"]) == len(b["extracts"])
print(f"그라운드 제로 위험 구역 {len(a['hazards'])} · 21+ {len(b['hazards'])} · 같음 {same}")
print("전부 통과" if ok else "실패")
sys.exit(0 if ok else 1)
