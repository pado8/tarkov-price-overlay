"""Quest progress tracker — parses EFT game logs to detect quest start/complete/fail.

Pure file-reading: opens push-notifications log files that the game writes to disk
and parses JSON blocks for `new_message` notifications with quest-related types.
No game memory access, no DLL injection, no process interaction — same safety
profile as reading any text file the game produced.

PVE vs PVP separation
---------------------
EFT writes a separate log session folder per launch, and each session is either
PVP (regular) or PVE. Quest progress on the two servers is independent — a quest
completed on PVE is NOT completed on PVP, and vice versa. So we detect the mode
per session folder and keep two parallel quest-state dicts. Mode detection uses
two signals, in order:

  1. application_*.log line ~141: "|Info|application|Session mode: Pve" (1.1+: Regular=영구PVP, PvpSeason=시즌; 구버전은 Pvp)
  2. backend_*.log first ~20 lines: the /client/game/start request URL is either
     gw-pve.escapefromtarkov.com or gw-pvp.escapefromtarkov.com

The first signal is more reliable but only appears once per session. The second
is a fallback. Default is "pvp" if neither is found — matches the pre-PVE
historical assumption.

Reference for the log format:
- Zeliper/Tarkov-Item-Helper LogSyncService.cs
- Live EFT writes to: <install>/Logs/log_YYYY.MM.DD_HH-MM-SS_VERSION/
- SPT-AKI / some custom builds use: <install>/build/Logs/...
  We try both layouts so users on either don't have to know the difference.
  File name pattern: <timestamp> <player>_push-notifications_*.log

Quest event JSON shape:
    {
      "type": "new_message",
      "message": {
        "type": 10 | 11 | 12,         # 10=Started, 11=Failed, 12=Completed
        "templateId": "<questId> ...", # first space-separated token = quest ID
        "dt": 1700000000               # unix epoch seconds
      },
      "dialogId": "<traderId>"
    }
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Literal, Optional

# Quest event message type codes (from EFT push-notifications schema).
MSG_STARTED = 10
# 초기화 자동 감지(_apply_detected_restart): 완료 → 다시 시작이 6시간 안에 3개 이상이면
RESTART_MIN_QUESTS = 3
RESTART_WINDOW_SEC = 6 * 3600
RESTART_SLACK_SEC = 300
# 시즌이 새로 열린 때(epoch 초, 개막 점검이 시작된 시각). 시즌 모드 캐릭터는 시즌마다 새로 시작하므로
# 그 전의 시즌 모드 퀘스트 기록은 지난 시즌 것이다. 새 시즌이 열리면 여기에 한 줄 더한다.
SEASON_STARTS: tuple[int, ...] = (
    1798268400,  # 시즌 2 — 2026-12-26 07:00 UTC
)
MSG_FAILED = 11
MSG_COMPLETED = 12

# How often the background watcher re-checks the log folder for new entries.
POLL_INTERVAL_SEC = 2.5

GameMode = Literal["pvp", "pve", "season"]
MODES: tuple[GameMode, ...] = ("pvp", "pve", "season")

# Common EFT install locations to try when the user hasn't set a path manually.
# The Steam path covers users who relocated/symlinked their install there
# (mentioned by an early user — EFT isn't officially on Steam).
COMMON_INSTALL_PATHS = [
    r"C:\Battlestate Games\EFT",
    r"C:\Battlestate Games\EscapeFromTarkov",
    r"C:\Program Files\Battlestate Games\EFT",
    r"C:\Program Files (x86)\Battlestate Games\EFT",
    r"C:\Program Files (x86)\Steam\steamapps\common\Escape from Tarkov",
    r"D:\Battlestate Games\EFT",
    r"D:\Games\Escape from Tarkov",
    r"E:\Battlestate Games\EFT",
    r"E:\Games\Escape from Tarkov",
    # F:/G: added after multiple users with secondary game drives reported
    # "EFT 설치 경로 못 찾음" despite valid installs — registry lookup
    # often misses these because BSG launcher only writes its own install
    # path, not relocated copies.
    r"F:\Battlestate Games\EFT",
    r"F:\Games\Escape from Tarkov",
    r"G:\Battlestate Games\EFT",
    r"G:\Games\Escape from Tarkov",
]


def _state_dir() -> Path:
    """Where we cache our discovered quest state — outside the game install
    so we never write into BSG's directory tree."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    else:
        base = Path.home() / ".local" / "share"
    d = base / "TarkovPriceOverlay"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _int0(v) -> int:
    """깨진 ts(글자·None·목록)는 0 — 퀘스트 상태 파일 읽기가 예외로 엔진 시작을 막지 않게."""
    try:
        return int(v or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _state_file() -> Path:
    return _state_dir() / "quest_state.json"


# Folder name pattern: `log_2025.12.02_19-46-45_1.0.0.2.42157`
# EFT does NOT zero-pad single-digit hours/minutes/seconds, so a 2 AM session
# shows up as `log_2025.12.02_2-46-45_...` not `02-46-45`. Allow 1-2 digits
# for the time components — using {2} dropped roughly a third of all folders
# in a long-running player's history.
_LOG_FOLDER_RE = re.compile(r"^log_(\d{4})\.(\d{2})\.(\d{2})_(\d{1,2})-(\d{1,2})-(\d{1,2})")


# Subfolder layouts we know about, in priority order.
# Live EFT writes directly to <install>/Logs/. SPT-AKI and a few custom
# launchers nest it under <install>/build/Logs/. Empty tuple means "the
# install root IS the logs root" — kept as a last-ditch fallback for users
# who pointed at the Logs folder itself instead of the EFT install root.
_LOGS_SUBPATHS: tuple[tuple[str, ...], ...] = (
    ("Logs",),
    ("build", "Logs"),
    (),
)


def _resolve_logs_root(install_path: str) -> Optional[Path]:
    """Find the actual `log_*` folder container under `install_path`.
    Returns the Logs directory if any known layout has at least one
    `log_YYYY.MM.DD_*` folder inside it, else None.

    We require at least one matching child folder rather than just the
    directory existing — a stray empty `Logs` next to the install root
    shouldn't shadow the real logs further down.
    """
    if not install_path:
        return None
    base = Path(install_path)
    for parts in _LOGS_SUBPATHS:
        candidate = base.joinpath(*parts) if parts else base
        if not candidate.is_dir():
            continue
        try:
            for entry in candidate.iterdir():
                if entry.is_dir() and _LOG_FOLDER_RE.match(entry.name):
                    return candidate
        except OSError:
            continue
    return None


def _registry_install_path() -> Optional[str]:
    """Look for an explicit EFT install entry in the Windows registry.
    Returns a path to the install root (containing a Logs/ subtree) or None.

    Also checks the Steam Uninstall entry (DisplayName "Escape from Tarkov"),
    since the BSG-launcher key is often empty when the game was installed
    or relocated via Steam.
    """
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except ImportError:
        return None
    candidates = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Battlestate Games\EscapeFromTarkov"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Battlestate Games\EscapeFromTarkov"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Battlestate Games\EscapeFromTarkov"),
    ]
    for hive, subkey in candidates:
        try:
            with winreg.OpenKey(hive, subkey) as k:
                for value_name in ("InstallLocation", "Path", "InstallPath"):
                    try:
                        val, _ = winreg.QueryValueEx(k, value_name)
                        if val and Path(val).is_dir():
                            return str(val)
                    except FileNotFoundError:
                        continue
        except OSError:
            continue
    # Steam Uninstall registry — scan for a DisplayName matching EFT.
    uninstall_roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in uninstall_roots:
        try:
            with winreg.OpenKey(hive, subkey) as root:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, sub) as k:
                            try:
                                name, _ = winreg.QueryValueEx(k, "DisplayName")
                            except FileNotFoundError:
                                continue
                            if not isinstance(name, str) or "Escape from Tarkov" not in name or "Arena" in name:
                                continue
                            try:
                                loc, _ = winreg.QueryValueEx(k, "InstallLocation")
                            except FileNotFoundError:
                                continue
                            if loc and Path(loc).is_dir():
                                return str(loc)
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def detect_install_path() -> Optional[str]:
    """Try registry first, then common install dirs. Returns the install
    root that has a usable Logs subtree (any known layout), or None.

    Falls back to the registry hit even without logs so the UI can show
    "we found EFT here but no logs yet" rather than "we found nothing".
    """
    candidate = _registry_install_path()
    if candidate and _resolve_logs_root(candidate) is not None:
        return candidate
    for path in COMMON_INSTALL_PATHS:
        if _resolve_logs_root(path) is not None:
            return path
    return candidate


