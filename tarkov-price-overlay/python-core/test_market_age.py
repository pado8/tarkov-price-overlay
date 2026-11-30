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

# 11-30 실측(PVE 11-27 부터 수집 멈춤): updated 는 파일을 다시 만들 때마다 새로 찍히고 실제 수집 시각은 lastScan
tj._remember_market_ts("pve", {
    "a": {"updated": "2026-11-30T01:38:04.000Z", "lastScan": "2026-11-27T09:18:04.000Z", "avg24hPrice": 50700},
    "b": {"updated": "2026-11-30T02:08:00.000Z", "lastScan": "2026-11-27T10:58:00.000Z", "avg24hPrice": 1200},
    "c": {"updated": "2026-11-30T02:08:00.000Z", "lastScan": "2026-11-30T02:00:00.000Z", "avg24hPrice": None},  # 시세 없는 것은 안 봄
})
eq("updated 는 새것·lastScan 은 3일 전 → lastScan(멈춤)", tj.market_ts("pve"), 1795777080.0)  # 2026-11-27T10:58Z
# 11-30 오후: PVE 수집이 일부만 다시 돎(새 값 1개·옛 값 4개) — 최댓값이면 '방금'이지만 중앙값은 아직 11-27
_old = {"updated": "2026-11-30T05:00:00.000Z", "lastScan": "2026-11-27T10:58:00.000Z", "avg24hPrice": 100}
tj._remember_market_ts("pve", {"n1": {"updated": "2026-11-30T05:00:00.000Z", "lastScan": "2026-11-30T04:50:00.000Z", "avg24hPrice": 100},
                               "o1": _old, "o2": _old, "o3": _old, "o4": _old})
eq("일부만 새로 수집(1/5) → 중앙값은 아직 멈춘 때", tj.market_ts("pve"), 1795777080.0)
_new = {"updated": "2026-11-30T05:00:00.000Z", "lastScan": "2026-11-30T04:50:00.000Z", "avg24hPrice": 100}
tj._remember_market_ts("pve", {"n1": _new, "n2": _new, "n3": _new, "o1": _old, "o2": _old})
eq("절반 넘게 새로 수집(3/5) → 중앙값이 새 시각(풀림)", tj.market_ts("pve"), 1796014200.0)  # 2026-11-30T04:50Z
tj._remember_market_ts("pve", {"a": {"updated": "2026-11-30T01:38:04.000Z", "avg24hPrice": 50700}})
eq("lastScan 이 하나도 없으면 updated 로", tj.market_ts("pve"), 1796002684.0)  # 2026-11-30T01:38:04Z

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
