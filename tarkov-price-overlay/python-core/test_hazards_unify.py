"""12-04 위험 영역(맵 밖 저격 구역·지뢰·빨간 박스)은 종류와 상관없이 서로 겹치지 않아야 한다(겹치면 한 영역으로 합침).
캐시 자료가 없으면 건너뜀."""
import itertools
import sys

import radar as R

try:
    import cv2
    import numpy as np
except Exception:  # noqa: BLE001
    print("건너뜀 — cv2 없음")
    sys.exit(0)

fails = 0
seen = 0
for slug in ("woods", "interchange", "lighthouse", "shoreline", "reserve", "customs", "streets-of-tarkov", "ground-zero"):
    d = R.map_features(slug, "ko")
    if not d:
        continue
    seen += 1
    ar = [h for h in d["hazards"] if h.get("type") in R.HZ_UNIFY_TYPES and len(h.get("outline") or []) >= 3]
    bad = 0
    if len(ar) >= 2:
        allp = np.array([q for h in ar for q in h["outline"]], float)
        x0, z0 = allp.min(0) - 5
        x1, z1 = allp.max(0) + 5
        W, H = int(x1 - x0) + 2, int(z1 - z0) + 2
        ms = []
        for h in ar:
            m = np.zeros((H, W), np.uint8)
            cv2.fillPoly(m, [np.array([[q[0] - x0, q[1] - z0] for q in h["outline"]], np.int32)], 1)
            ms.append(m)
        bad = sum(1 for a, b in itertools.combinations(ms, 2) if int((a & b).sum()) > 20)
    ok = bad == 0 and all(h.get("p") and len(h["outline"]) >= 3 for h in ar)
    fails += not ok
    print(("OK   " if ok else "FAIL ") + f"{slug}: 위험 영역 {len(ar)}개, 겹친 쌍 {bad}")
if not seen:
    print("건너뜀 — 지도 자료 없음")
    sys.exit(0)
print("전부 통과" if not fails else f"실패 {fails}")
sys.exit(1 if fails else 0)