def is_valid_install_path(path: str) -> bool:
    """A path is usable if any known layout (Logs/, build/Logs/, or the
    path itself) has at least one log_* folder inside."""
    return _resolve_logs_root(path) is not None


def _folder_sort_key(folder: Path) -> tuple:
    """Sort folders chronologically by parsed timestamp from their name.
    A `log_2026.05.11_2-46-45_...` folder predates `log_2026.05.11_10-26-14_...`
    even though string-sort would order them backwards (`'1' < '2'` lexically
    when compared char-by-char ignoring length)."""
    m = _LOG_FOLDER_RE.match(folder.name)
    if not m:
        return (0, 0, 0, 0, 0, 0, folder.name)
    return tuple(int(g) for g in m.groups())


def _list_log_folders(install_path: str) -> list[Path]:
    """All `log_YYYY.MM.DD_HH-MM-SS*` folders, sorted chronologically (oldest
    first). Chronological order means later events naturally overwrite earlier
    ones in the status dict — no special-case logic needed."""
    logs_root = _resolve_logs_root(install_path)
    if logs_root is None:
        return []
    # 지도 폴링(/radar, 0.4초마다)이 매번 불러 폴더 348개를 하나씩 is_dir(stat)로 확인 → 한 번 8ms, 대기 중 사이드카 CPU 의
    # 절반. 목록은 새 레이드 폴더가 생길 때만 바뀌므로 Logs 폴더 수정 시각이 같으면 직전 목록을 쓴다. scandir 는 윈도우에서
    # 목록과 함께 폴더 여부가 와서 추가 stat 이 없다.
    try:
        mtime = logs_root.stat().st_mtime_ns
    except OSError:
        return []
    key = str(logs_root)
    hit = _log_folders_cache.get(key)
    if hit and hit[0] == mtime:
        return list(hit[1])
    with os.scandir(logs_root) as it:
        folders = [Path(e.path) for e in it if _LOG_FOLDER_RE.match(e.name) and e.is_dir()]
    folders.sort(key=_folder_sort_key)
    _log_folders_cache[key] = (mtime, folders)
    return list(folders)


_log_folders_cache: dict[str, tuple[int, list[Path]]] = {}


def _push_notification_files(folder: Path) -> list[Path]:
    """Push-notifications log files inside a single session folder."""
    return sorted(folder.glob("*push-notifications*.log"))


# How many bytes to read from application/backend logs when sniffing the mode.
# The "Session mode: Pve/Pvp" line lands around byte 18000-25000, and the
# backend /client/game/start request is in the first few KB. 64 KB is enough
# headroom for both without slurping the full multi-MB log.
_MODE_SNIFF_BYTES = 64 * 1024

# Capture ANY mode word, not just Pve|Pvp. EFT 1.1.0 (2026-07 seasonal system)
# introduces an opt-in seasonal realm with its own fresh-start character — if
# those sessions self-report a NEW mode label, silently defaulting them to
# "pvp" would pollute the user's permanent-PVP quest state with seasonal
# events. Unknown labels are classified "unknown" and their quest events are
# ignored. (2026-08-18: 시즌은 "season" 모드로 정식 지원 — 실로그 확정 라벨은
# PvpSeason. 문자클래스는 미래의 구두점 포함 라벨 대비 [^\s|]+ 로 완화 —
# EFT 로그는 파이프(|) 구분이라 안전. TarkovMonitor a0c5e82와 동일 조치.)
_RE_SESSION_MODE = re.compile(r"Session mode:\s*([^\s|]+)", re.IGNORECASE)
_RE_BACKEND_HOST = re.compile(r"https://gw-([a-z0-9_-]+)\.escapefromtarkov\.com/client/game/start", re.IGNORECASE)

# What scanning classifies a session folder as. "unknown" = a mode label we
# don't recognize (likely a new game mode) — quest events from those folders
# are skipped rather than guessed into the wrong bucket. "mixed" = one folder
# self-reported two DIFFERENT modes (재시작 없이 표준↔시즌 캐릭터 전환 시 실관측
# 보고) — 어느 버킷인지 단정할 수 없어 unknown처럼 통째로 스킵한다.
SessionMode = Literal["pvp", "pve", "season", "unknown", "mixed", "pending"]

# 막 시작된 세션 폴더에 모드 신호가 아직 없을 때 판정을 미루는 시간.
# 게임은 폴더를 실행 즉시 만들지만 "Session mode: X" 줄은 로그인 뒤 12~20초에
# 쓴다. 트래커는 2.5초마다
# 훑으므로 그 틈에 폴더를 먼저 보고 "신호 없음 → pvp"로 캐시하면 그 세션의
# 퀘스트 이벤트가 전부 PVP 버킷으로 들어간다. 로그인 대기열이
# 길어도 넉넉하도록 30분. 이보다 오래됐는데도 신호가 없으면 PVE 이전 시절 로그로
# 보고 기존처럼 pvp로 확정한다.
_MODE_PENDING_GRACE_SEC = 30 * 60


