"""12-10 사이트가 앱의 익명 통계 켜짐 여부를 판별(/health stats) — 엔진 쪽 시험.
실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_app_stats_flag.py
① 화면이 안 알려 줬으면 사이트 출처 /health 에 stats 키 없음(모름 ≠ 꺼짐) ② 켬 → 1, 끔 → 0
③ 사이트 출처가 아니면(출처 없음·남의 출처) 넣지 않음 ④ 파일에 남아 엔진만 다시 떠도 기억
⑤ /app/stats 는 사이트·남의 출처에서 못 부름(403)."""
import os
import sys
import tempfile

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


tmp = tempfile.mkdtemp(prefix="tpo-statsflag-")
os.environ["LOCALAPPDATA"] = tmp  # quest_tracker._state_dir 가 이 아래에 TarkovPriceOverlay 를 만든다

import main  # noqa: E402
from fastapi import HTTPException  # noqa: E402


class Req:
    def __init__(self, origin=None):
        self.headers = {"origin": origin} if origin else {}
        self.client = None
        self.url = None


SITE = "https://tarkov.aquapado.com"
main._count_site = lambda *a, **k: None
eq("시험 폴더 안에 저장", str(main._app_stats_path()).startswith(tmp), True)

# ① 모름
eq("① 알리기 전 — 사이트 출처에 stats 없음", "stats" in main.health(Req(SITE)), False)

# ② 켬·끔
eq("② 켬 응답", main.app_stats(main.AppStats(on=True)), {"ok": True, "stats": 1})
eq("② 켬 → stats 1", main.health(Req(SITE)).get("stats"), 1)
eq("② 끔 응답", main.app_stats(main.AppStats(on=False)), {"ok": True, "stats": 0})
eq("② 끔 → stats 0(키는 있음)", ("stats" in main.health(Req(SITE)), main.health(Req(SITE)).get("stats")), (True, 0))

# ③ 사이트 출처가 아니면 없음
eq("③ 출처 없음 — stats 없음", "stats" in main.health(Req()), False)
eq("③ 남의 출처 — stats 없음", "stats" in main.health(Req("https://evil.example")), False)

# ④ 엔진만 다시 뜸 = 메모리 값 지우고 파일에서 읽기
main._app_stats_cache, main._app_stats_loaded = None, False
eq("④ 다시 읽어도 끔(0)", main._load_app_stats(), 0)
main.app_stats(main.AppStats(on=True))
main._app_stats_cache, main._app_stats_loaded = None, False
eq("④ 다시 읽어도 켬(1)", main._load_app_stats(), 1)

# ⑤ 창구 보호(같은 의존성 함수 직접)
for o in (SITE, "https://evil.example"):
    try:
        main._require_app_origin(Req(o))
        eq(f"⑤ {o} 에서 /app/stats 막힘", "통과", "403")
    except HTTPException as e:
        eq(f"⑤ {o} 에서 /app/stats 막힘", e.status_code, 403)

# ⑥ 12-10 마지막 사이트 연동 시각(통계를 꺼도 연동한 적이 있으면 보냄의 근거)
eq("⑥ 연동 전 — 기록 없음", main.app_site_link_get(), {"ts": None})
try:
    main.progress(None, Req("https://evil.example"))
except Exception:  # noqa: BLE001 — 진행도 계산이 이 시험 폴더에서 실패해도 기록 여부만 본다
    pass
eq("⑥ 남의 출처 /progress — 기록 안 함", main._load_site_link(), None)
try:
    main.progress(None, Req())
except Exception:  # noqa: BLE001
    pass
eq("⑥ 출처 없는 /progress — 기록 안 함", main._load_site_link(), None)
try:
    main.progress(None, Req(SITE))
except Exception:  # noqa: BLE001
    pass
t1 = main._load_site_link()
eq("⑥ 사이트 출처 /progress — 기록함", isinstance(t1, float) and t1 > 0, True)
main._mark_site_link(t1 + 60)
eq("⑥ 1시간 안 다시 연동 — 파일 다시 안 씀", main._load_site_link(), t1)
main._mark_site_link(t1 + 2 * 3600)
eq("⑥ 1시간 뒤 — 새 시각", main._load_site_link(), t1 + 2 * 3600)
main._site_link_ts, main._site_link_loaded = None, False
eq("⑥ 엔진만 다시 떠도 파일에서 기억", main._load_site_link(), t1 + 2 * 3600)
r = main.app_site_link_post()
eq("⑥ 앱의 '사이트 연동하기' 알림 → 시각 응답", isinstance(r["ts"], float), True)

print("전부 통과" if not fails else f"실패 {fails}개")
sys.exit(1 if fails else 0)
