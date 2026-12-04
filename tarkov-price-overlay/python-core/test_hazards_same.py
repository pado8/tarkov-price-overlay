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
# 12-05 사용자: 맵 밖 저격 구역(서쪽 위·동쪽 테라그룹 아래·남동쪽)은 있어야 하고, 지뢰는 테라그룹 것만 없고 엠파이어 것은 남는다
near = lambda h, x, z: abs(h["p"][0] - x) < 15 and abs(h["p"][2] - z) < 15
mines = [h for h in a["hazards"] if h.get("type") == "minefield"]
ok = (same and sum(1 for h in a["hazards"] if h.get("type") == "border") == 3 and len(a["extracts"]) == len(b["extracts"])
      and not any(near(h, -46, 30) for h in mines) and any(near(h, 59, 170) for h in mines))
print(f"그라운드 제로 위험 구역 {len(a['hazards'])} · 21+ {len(b['hazards'])} · 같음 {same}")
print("전부 통과" if ok else "실패")
sys.exit(0 if ok else 1)