def _classify_mode_word(word: str) -> SessionMode:
    # backend 게이트웨이는 번호가 붙기도 한다(gw-pve-02·gw-pve-04·gw-pvp-01). 번호를 떼지 않으면 'pve-02' 가
    # unknown 이라 그 주소로 간 프레스티지 확정(prestige/obtain)을 버려, 프레스티지 전 퀘스트가 카드·지도에 계속 남는다.
    w = re.sub(r"-\d+$", "", word.lower())
    if w == "pve":
        return "pve"
    if w in ("pvp", "regular"):
        return "pvp"
    # 시즌 래더 (EFT 1.1+). 실로그 확정값은 "PvpSeason"(application 로그),
    # "pvp-season"은 backend 게이트웨이 호스트 슬러그(Signal 2 폴백).
    # "seasonal"/"szn"은 TarkovMonitor가 방어적으로 수용하는 별칭(실관측
    # 0건) — 무해하여 동승. docs/SEASON_PHASE2.md 참조.
    if w in ("pvpseason", "pvp-season", "seasonal", "szn"):
        return "season"
    # 새 시즌에 'PvpSeason2'·'pvp-season-2' 처럼 이름표가 바뀌면 그 세션을 통째로 건너뛰어 시즌 퀘스트 연동이
    # 아무 표시 없이 멈춘다. 'season' 이 들어가면 시즌으로 — 단 'pve' 와 같이 있으면
    # (PvE 시즌 같은 새 모드일 수 있음) 단정하지 않는다. 모르는 이름표는 기억해 두고 상태 응답·계측(umw)으로 알린다.
    if "season" in w and "pve" not in w:
        return "season"
    if len(_UNKNOWN_MODE_WORDS) < 8:
        _UNKNOWN_MODE_WORDS.add(re.sub(r"[^A-Za-z0-9_-]", "", word)[:24])
    return "unknown"


# 판정하지 못한 모드 이름표(원문, 최대 8개) — get_status 의 unknown_mode_words 로. 새 모드·새 시즌 이름을 당일 알기 위해.
_UNKNOWN_MODE_WORDS: set[str] = set()


def detect_session_mode(folder: Path) -> SessionMode:
    """Inspect a single session folder and return 'pve', 'pvp', or 'unknown'.

    Falls back to 'pvp' only when NO mode signal is found at all — that's the
    pre-PVE historical default and matches the "regular" game_mode value the
    frontend has been sending since before PVE existed. A signal that IS found
    but isn't a known label returns 'unknown' (new game mode — don't guess).

    트래커 스캔은 이 함수 대신 `_detect_mode_signal`을 써서 "신호 없음"을
    구분한다(막 시작된 세션을 pvp로 오판해 캐시하지 않도록).
    """
    return _detect_mode_signal(folder) or "pvp"


def _folder_age_sec(folder: Path) -> float:
    """세션 폴더가 만들어진 뒤 지난 시간(초). 폴더 이름의 로컬 시각을 쓰고,
    이름을 못 읽으면 폴더 생성 시각으로 대신한다."""
    m = _LOG_FOLDER_RE.match(folder.name)
    if m:
        y, mo, d, h, mi, s = (int(g) for g in m.groups())
        try:
            return time.time() - time.mktime((y, mo, d, h, mi, s, 0, 0, -1))
        except (OverflowError, ValueError):
            pass
    try:
        return time.time() - folder.stat().st_ctime
    except OSError:
        return float("inf")


def _detect_mode_signal(folder: Path) -> Optional[SessionMode]:
    """detect_session_mode의 본체. 모드 신호가 하나도 없으면 None."""
    # Signal 1: application_*.log "Session mode: X" line. Strongest signal
    # because it's the game's own self-reported mode rather than inference from
    # network traffic. If present, it's authoritative — including for labels
    # we don't recognize.
    for app_log in folder.glob("*application_*.log"):
        try:
            with app_log.open("rb") as f:
                chunk = f.read(_MODE_SNIFF_BYTES).decode("utf-8", errors="replace")
        except OSError:
            continue
        words = _RE_SESSION_MODE.findall(chunk)
        if words:
            # 재시작 없이 캐릭터를 전환하면 한 폴더에 모드 라인이 여러 개
            # 남는다는 실관측 보고(단일 소스)가 있다. 첫 라인 하나로 폴더를
            # 확정하면 반대쪽 버킷이 오염되므로, 서로 다른 모드가 섞이면
            # "mixed"로 분류해 통째로 스킵한다(64KB 스니프 창 한정의 최소
            # 방어 — get_status의 mixed_mode_folders로 노출).
            classified = {_classify_mode_word(w) for w in words}
            if len(classified) > 1:
                return "mixed"
            return classified.pop()
        break  # only one application log per folder

    # Signal 2: backend_*.log /client/game/start request host. The first
    # /client/menu/locale request hits gw-pvp even on PVE (menu service is
    # shared), so we specifically look for /client/game/start which is mode-
    # specific.
    for backend_log in folder.glob("*backend_*.log"):
        try:
            with backend_log.open("rb") as f:
                chunk = f.read(_MODE_SNIFF_BYTES).decode("utf-8", errors="replace")
        except OSError:
            continue
        m = _RE_BACKEND_HOST.search(chunk)
        if m:
            return _classify_mode_word(m.group(1))
        break

    return None


# 한 세션에서 캐릭터를 바꾸면(PVE ↔ 시즌 ↔ PVP, 게임 재시작 없이) application 로그에
# "Session mode" 줄이 여러 번, 시각과 함께 남는다(한 폴더에
# Pve→PvpSeason→Regular→PvpSeason→Pve). 이런 폴더를 통째로 건너뛰면 그 세션의
# 퀘스트가 전부 사라진다 → 각 이벤트를 그 시각에 유효했던 모드로 나눠 넣는다.
_RE_MODE_LINE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:\.\d+)?\|[^\r\n]*?Session mode:\s*([^\s|]+)",
    re.MULTILINE,
)
_MODE_LOG_MAX_BYTES = 8 * 1024 * 1024
# 프레스티지 확정 요청(gw-pve.../client/prestige/obtain).
# 응답 줄의 시각이 "진행도가 초기화된 순간"이다.
_RE_PRESTIGE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:\.\d+)?\|[^\r\n]*?<--- Response HTTPS"
    r"[^\r\n]*?https://gw-([a-z0-9_-]+)\.escapefromtarkov\.com/client/prestige/obtain",
    re.MULTILINE,
)
# 이만큼 지난 폴더는 끝난 세션으로 보고 로그 크기 재확인을 생략한다(폴링 비용 절감).
_FINISHED_FOLDER_SEC = 12 * 3600


