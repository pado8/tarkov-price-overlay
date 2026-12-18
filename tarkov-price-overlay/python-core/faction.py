"""PMC 진영(BEAR/USEC) — 11-06.

퀘스트 503개 중 34개(BEAR 17·USEC 17)는 진영 전용이다(Textile·Drip-Out·Gunsmith 일부 등). 앱은 진영을 몰라서
카드에 같은 이름 퀘스트가 두 줄(BEAR 판·USEC 판) 나왔다. 게임 로그에는 내 진영이 직접 안 남는다(11-06 로그 10종 확인)
→ 로그에서 이미 읽는 퀘스트 상태로 추정한다: 진영 전용 퀘스트를 하나라도 받았거나(started) 끝냈으면(completed·failed)
그 진영. 표는 json.tarkov.dev 퀘스트 문서(factionName)에서 만든다 — 아이템과 상관없는 진영 퀘스트(A Big Loss 등)까지 다.
네트워크·문서 문제면 빈 표 → '모름'(None). 조회를 막지 않는다.
"""
from __future__ import annotations

import threading
import time
from collections import Counter

FACTIONS = ("BEAR", "USEC")
_TTL_SEC = 6 * 3600
_lock = threading.Lock()
_cache: tuple[float, dict[str, str]] | None = None


def _fetch() -> dict[str, str]:
    import tarkov_json_fallback as tj  # 지연 import — 시험에서 바꿔 끼우기 쉽게

    doc = tj._get_cached("regular/tasks")  # 진영 전용 여부는 모드와 무관(퀘스트 id 도 같다)
    tasks = ((doc.get("data") or {}).get("tasks")) or {}
    return {tid: t["factionName"] for tid, t in tasks.items() if isinstance(t, dict) and t.get("factionName") in FACTIONS}


# 12-18 주말 점검 6차 ①: 예전엔 조회 응답을 만들 때마다(main._build_response) 표가 없으면 그 자리에서 tasks 문서를 받았다
# (json 60초 + 미러 90초). 실패를 기억하지 않아 서버가 응답 없이 매달리면 시세는 이미 찾았는데도 F2 마다 최대 150초 →
# 앱 120초 제한에 걸려 '시간 초과'만 보였다(가짜 서버 실험). 이제 조회 경로는 가진 표(오래됐어도)를 바로 돌려주고,
# 받기는 뒤에서 한 번에 하나만, 실패하면 10분 쉰다. 엔진 시작 때 warm() 으로 미리 받아 첫 조회부터 표가 있게 한다.
_FAIL_BACKOFF_SEC = 600
_fetching = False
_fail_at = 0.0


def _bg_fetch() -> None:
    global _cache, _fetching, _fail_at
    try:
        m = _fetch()
        with _lock:
            if m:
                _cache = (time.time(), m)
            else:
                _fail_at = time.time()
    except Exception as e:  # noqa: BLE001
        print(f"[faction] quest faction table unavailable: {e!r}")
        with _lock:
            _fail_at = time.time()
    finally:
        with _lock:
            _fetching = False


def quest_factions() -> dict[str, str]:
    """{퀘스트 id: 'BEAR'|'USEC'} — 진영 전용 퀘스트만. 막지 않는다: 표가 없거나 오래됐으면 뒤에서 받기를 걸고
    지금 가진 것(없으면 빈 dict → 진영 '모름')을 돌려준다."""
    global _fetching
    now = time.time()
    with _lock:
        if _cache and now - _cache[0] < _TTL_SEC:
            return _cache[1]
        start = not _fetching and now - _fail_at >= _FAIL_BACKOFF_SEC
        if start:
            _fetching = True
        have = _cache[1] if _cache else {}
    if start:
        threading.Thread(target=_bg_fetch, daemon=True, name="faction-table").start()
    return have


def warm() -> None:
    """엔진 시작 때 — 표 받기를 뒤에서 미리 건다."""
    quest_factions()


def detect(status: dict[str, str | None], qf: dict[str, str] | None = None) -> str | None:
    """퀘스트 상태 {id: started|completed|failed} 로 진영 추정. 근거가 없거나 두 진영이 같은 수로 섞이면 None."""
    qf = quest_factions() if qf is None else qf
    c = Counter(qf[q] for q, s in (status or {}).items() if s in ("started", "completed", "failed") and q in qf)
    if not c:
        return None
    (top, n), *rest = c.most_common()
    if rest and rest[0][1] == n:
        return None
    return top
