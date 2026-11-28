# 11-28 시즌 종료 대비 — 시장 가격 갱신 시각(원본 아이템 updated 최댓값)을 기억하고, 목록 나이와 따로 알려 준다.
#   python test_market_age.py
import time

import tarkov_api as T
import tarkov_json_fallback as tj

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


tj._market_ts.clear()
tj._remember_market_ts("pvp-season", {
    "a": {"updated": "2026-12-07T10:00:00.000Z"},
    "b": {"updated": "2026-12-07T12:30:00.000Z"},
    "c": {"updated": None},
    "d": {"updated": "이상한 값이지만 길이는 충분함"},
    "e": "목록 아님",
})
eq("가장 늦은 updated", tj.market_ts("pvp-season"), 1796646600.0)
eq("모르는 모드는 regular 칸(없음)", tj.market_ts("arena"), None)
tj._remember_market_ts("regular", {"x": {"updated": None}})
eq("updated 가 하나도 없으면 기록 안 함", tj.market_ts("regular"), None)

# tarkov_api: 목록 받은 시각과 따로 — (언어, 모드)별 시장 나이
with T._price_cache_lock:
    T._price_market_ts[("ko", "pvp-season")] = time.time() - 30 * 3600
age = T.market_age("ko", "pvp-season")
eq("시장 나이(30시간)", round(age / 3600), 30)
eq("모르면 None", T.market_age("ko", "pve"), None)

# 스냅샷에 저장·복원되는지(디스크 시세로 시작해도 알 수 있게) — 임시 폴더에
import os  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

tmp = Path(tempfile.mkdtemp())
T._snapshot_dir = lambda: tmp
T._save_snapshot("ko", "pvp-season", {"볼트": {"id": "i1", "name": "볼트"}}, None, "json", 1796646600.0)
doc = T._load_snapshot("ko", "pvp-season")
eq("스냅샷에 mts 저장", doc.get("mts"), 1796646600.0)
with T._price_cache_lock:
    T._price_cache.pop(("ko", "pvp-season"), None)
    T._price_market_ts.pop(("ko", "pvp-season"), None)
T.load_snapshots()
with T._price_cache_lock:
    eq("스냅샷에서 시장 시각 복원", T._price_market_ts.get(("ko", "pvp-season")), 1796646600.0)

print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
raise SystemExit(1 if fails else 0)
