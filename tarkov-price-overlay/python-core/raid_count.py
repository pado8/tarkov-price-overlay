"""하루 요약용 레이드 수(12-05 통계 세션 요청) — 맵별 rq<맵> · 모드별 rmp(PVP)·rmv(PVE)·rmz(시즌).

왜: 맵 손질·퀘스트 사진을 어느 맵부터 할지 '실제로 많이 들어가는 맵' 순서로 정하고, 시즌 서버로 옮긴 정도를 설정값이 아니라
실제 레이드로 보려고. 게임 로그의 레이드 시작 줄(GameStarted)을 그 앞 맵 로딩 줄(scene preset path)과 짝짓는다
(이 PC 로그 12세션 실측: 로딩 33 · 시작 33, 로딩 → 시작 40~191초). 모드는 그 세션 폴더의 모드 줄.

엔진이 뜬 뒤 시작한 레이드만 센다(지난 로그를 다시 세지 않게). 앱이 같은 PC 안에서 가져가면(take) 0 으로 비운다 —
밖으로 나가는 요청은 없다. 하루 요약에 붙어 하루 1번 함께 간다.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

# 맵 slug(radar.map_from_preset) → 하루 요약 키 꼬리. 낮·밤 공장, 그라운드 제로 두 판은 하나로.
MAP_KEY = {
    "customs": "cu", "factory": "fa", "night-factory": "fa", "woods": "wo", "shoreline": "sl",
    "interchange": "in", "reserve": "rs", "lighthouse": "lh", "streets-of-tarkov": "st", "the-lab": "lb",
    "ground-zero": "gz", "ground-zero-21": "gz", "the-labyrinth": "ly", "terminal": "tm", "icebreaker": "ib",
}
MODE_KEY = {"pvp": "rmp", "pve": "rmv", "season": "rmz"}
LOAD_WINDOW_SEC = 30 * 60  # 레이드 시작보다 이만큼 넘게 앞선 로딩은 그 레이드 맵으로 보지 않는다(→ rqxx)

_lock = threading.Lock()
_since = time.time()
_seen: set[tuple[str, float]] = set()
_logs = None


def count_folder(rows: list, folder_mode: str | None, since: float, seen: set, folder_key: str) -> dict[str, int]:
    """한 로그 폴더의 _LogMaps 읽은 결과(rows) → 새로 센 {키: 수}. seen 에 (폴더, 시작 시각)을 더한다(시험용으로 따로 둠)."""
    loads = sorted(e for evs, _, _ in rows for e in evs)
    starts = sorted(t for _, _, mk in rows for (t, k) in mk if k == "started")
    out: dict[str, int] = {}
    for t in starts:
        if t < since or (folder_key, t) in seen:
            continue
        seen.add((folder_key, t))
        ld = None
        for e in loads:
            if e[0] <= t and t - e[0] <= LOAD_WINDOW_SEC:
                ld = e
        k = "rq" + (MAP_KEY.get(ld[2], "xx") if ld else "xx")
        out[k] = out.get(k, 0) + 1
        mk = MODE_KEY.get(folder_mode or "")
        if mk:
            out[mk] = out.get(mk, 0) + 1
    return out


def take() -> dict[str, int]:
    """엔진이 뜬 뒤 새로 시작한 레이드 수 {rq..: n, rm.: n}. 한 번 준 레이드는 다시 안 준다. 실패하면 빈 dict."""
    global _logs
    try:
        import quest_tracker as qt
        import radar
    except Exception:  # noqa: BLE001
        return {}
    with _lock:
        try:
            if _logs is None:
                _logs = radar._LogMaps()
            inst = qt.get_tracker()._effective_install_path()
            folders: list[Path] = qt._list_log_folders(inst)[-3:] if inst else []
            out: dict[str, int] = {}
            for f in folders:
                rows = _logs._read([f])
                mode = None
                if any(k == "started" for _, _, mk in rows for (_t, k) in mk):
                    mode = qt._detect_mode_signal(f)
                for k, n in count_folder(rows, mode, _since, _seen, f.name).items():
                    out[k] = out.get(k, 0) + n
            return out
        except Exception as e:  # noqa: BLE001
            print(f"[raid_count] {e!r}")
            return {}