def _log_line_ts(stamp: str) -> Optional[int]:
    """EFT 로그 줄머리의 로컬 시각 "YYYY-MM-DD HH:MM:SS" → epoch 초."""
    try:
        return int(time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S")))
    except (ValueError, OverflowError):
        return None


def _mode_segments(folder: Path) -> Optional[list[tuple[int, SessionMode]]]:
    """세션 폴더의 모드 타임라인 [(시작 epoch, 모드)] (시간순, 연속 중복 제거).
    시각이 붙은 모드 줄이 없으면 기존 단일 판정(_detect_mode_signal)을 0초 구간
    하나로 돌려주고, 그것도 없으면 None(신호 없음)."""
    for app_log in folder.glob("*application_*.log"):
        try:
            with app_log.open("rb") as f:
                text = f.read(_MODE_LOG_MAX_BYTES).decode("utf-8", errors="replace")
        except OSError:
            break
        segs: list[tuple[int, SessionMode]] = []
        for m in _RE_MODE_LINE.finditer(text):
            ts = _log_line_ts(m.group(1))
            if ts is None:
                continue
            mode = _classify_mode_word(m.group(2))
            if segs and segs[-1][1] == mode:
                continue
            segs.append((ts, mode))
        if segs:
            return segs
        break
    sig = _detect_mode_signal(folder)
    if sig is None:
        return None
    return [(0, sig)]


def _mode_at(segs: list[tuple[int, SessionMode]], ts: int) -> SessionMode:
    """이벤트 시각에 유효했던 모드. 첫 모드 줄보다 이른 이벤트는 첫 구간으로."""
    mode = segs[0][1]
    for start, m in segs:
        if start <= ts:
            mode = m
        else:
            break
    return mode


def _consumable_end(chunk: bytes, finished: bool = False) -> int:
    """알림 로그 조각에서 이번에 소비해도 되는 바이트 수.
    블록 밖(깊이 0)의 줄 끝이나 바깥 블록이 닫힌 '}' 까지만 넘기고, 덜 쓰인 블록은 그 '{' 앞에 남긴다.
    - 마지막 '}' 까지 넘기면 ① '}' 없는 꼬리 줄(Ping·WebSocket 취소 등)을 2.5초마다 옛 로그 수백 개에서 다시 열게 되고(쉴 때도 엔진이
      CPU 를 많이 쓴다) ② 퀘스트 알림은 "message": {…} 가 겹친 블록이라 반쯤 쓰인 때 읽으면 안쪽 '}' 까지 넘겨 그 알림을 놓친다.
    - 바이트로 센다('{' '}' '"' '\\' '\\n' 은 UTF-8 여러 바이트 글자 안에 나오지 않는다). 글자 따옴표는 블록 안에서만 본다.
    - finished(12시간 지난 세션 — 더 자라지 않음)면 닫히지 않은 블록까지 전부 넘긴다."""
    if finished:
        return len(chunk)
    depth = 0
    in_str = False
    esc = False
    end = 0
    for i, b in enumerate(chunk):
        if depth:
            if in_str:
                if esc:
                    esc = False
                elif b == 0x5C:  # \
                    esc = True
                elif b == 0x22:  # "
                    in_str = False
            elif b == 0x22:
                in_str = True
            elif b == 0x7B:  # {
                depth += 1
            elif b == 0x7D:  # }
                depth -= 1
                if depth == 0:
                    end = i + 1
        elif b == 0x7B:
            depth = 1
        elif b == 0x0A:
            end = i + 1
    return end


# A push-notifications log is a sequence of JSON objects pretty-printed with
# braces on their own lines. We track brace depth to find complete blocks.
def _iter_json_blocks(text: str):
    """Yield each top-level JSON object found in `text`. Tolerates the
    multi-line pretty format EFT writes."""
    depth = 0
    start = -1
    in_string = False
    escape = False
    for i, ch in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    yield text[start : i + 1]
                    start = -1


_HEX24_RE = re.compile(r"^[0-9a-f]{24}$")


def _parse_quest_event(block: str) -> Optional[dict]:
    """Return {quest_id, status, timestamp} for a single JSON block if it
    represents a quest event, else None."""
    try:
        obj = json.loads(block)
    except json.JSONDecodeError:
        return None
    if obj.get("type") != "new_message":
        return None
    msg = obj.get("message")
    if not isinstance(msg, dict):
        return None
    msg_type = msg.get("type")
    if msg_type not in (MSG_STARTED, MSG_FAILED, MSG_COMPLETED):
        return None
    template_id = msg.get("templateId")
    if not isinstance(template_id, str) or not template_id:
        return None
    quest_id = template_id.split(" ", 1)[0]
    status = {
        MSG_STARTED: "started",
        MSG_FAILED: "failed",
        MSG_COMPLETED: "completed",
    }[msg_type]
    out = {"quest_id": quest_id, "status": status, "ts": msg.get("dt", 0)}
    # 알림의 uid = 퀘스트를 준 상인 id(메카닉 5a7c2eca…·펜스 579dc571…). tarkov.dev 에 없는 새 퀘스트를
    # 상인별로 짝지으려고 기록에 같이 남긴다(/quests/unknown). 24자리 16진수일 때만.
    uid = msg.get("uid")
    if isinstance(uid, str) and _HEX24_RE.match(uid):
        out["trader"] = uid
    return out


def _normalize_request_mode(mode: Optional[str]) -> GameMode:
    """Map the frontend's `game_mode` values to our internal mode labels.
    Frontend uses 'regular' for live PVP; 카탈로그 쪽 이름 "pvp-season"도
    트래커 내부명 "season"으로 흡수한다(이름 체계가 다른 유일한 지점).
    anything unrecognized defaults to PVP so old clients keep working."""
    if mode == "pve":
        return "pve"
    if mode in ("season", "pvp-season"):
        return "season"
    return "pvp"


class QuestTracker:
    """Watches EFT log folders and maintains the latest known quest status
    per quest ID, separately for PVP and PVE servers. Thread-safe accessors
    for the FastAPI request handlers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # mode -> quest_id -> {"status": "started"|"completed"|"failed", "ts": int}
        # The latest-by-`ts` event wins within a mode, so scan order doesn't matter.
        self._status: dict[GameMode, dict[str, dict]] = {m: {} for m in MODES}
        # mode -> epoch seconds; log events with ts BEFORE this are ignored.
        # 0 = no watermark (default). Set by the "wipe reset" — after an EFT
        # wipe/season reset the in-game progress is fresh but the old log
        # folders still hold pre-wipe completions, so a plain rescan would just
        # resurrect stale state. The watermark makes "start over from now"
        # actually stick while keeping the log-derived design.
        self._ignore_before: dict[GameMode, int] = {m: 0 for m in MODES}
        # Per-file read offset so each poll only reads the new tail bytes.
        self._file_offsets: dict[str, int] = {}
        # session_folder_path -> detected mode. Cached so we don't re-sniff
        # the log header on every poll; mode is fixed for the lifetime of a
        # session folder (game can't switch mid-raid). "unknown" folders are
        # cached too — their quest events are skipped (new-mode guard).
        self._folder_mode: dict[str, SessionMode] = {}
        # folder -> (application 로그 크기, 모드 타임라인). 크기가 바뀌면(진행 중
        # 세션에서 캐릭터 전환) 다시 읽는다.
        self._seg_cache: dict[str, tuple[int, list[tuple[int, SessionMode]]]] = {}
        # backend 로그 읽기 위치(프레스티지 감지용) — push 로그 오프셋과 별개.
        self._backend_offsets: dict[str, int] = {}
        # 끝난 세션(12시간 경과)이고 backend 로그를 끝까지 읽은 폴더 — 폴링마다 다시 안 본다.
        self._backend_done: set[str] = set()
        # 끝난 세션(12시간 경과)이고 알림 로그를 끝까지 읽은 폴더 — 폴링마다 glob·stat 을 다시 안 한다.
        # 읽은 위치(_file_offsets)를 비우는 곳에서 같이 비운다(처음부터 다시 읽어야 하므로).
        self._push_done: set[str] = set()
        # 모드별 마지막으로 감지한 프레스티지 시각(epoch). 0 = 없음.
        self._prestige: dict[GameMode, int] = {m: 0 for m in MODES}
        # 모드별 마지막으로 감지한 초기화(와이프·새 시즌) 시각(epoch). 0 = 없음. '완료 → 다시 시작'이 몰려 오면 감지.
        self._reset_detected: dict[GameMode, int] = {m: 0 for m in MODES}
        # 감지 후보: 모드 → {퀘스트 id: (완료였다가 다시 시작된 시각, 그 로그 폴더 시작 시각)}
        self._restart_hits: dict[GameMode, dict[str, tuple[int, int]]] = {m: {} for m in MODES}  # (재시작 시각, 그 세션 폴더 시작 시각)
        # User-configurable; falls back to auto-detect.
        self._install_path: Optional[str] = None
        # Background poll thread.
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._enabled = True
        self._last_scan_count = 0  # how many quest events we have on file
        self._load_state()

    # ---------- state persistence ----------

    def _load_state(self) -> None:
        # 잘못된 UTF-8(한글 게임 경로 저장 중 꺼짐)·최상위가 dict 가 아님·ts 가 글자여도 여기서 예외를 내지 않는다 —
        # 예외가 lifespan 의 get_tracker() 로 올라가면 엔진이 시작 못 하고(uvicorn 종료 3) 파일을
        # 지울 때까지 조회 불가가 된다. 어떤 내용이든 '빈 상태로 시작'하고 깨진 파일은 옆에 남긴다(다음 저장이 덮기 전에).
        path = _state_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))  # 메모장 저장의 BOM 도 받음
        except FileNotFoundError:
            return
        except Exception as e:  # noqa: BLE001 — 깨진 파일은 무엇이든 시작을 막으면 안 된다
            self._keep_corrupt(path, e)
            return
        if not isinstance(data, dict):
            self._keep_corrupt(path, TypeError(f"top-level {type(data).__name__}"))
            return
        try:
            self._load_state_data(data)
        except Exception as e:  # noqa: BLE001
            self._keep_corrupt(path, e)
            with self._lock:
                self._status = {m: {} for m in MODES}

    @staticmethod
    def _keep_corrupt(path: Path, e: BaseException) -> None:
        print(f"[quest] WARN: state file unreadable ({type(e).__name__}) — starting empty, kept a copy")
        try:
            os.replace(path, path.with_name(f"quest_state.corrupt-{int(time.time())}.json"))
        except OSError:
            pass

    def _load_state_data(self, data: dict) -> None:
        # Two on-disk shapes are accepted:
        #   New:  {"status_by_mode": {"pvp": {...}, "pve": {...}}, ...}
        #   Old:  {"status": {qid: "completed" | {status, ts}}, ...}
        # The old shape predates PVE support and stored a single global dict.
        # We migrate by copying it into BOTH modes — the user's existing
        # progress is treated as applying to whichever server they're on next.
        # Worst case they reset one of the two modes from the UI.
        normalized: dict[GameMode, dict[str, dict]] = {m: {} for m in MODES}
        new_shape = data.get("status_by_mode")
        if isinstance(new_shape, dict):
            for mode in MODES:
                raw = new_shape.get(mode, {})
                if not isinstance(raw, dict):
                    continue
                for qid, val in raw.items():
                    if isinstance(val, dict):
                        normalized[mode][qid] = {
                            "status": val.get("status") if isinstance(val.get("status"), str) else "started",
                            "ts": _int0(val.get("ts")),
                        }
                        if isinstance(val.get("tr"), str) and _HEX24_RE.match(val["tr"]):
                            normalized[mode][qid]["tr"] = val["tr"]
                    elif isinstance(val, str):
                        normalized[mode][qid] = {"status": val, "ts": 0}
        else:
            legacy = data.get("status", {})
            if not isinstance(legacy, dict):
                legacy = {}
            for qid, val in legacy.items():
                if isinstance(val, dict):
                    entry = {
                        "status": val.get("status") if isinstance(val.get("status"), str) else "started",
                        "ts": _int0(val.get("ts")),
                    }
                elif isinstance(val, str):
                    entry = {"status": val, "ts": 0}
                else:
                    continue
                # 레거시 상태는 시즌 도입 전 데이터라 pvp/pve에만 복사한다.
                for mode in ("pvp", "pve"):
                    normalized[mode][qid] = dict(entry)
            if legacy:
                print(
                    f"[quest] migrated {len(legacy)} legacy quests to both "
                    f"PVP+PVE modes (next save will use new shape)"
                )
        ignore_before: dict[GameMode, int] = {m: 0 for m in MODES}
        raw_ignore = data.get("ignore_before")
        if isinstance(raw_ignore, dict):
            for mode in MODES:
                try:
                    ignore_before[mode] = max(0, int(raw_ignore.get(mode, 0)))
                except (TypeError, ValueError):
                    pass
        prestige: dict[GameMode, int] = {m: 0 for m in MODES}
        raw_prestige = data.get("prestige_by_mode")
        if isinstance(raw_prestige, dict):
            for mode in MODES:
                try:
                    prestige[mode] = max(0, int(raw_prestige.get(mode, 0)))
                except (TypeError, ValueError):
                    pass
        reset_det: dict[GameMode, int] = {m: 0 for m in MODES}
        raw_reset = data.get("reset_by_mode")
        if isinstance(raw_reset, dict):
            for mode in MODES:
                try:
                    reset_det[mode] = max(0, int(raw_reset.get(mode, 0)))
                except (TypeError, ValueError):
                    pass
        with self._lock:
            self._status = normalized
            self._ignore_before = ignore_before
            self._prestige = prestige
            self._reset_detected = reset_det
            self._install_path = data.get("install_path") if isinstance(data.get("install_path"), str) and data.get("install_path") else None
            self._enabled = bool(data.get("enabled", True))
        print(
            f"[quest] loaded state: pvp={len(self._status['pvp'])}, "
            f"pve={len(self._status['pve'])}, "
            f"season={len(self._status['season'])} "
            f"(install_path={self._install_path}, enabled={self._enabled})"
        )

    def _save_state(self) -> None:
        with self._lock:
            payload = {
                "status_by_mode": {m: dict(self._status[m]) for m in MODES},
                "ignore_before": dict(self._ignore_before),
                "prestige_by_mode": dict(self._prestige),
                "reset_by_mode": dict(self._reset_detected),
                "install_path": self._install_path,
                "enabled": self._enabled,
            }
        try:
            # 같은 폴더 임시 파일 → os.replace(쓰다 꺼져도 반쯤 잘린 파일이 남지 않게)
            path = _state_file()
            tmp = path.with_name(path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except OSError as e:
            print(f"[quest] WARN: failed to save state - {e}")

    # ---------- public API ----------

    def _count(self, mode: GameMode) -> dict:
        counts = {"started": 0, "completed": 0, "failed": 0}
        for entry in self._status[mode].values():
            s = entry.get("status") if isinstance(entry, dict) else entry
            if s in counts:
                counts[s] += 1
        return counts

    def get_status(self) -> dict:
        with self._lock:
            counts_by_mode = {m: self._count(m) for m in MODES}
            ignore_before = dict(self._ignore_before)
            prestige_by_mode = dict(self._prestige)
            reset_by_mode = dict(self._reset_detected)
            unknown_folders = sum(
                1 for v in self._folder_mode.values() if v == "unknown"
            )
            mixed_folders = sum(
                1 for v in self._folder_mode.values() if v == "mixed"
            )
            user_path = self._install_path
            enabled = self._enabled
        auto_path = detect_install_path()
        # The path actually used by scanning is user-set if present, else
        # auto-detected. The frontend shows this so users see a clear
        # "syncing from X" or "couldn't find EFT install".
        effective = user_path or auto_path
        # Legacy aggregate counts — frontend code that reads
        # completed_count/started_count without picking a mode falls back to
        # PVP (the historical default before PVE existed). New frontend
        # should use counts_by_mode to show mode-specific numbers. Using
        # sum() here would double-count migrated legacy quests; using
        # union-of-IDs would be more accurate but obscures the per-server
        # split that's the whole point of this change.
        agg = counts_by_mode["pvp"]
        return {
            "enabled": enabled,
            "install_path": user_path,  # user override (None if auto)
            "auto_detected_path": auto_path,
            "effective_path": effective,
            "effective_path_valid": is_valid_install_path(effective or ""),
            "quest_count": agg["started"] + agg["completed"] + agg["failed"],
            "completed_count": agg["completed"],
            "started_count": agg["started"],
            "failed_count": agg["failed"],
            "counts_by_mode": counts_by_mode,
            # epoch seconds per mode; >0 means a wipe reset is active and log
            # events before that moment are ignored. UI can show "새 시즌 기준".
            "ignore_before_by_mode": ignore_before,
            # 모드별 마지막 프레스티지 감지 시각(epoch, 0=없음). 감지되면 그 모드의
            # 퀘스트 기록을 그 시각부터 새로 센다(자동 와이프 리셋).
            "prestige_by_mode": prestige_by_mode,
            # 모드별 마지막으로 감지한 초기화(와이프·새 시즌, '완료 → 다시 시작' 몰림) 시각(epoch, 0=없음) — 화면이 손 달성 표시를 정리.
            "reset_by_mode": reset_by_mode,
            # Session folders whose game mode we couldn't classify (likely a
            # new mode after a game update). >0 = time to add mode support.
            "unknown_mode_folders": unknown_folders,
            "unknown_mode_words": sorted(w for w in _UNKNOWN_MODE_WORDS if w)[:4],
            # 한 세션 폴더에서 서로 다른 모드 라인이 발견된 수(혼합 세션).
            # >0이면 재시작 없는 캐릭터 전환이 실재한다는 뜻 — 해당 세션의
            # 퀘스트 이벤트는 안전하게 버려진다.
            "mixed_mode_folders": mixed_folders,
        }

    def is_enabled(self) -> bool:
        """Thread-safe read of the enabled flag. Cheaper than get_status()
        (which probes the registry + filesystem on every call) so it's
        usable on the /lookup hot path."""
        with self._lock:
            return self._enabled

    def quest_status_for(self, quest_id: str, game_mode: Optional[str] = None) -> Optional[str]:
        """Return 'started' | 'completed' | 'failed' | None for a quest ID
        in the given game mode (default: 'pvp' / regular).

        Returns None when the tracker is disabled, even if we have cached
        state — disable should hide the overlay entirely so the user gets
        the un-filtered view back.
        """
        if not quest_id:
            return None
        mode = _normalize_request_mode(game_mode)
        with self._lock:
            if not self._enabled:
                return None
            entry = self._status[mode].get(quest_id)
            if not entry:
                return None
            return entry.get("status") if isinstance(entry, dict) else entry

    def all_entries(self) -> dict[str, dict[str, dict]]:
        """모드별 {퀘스트 id: {status, ts, tr?}} 복사본 — /quests/unknown(자료에 없는 퀘스트) 용."""
        with self._lock:
            return {m: {q: dict(e) for q, e in self._status[m].items() if isinstance(e, dict)} for m in MODES}

    def all_status(self, game_mode: Optional[str] = None) -> dict[str, str]:
        mode = _normalize_request_mode(game_mode)
        with self._lock:
            return {
                qid: (entry.get("status") if isinstance(entry, dict) else entry)
                for qid, entry in self._status[mode].items()
            }

    def set_install_path(self, path: str) -> dict:
        """User-set install path. Empty string clears it (back to auto-detect)."""
        normalized = path.strip()
        with self._lock:
            self._install_path = normalized or None
            # Clearing the path means we should rescan everything fresh next tick.
            self._file_offsets.clear()
            self._push_done.clear()
            self._folder_mode.clear()
        self._save_state()
        # Trigger an immediate scan with the new path.
        self.scan_once()
        return self.get_status()

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            was = self._enabled
            self._enabled = bool(enabled)
        self._save_state()
        # Re-enabling kicks off an immediate scan so the user doesn't have
        # to wait for the next poll interval to see fresh data.
        if enabled and not was:
            self.scan_once()

    def reset(self, game_mode: Optional[str] = None, from_now: bool = False) -> None:
        """Wipe known quest state and re-scan from scratch.

        If `game_mode` is given ('pvp' or 'pve'), only that mode is cleared
        and the file-offset cache is preserved (other mode's offsets still
        valid). If omitted, both modes are wiped and we rescan everything.

        `from_now=True` is the WIPE RESET: it also sets an ignore-watermark
        at the current time, so pre-existing log events won't repopulate the
        cleared state. Use after an EFT wipe/season reset, when the in-game
        progress is fresh but old logs still hold last season's completions.
        A plain reset (`from_now=False`) CLEARS the watermark again and
        re-derives everything from the full log history — that doubles as the
        undo for an accidental wipe reset.
        """
        target_modes: tuple[GameMode, ...] = (
            MODES if game_mode is None else (_normalize_request_mode(game_mode),)
        )
        watermark = int(time.time()) if from_now else 0
        if from_now:
            self._backup_pre_wipe()
        with self._lock:
            for m in target_modes:
                self._status[m].clear()
                self._ignore_before[m] = watermark
            # Rescan from byte 0 either way. For a wipe reset the watermark
            # (not the offset cache) is what keeps old events out; for a plain
            # reset the full re-read is the whole point. Offsets are shared
            # across modes, so single-mode resets re-read the other mode's
            # files too — idempotent (same ts wins), just a little I/O.
            self._file_offsets.clear()
            self._push_done.clear()
            self._folder_mode.clear()
            # 프레스티지도 다시 찾게 한다 — 일반 리셋(되돌리기) 뒤에도 실제 프레스티지
            # 이전 기록은 진행도가 아니므로 그 시각부터 다시 센다. 와이프 리셋은
            # 기준선이 '지금'이라 그보다 이른 프레스티지는 영향이 없다.
            self._backend_offsets.clear()
            self._backend_done.clear()
        self._save_state()
        self.scan_once()

    def _backup_pre_wipe(self) -> None:
        # One-deep safety net before the destructive path. A plain reset
        # re-derives state from logs, but entries whose log folders have
        # since been deleted (launcher cleanups) are NOT recoverable that
        # way — observed live: 3 of 379 completed quests lost on a
        # wipe→plain-reset round trip. Keep the pre-wipe snapshot so that
        # worst case is a manual file restore, not permanent loss.
        try:
            src = _state_file()
            if src.exists():
                (_state_dir() / "quest_state.pre-wipe.json").write_bytes(
                    src.read_bytes()
                )
        except OSError as e:
            print(f"[quest] WARN: pre-wipe backup failed - {e}")

    def _apply_detected_prestige(self, folders: list[Path]) -> None:
        """backend 로그의 새 줄에서 프레스티지 확정(prestige/obtain)을 찾아, 그
        모드의 퀘스트 기록을 그 시각부터 새로 센다(자동 와이프 리셋).
        기준선보다 이른 프레스티지(이미 반영했거나, 사용자가 그 뒤에 와이프 리셋을
        누른 경우)는 무시한다."""
        found: dict[GameMode, int] = {}
        for folder in folders:
            fkey = str(folder)
            if fkey in self._backend_done:
                continue
            finished = _folder_age_sec(folder) > _FINISHED_FOLDER_SEC
            all_read = True
            for bl in folder.glob("*backend_*.log"):
                key = str(bl)
                try:
                    size = bl.stat().st_size
                except OSError:
                    all_read = False
                    continue
                offset = self._backend_offsets.get(key, 0)
                if offset > size:
                    offset = 0
                if offset == size:
                    continue
                try:
                    with bl.open("rb") as f:
                        f.seek(offset)
                        chunk = f.read()
                except OSError:
                    all_read = False
                    continue
                cut = chunk.rfind(b"\n")
                if cut < 0:
                    all_read = False
                    continue  # 줄이 아직 덜 써졌다 — 다음 폴링에서
                self._backend_offsets[key] = offset + cut + 1
                if offset + cut + 1 < size:
                    all_read = False
                text = chunk[: cut + 1].decode("utf-8", errors="replace")
                for m in _RE_PRESTIGE.finditer(text):
                    mode = _classify_mode_word(m.group(2))
                    ts = _log_line_ts(m.group(1))
                    if mode in MODES and ts:
                        found[mode] = max(found.get(mode, 0), ts)
            if finished and all_read:
                self._backend_done.add(fkey)
        for mode, ts in found.items():
            with self._lock:
                self._prestige[mode] = max(self._prestige.get(mode, 0), ts)
                apply = ts > self._ignore_before[mode]
            if not apply:
                continue
            self._backup_pre_wipe()
            with self._lock:
                self._status[mode].clear()
                self._ignore_before[mode] = ts
                # 이어지는 이벤트 패스가 모든 알림 로그를 처음부터 다시 읽어
                # 프레스티지 이후 이벤트만 채운다(다른 모드는 같은 값으로 재기록).
                self._file_offsets.clear()
                self._push_done.clear()
            print(
                f"[quest] prestige detected ({mode}) at "
                f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))} "
                f"- {mode} progress restarts from that moment"
            )
            self._save_state()

    def _apply_season_start(self, now: Optional[float] = None) -> bool:
        """이미 지난 가장 새 시즌 개막 시각(SEASON_STARTS)을 시즌 모드 기준선으로 삼는다 — 지난 시즌에 받았거나 끝낸 퀘스트가
        새 시즌 카드·지도에 남지 않게. 아래 자동 감지는 완료했던 퀘스트 3개가 다시 시작돼야 돌아서, 그 전까지와
        지난 시즌에 조금만 한 사람에게는 기록이 남는다. 먼저 백업하고, 이미 반영했거나 사용자가 되돌린 것은 다시 안 한다."""
        now = time.time() if now is None else now
        past = [s for s in SEASON_STARTS if s <= now]
        if not past:
            return False
        ts = max(past)
        with self._lock:
            apply = ts > self._ignore_before["season"] and ts > self._reset_detected["season"]
        if not apply:
            return False
        self._backup_pre_wipe()
        with self._lock:
            self._status["season"].clear()
            self._ignore_before["season"] = ts
            self._reset_detected["season"] = ts
            self._file_offsets.clear()
            self._push_done.clear()
        print(f"[quest] new season - season progress restarts from {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))}")
        self._save_state()
        return True

    def _apply_detected_restart(self) -> bool:
        """같은 모드에서 '완료였던 퀘스트가 다시 시작됨'이 RESTART_WINDOW_SEC 안에 RESTART_MIN_QUESTS 개 이상이면
        초기화(와이프·새 시즌·프로필 초기화)로 보고 그 모드 기록을 그 무렵부터 새로 센다(프레스티지 자동 처리와 같은 방식, 먼저 백업).
        프레스티지는 backend 로그에 확정 줄이 있지만 와이프·새 시즌 캐릭터는 그런 줄이 없다 — 감지하지 않으면 사용자가 '퀘스트 진행 새로 시작'을
        눌러야 한다(안 누르면 지난 시즌 완료·진행 중 퀘스트가 카드·지도에 남음). 한두 개는 로그 모드 판정
        잡음일 수 있어 3개부터. 기준선 = 가장 이른 재시작이 나온 게임 세션(로그 폴더) 시작과 재시작 RESTART_SLACK_SEC 전 중 이른 쪽 — 새 캐릭터가 첫 재시작 전에 받은 새
        퀘스트도 살린다(재시작 첫 줄이 실제 초기화보다 20분 넘게 늦을 수 있다). 폴더 시각을 모르면 재시작 RESTART_SLACK_SEC 전."""
        applied = False
        for mode in MODES:
            with self._lock:
                hits = sorted(self._restart_hits[mode].values())
            if len(hits) < RESTART_MIN_QUESTS:
                continue
            start = None
            for i in range(len(hits) - RESTART_MIN_QUESTS + 1):
                if hits[i + RESTART_MIN_QUESTS - 1][0] - hits[i][0] <= RESTART_WINDOW_SEC:
                    start = hits[i]
                    break
            if start is None:
                continue
            first_ts, folder_start = start
            ts = min(folder_start, first_ts - RESTART_SLACK_SEC) if 0 < folder_start <= first_ts else first_ts - RESTART_SLACK_SEC
            with self._lock:
                # 이미 감지했던 것과 같거나 이른 초기화는 다시 안 함 — 사용자가 수동 동기화(기준선 0)로 되돌리면 그대로 둔다
                apply = ts > self._ignore_before[mode] and ts > self._reset_detected[mode]
                self._restart_hits[mode].clear()
            if not apply:
                continue
            self._backup_pre_wipe()
            with self._lock:
                self._status[mode].clear()
                self._ignore_before[mode] = ts
                self._reset_detected[mode] = ts
                self._file_offsets.clear()
                self._push_done.clear()
            print(
                f"[quest] reset detected ({mode}) at "
                f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))} "
                f"- {len(hits)} completed quests restarted; {mode} progress restarts from that moment"
            )
            self._save_state()
            applied = True
        return applied

    # ---------- scanning ----------

    def _effective_install_path(self) -> Optional[str]:
        with self._lock:
            return self._install_path or detect_install_path()

    def _segments_for(self, folder: Path) -> Optional[list[tuple[int, SessionMode]]]:
        """폴더의 모드 타임라인. None = 판정 보류(막 시작된 세션에 신호 없음 —
        이 폴더는 이번 폴링에서 건너뛰고 오프셋도 그대로 둔다)."""
        key = str(folder)
        cached = self._seg_cache.get(key)
        if cached is not None and _folder_age_sec(folder) > _FINISHED_FOLDER_SEC:
            return cached[1]  # 끝난 세션 — 로그가 더 자라지 않는다
        app = next(folder.glob("*application_*.log"), None)
        try:
            size = app.stat().st_size if app else -1
        except OSError:
            size = -1
        if cached is not None and cached[0] == size:
            return cached[1]
        segs = _mode_segments(folder)
        if segs is None:
            # 신호 없음. 막 시작된 세션이면 모드 줄이 아직 안 써졌을 뿐이므로
            # 캐시하지 않는다 — 신호가 생긴 다음 폴링에서 처음부터 올바른 버킷에
            # 읽힌다. (_MODE_PENDING_GRACE_SEC 참고)
            if _folder_age_sec(folder) < _MODE_PENDING_GRACE_SEC:
                return None
            segs = [(0, "pvp")]  # 오래된 무신호 폴더 = PVE 이전 시절 로그(역사적 기본값)
        self._seg_cache[key] = (size, segs)
        modes = {m for _, m in segs}
        self._folder_mode[key] = segs[0][1] if len(modes) == 1 else "mixed"
        return segs

    def scan_once(self) -> int:
        """Read any new bytes from log files and update status. Returns the
        number of new quest events processed this scan."""
        if not self._enabled:
            return 0
        install = self._effective_install_path()
        if not install or not is_valid_install_path(install):
            return 0
        new_events = 0
        folders = _list_log_folders(install)
        self._apply_season_start()  # 새 시즌 기준선 — 이어지는 이벤트 패스가 이 기준선으로 다시 읽는다
        # 프레스티지를 먼저 반영해야 이어지는 이벤트 패스가 새 기준선으로 읽는다.
        self._apply_detected_prestige(folders)
        for folder in folders:
            fkey = str(folder)
            if fkey in self._push_done:
                continue
            segs = self._segments_for(folder)
            if segs is None:
                continue
            if all(m not in MODES for _, m in segs):
                # 미인식 라벨만 있는 폴더 — 어느 버킷인지 단정하면 영구 진행도가
                # 오염되므로 스킵하고 get_status 카운터로 노출만 한다.
                continue
            finished = _folder_age_sec(folder) > _FINISHED_FOLDER_SEC
            all_read = True
            for log_file in _push_notification_files(folder):
                key = str(log_file)
                try:
                    size = log_file.stat().st_size
                except OSError:
                    all_read = False
                    continue
                offset = self._file_offsets.get(key, 0)
                # File rotated/truncated → restart from 0.
                if offset > size:
                    offset = 0
                if offset == size:
                    continue
                try:
                    with log_file.open("rb") as f:
                        f.seek(offset)
                        chunk = f.read()
                except OSError:
                    all_read = False
                    continue
                # Don't half-parse a record that's still being written — _consumable_end(블록 밖 줄 끝·바깥 블록 끝까지,
                # 바이트 기준). 글자→다시 인코딩한 길이로 세면 깨진 바이트가 있을 때 위치가 어긋난다.
                # 블록 해석은 {…} 만 보므로 앞 머리 줄은 필요 없다(_iter_json_blocks).
                end = _consumable_end(chunk, finished)
                if end <= 0:
                    # No complete object or line in this chunk — wait for more.
                    all_read = False
                    continue
                self._file_offsets[key] = offset + end
                if offset + end < size:
                    all_read = False
                # Decode tolerantly — game logs are UTF-8 but we don't want a
                # stray byte to wipe out our progress.
                consumable = chunk[:end].decode("utf-8", errors="replace")
                for block in _iter_json_blocks(consumable):
                    event = _parse_quest_event(block)
                    if not event:
                        continue
                    qid = event["quest_id"]
                    new_status = event["status"]
                    new_ts = int(event.get("ts") or 0)
                    # 이벤트 시각에 유효했던 캐릭터(모드)로 넣는다 — 한 세션에서
                    # PVE↔시즌을 오가도 각자 버킷으로 간다. 미인식 구간은 버림.
                    mode = _mode_at(segs, new_ts)
                    if mode not in MODES:
                        continue
                    with self._lock:
                        # Wipe-reset watermark: events from before the user's
                        # declared fresh-start moment are pre-wipe history and
                        # must not resurrect stale progress.
                        if new_ts < self._ignore_before[mode]:
                            continue
                        prev = self._status[mode].get(qid)
                        prev_ts = (
                            prev.get("ts", 0) if isinstance(prev, dict) else 0
                        )
                        # Latest event wins by timestamp. Equal-or-greater so
                        # ts=0 (legacy entries) gets overwritten by any real
                        # event, and ties (same-second events) prefer the
                        # later-read one in scan order.
                        # 완료였던 퀘스트가 더 늦게 '시작'으로 오면 초기화(와이프·새 시즌·프로필 초기화) 신호 —
                        # 보통 플레이에선 완료 퀘스트가 다시 시작되지 않는다(실패 → 재시작은 별개). 몰려 오면 _apply_detected_restart.
                        if (isinstance(prev, dict) and prev.get("status") == "completed"
                                and new_status == "started" and new_ts > prev_ts):
                            hits = self._restart_hits[mode]
                            if qid not in hits or new_ts < hits[qid][0]:
                                age = _folder_age_sec(folder)
                                hits[qid] = (new_ts, int(time.time() - age) if age != float("inf") else 0)
                        if prev is None or new_ts >= prev_ts:
                            self._status[mode][qid] = {
                                "status": new_status,
                                "ts": new_ts,
                            }
                            tr = event.get("trader") or (prev.get("tr") if isinstance(prev, dict) else None)
                            if tr:
                                self._status[mode][qid]["tr"] = tr
                            new_events += 1
            if finished and all_read:
                self._push_done.add(fkey)
        if self._apply_detected_restart():
            return new_events  # 기록을 비우고 읽은 위치를 되돌렸다 — 다음 폴링이 기준선부터 다시 읽는다
        if new_events:
            self._save_state()
            self._last_scan_count += new_events
            print(
                f"[quest] +{new_events} events "
                f"(pvp={len(self._status['pvp'])}, pve={len(self._status['pve'])})"
            )
        return new_events

    def _watch_loop(self) -> None:
        # Initial scan picks up everything that exists when the app starts.
        try:
            self.scan_once()
        except Exception as e:
            print(f"[quest] initial scan failed: {e!r}")
        while not self._stop_event.is_set():
            self._stop_event.wait(POLL_INTERVAL_SEC)
            if self._stop_event.is_set():
                break
            try:
                self.scan_once()
            except Exception as e:
                # Never let a bad log file kill the watcher.
                print(f"[quest] scan error: {e!r}")

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._watch_loop, name="quest-tracker", daemon=True
        )
        self._thread.start()
        print(
            f"[quest] watcher started (install={self._effective_install_path()}, "
            f"poll={POLL_INTERVAL_SEC}s)"
        )

    def stop(self) -> None:
        self._stop_event.set()


# Process-wide singleton — FastAPI handlers and the /lookup enrichment all
# read from the same instance.
_tracker: Optional[QuestTracker] = None


def get_tracker() -> QuestTracker:
    global _tracker
    if _tracker is None:
        _tracker = QuestTracker()
    return _tracker
