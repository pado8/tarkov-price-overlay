import sys

# Frozen exe on Korean Windows inherits a cp949 stdout/stderr. Any print()
# whose text contains a non-cp949 character (em-dash in a log literal, some
# item names) then raises UnicodeEncodeError *inside the request handler* and
# 500s the lookup — a real production bug we hit. Force utf-8 with
# replacement so logging can never crash a request again.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass  # very old runtimes / detached streams: keep going

DPI_STATUS = "not-windows"
if sys.platform == "win32":
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        DPI_STATUS = "per-monitor-aware (shcore.SetProcessDpiAwareness=2)"
    except (AttributeError, OSError) as e1:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            DPI_STATUS = "system-aware (user32.SetProcessDPIAware) - fallback"
        except Exception as e2:
            DPI_STATUS = f"FAILED: {e1!r} / {e2!r}"

print(f"[startup] DPI awareness: {DPI_STATUS}")

# 시세 엔진은 게임보다 먼저 CPU 를 잡을 이유가 없다(게임 중 프레임 드랍 방지) → 우선순위 '보통 이하'.
# 게임이 쉬는 코어에서 돌고, 게임이 바쁜 순간엔 OCR 이 조금 늦어진다.
import os as _os  # (아래 'import os' 보다 먼저 실행되는 시작부라 따로 가져온다)

if sys.platform == "win32" and _os.environ.get("TPO_NORMAL_PRIORITY") != "1":
    try:
        import ctypes as _ct
        import ctypes.wintypes as _wt

        _k32 = _ct.WinDLL("kernel32", use_last_error=True)
        _k32.GetCurrentProcess.restype = _wt.HANDLE  # 64비트 핸들 — 기본 int(32비트)로 넘기면 핸들이 깨져 조용히 실패한다
        _k32.SetPriorityClass.argtypes = (_wt.HANDLE, _wt.DWORD)
        _k32.SetPriorityClass.restype = _wt.BOOL
        _ok = _k32.SetPriorityClass(_k32.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS
        print(f"[startup] process priority: {'below normal' if _ok else f'unchanged (err {_ct.get_last_error()})'}")
    except Exception as _e:  # noqa: BLE001
        print(f"[startup] priority change failed: {_e!r}")

import json
from fileio import atomic_write_text  # 원자적 쓰기
import os
import re
import time
import threading
from contextlib import asynccontextmanager

import mss
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from capture import capture_region
from ocr import (
    _get_reader,
    is_price_or_status_line,
    recognize_text_fragments,
    strip_price_tail,
    unwrap_nospace_item,
)
from quest_tracker import _normalize_request_mode, get_tracker
import gunsmith
import raid_count
import guide_index
import item_usage  # 거래 불가 아이템 쓰임새 표
import faction  # PMC 진영(BEAR/USEC) — 진영 전용 퀘스트 표·추정
from tarkov_api import catalog_age as _catalog_age
from tarkov_api import market_age as _market_age
from radar import get_service as get_radar
from tarkov_api import (
    get_item_price,
    get_station_list,
    has_price_cache,
    start_background_refresher,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    print("[startup] warming up OCR reader (ko+en)...")
    _get_reader(("ko", "en"))  # loads models once so first /lookup is fast
    print("[startup] starting price-cache background refresher...")
    start_background_refresher()
    print("[startup] starting quest log watcher...")
    try:
        get_tracker().start()
    except Exception as e:  # noqa: BLE001 — 퀘스트 감시가 실패해도 조회 엔진은 떠야 한다(lifespan 실패 = 엔진 종료)
        print(f"[startup] WARN: quest watcher failed to start ({type(e).__name__}: {e}) — lookups still work")
    faction.warm()  # 진영 표를 뒤에서 미리(조회 경로는 받지 않음)
    gunsmith.start_background_refresh()  # 건스미스 부품 표(가이드 사이트 JSON) — 실패해도 조회엔 영향 없음
    guide_index.start_background_refresh()  # 카드 '가이드에서 보기' 대상(가이드 item-pages.json)
    import donor_check

    threading.Thread(target=_clean_updater_temp, daemon=True, name="updater-temp-clean").start()
    donor_check.start_background(_ident)  # 후원 확인 — 후원 창을 연 설치·승인 받은 설치는 주기적으로, 그 밖엔 앱 버전마다 한 번
    print("[startup] warmup complete")
    yield


# 자동 문서(/docs·/redoc·/openapi.json)는 끈다 — /docs 는 외부 CDN 스크립트를 이 서버 출처에서 실행한다.
app = FastAPI(title="Tarkov Price Overlay Core", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

# Only the app's own webview may read responses. The sidecar binds to
# 127.0.0.1, but *any* web page the user has open in a browser can still POST
# to http://127.0.0.1:8765 — with the old allow_origins=["*"], such a page
# could fire /lookup at arbitrary coordinates and READ BACK the OCR'd contents
# of the user's screen (ACAO:* makes the response cross-origin-readable).
# Restricting to the Tauri webview origin makes /lookup (a JSON POST, always
# preflighted) un-sendable from a foreign origin. Windows Tauri 2 serves the
# app from http://tauri.localhost; `npm run dev` serves from localhost:1420.
# Only the vite dev port (tauri.conf.json devUrl) is allowed, not any localhost port, so another
# local web server's page cannot read engine responses. `tauri dev` runs the bundled engine too, so keep 1420 here.
# 1420 은 개발 실행에서만 — 출시판(PyInstaller 엔진 + 릴리즈 앱)에서도 받으면 이 PC 의 1420 포트에 뜬 다른
# 웹 서버(다른 Tauri·Vite 프로젝트의 기본 포트) 페이지가 앱과 같은 권한(/lookup 화면 OCR 읽기·/quests/reset …)을 얻는다.
# `tauri dev`(Rust 디버그 빌드)는 엔진에 TPO_APP_DEV=1 을 넘긴다(lib.rs spawn_sidecar).
_APP_DEV = (not getattr(sys, "frozen", False)) or os.environ.get("TPO_APP_DEV") == "1"
_ALLOWED_ORIGIN_RE = (r"^(https?://tauri\.localhost|http://localhost:1420|tauri://localhost)$" if _APP_DEV
                      else r"^(https?://tauri\.localhost|tauri://localhost)$")
_allowed_origin = re.compile(_ALLOWED_ORIGIN_RE)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_ALLOWED_ORIGIN_RE,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 가이드 사이트 연동(/progress 한 경로만) ─────────────────────────────────────
# tarkov.aquapado.com 가이드가 같은 PC의 오버레이에서 퀘스트 진행도를 읽어 "깬 퀘스트·필요 없어진 아이템"을
# 자동으로 걸러 준다. 전역 CORS를 넓히면 /lookup(화면 OCR 결과)까지 사이트가 읽을 수 있게 되므로, 아래 미들웨어가
# /progress 경로의 GET·OPTIONS 에만 사이트 출처 헤더를 붙인다(브라우저 로컬 네트워크 접근 프리플라이트 포함).
# 사용자 데이터는 받는 쪽(사이트 JS)이 브라우저 안에서만 쓰고 어디에도 보내지 않는다.
# http://localhost:8099 — 구글 로그인 로컬 시험은 localhost 에서만 된다(데이터 백업 사이트 시험)
# 로컬 시험 출처(8099)는 출시판(PyInstaller 로 묶은 엔진)에서는 받지 않는다 — 소스로 띄운 엔진이거나
# 환경 변수 TARKOV_SITE_DEV=1 일 때만(데이터 백업 사이트 로컬 시험)
_SITE_DEV = (not getattr(sys, "frozen", False)) or os.environ.get("TARKOV_SITE_DEV") == "1"
_SITE_ORIGIN_RE = re.compile(r"^(https://tarkov\.aquapado\.com|http://127\.0\.0\.1:8099|http://localhost:8099)$" if _SITE_DEV
                             else r"^https://tarkov\.aquapado\.com$")

# 사이트 연동 횟수(하루 요약 syh 찾음·syc 진행 읽음·syw 보냄): 운영 가이드 사이트 출처 요청만 메모리에서 센다
# (로컬 시험 출처·앱 자신·거절된 요청은 안 셈). 앱이 지도 상태(/radar)·조회(/lookup) 응답으로 받아 가면 0 으로 돌린다 — 새 호출 없음.
_SITE_COUNT_ORIGIN = "https://tarkov.aquapado.com"
_site_counts: dict[str, int] = {}
_site_counts_lock = threading.Lock()


def _count_site(request: Request | None, key: str) -> None:
    if request is not None and request.headers.get("origin") == _SITE_COUNT_ORIGIN:
        with _site_counts_lock:
            _site_counts[key] = _site_counts.get(key, 0) + 1


def _take_site_counts(request: Request | None) -> dict[str, int] | None:
    """앱 웹뷰의 요청(앱 출처)에만 넘기고 비운다. 사이트·남의 출처·Origin 없는 호출에는 주지 않는다. 직접 호출(request 없음)은 안 건드림.
    Origin 없는 호출(같은 PC 의 다른 프로그램)이 비우지 못하게 한다 — 앱 웹뷰는 다른 출처(127.0.0.1)로 부르므로
    늘 Origin 을 싣는다."""
    if request is None:
        return None
    origin = request.headers.get("origin")
    if not origin or _SITE_ORIGIN_RE.match(origin) or not _allowed_origin.match(origin):
        return None
    with _site_counts_lock:
        if not _site_counts:
            return None
        out = dict(_site_counts)
        _site_counts.clear()
    return out


class _ProgressCORS:
    """CORSMiddleware 바깥에서 /progress 의 프리플라이트를 가로채고 응답에 출처 헤더를 더한다."""

    def __init__(self, app):  # noqa: D107
        self.app = app

    async def __call__(self, scope, receive, send):
        # /progress(읽기) + /progress/promo(프로모 코드 '등록함' 체크 저장) + /progress/story + /health
        # /health 포함: 사이트 스토리 페이지가 GET /health 의 features 로 연동 가능 여부를 보는데, 출처 헤더가
        # 안 붙으면 브라우저가 응답을 막는다(CORS MissingAllowOriginHeader) → 사이트가 '앱 없음'으로 본다.
        path = scope.get("path")
        if scope.get("type") != "http" or path not in ("/progress", "/progress/promo", "/progress/story", "/health",
                                                            "/backup/export", "/backup/import", "/backup/import/status", "/site/id"):
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers") or []}
        origin = headers.get("origin", "")
        allowed = bool(_SITE_ORIGIN_RE.match(origin))
        if not allowed and (path == "/health" or _allowed_origin.match(origin)):
            # 사이트가 아닌 출처는 원래 처리(CORSMiddleware) 그대로. 앱 웹뷰 출처(tauri.localhost)도 —
            # 앱이 보내는 JSON POST(/progress/story 지도 '다시 보이기', /progress/promo 백업 복원)의 프리플라이트가
            # 여기서 403 으로 막히면 조용히 실패한다
            return await self.app(scope, receive, send)
        cors = [
            (b"access-control-allow-origin", origin.encode()),
            (b"access-control-allow-methods", b"GET, POST, OPTIONS"),
            (b"access-control-allow-headers", b"*"),
            (b"access-control-allow-private-network", b"true"),
            (b"access-control-max-age", b"600"),
            (b"vary", b"Origin"),
        ]
        if scope.get("method") == "OPTIONS":
            status = 204 if allowed or not origin else 403
            await send({"type": "http.response.start", "status": status, "headers": cors if allowed else []})
            await send({"type": "http.response.body", "body": b""})
            return

        async def send_with_cors(message):
            if message["type"] == "http.response.start" and allowed:
                # localhost:8099 는 앱 출처 규칙(CORSMiddleware)에도 맞아 안쪽에서 이미 출처 헤더가 붙는다 → 두 번 보내면
                # 브라우저가 응답을 막는다(MultipleAllowOriginValues). 안쪽 access-control-* 를 지우고 이쪽 것만 붙인다.
                inner = [(k, v) for k, v in (message.get("headers") or []) if not k.lower().startswith(b"access-control-")]
                message = {**message, "headers": inner + cors}
            await send(message)

        return await self.app(scope, receive, send_with_cors)


app.add_middleware(_ProgressCORS)


class _LocalHostOnly:
    """Host 가 이 PC 주소가 아닌 요청은 받지 않는다(DNS 리바인딩 방어).

    서버는 127.0.0.1 에만 열려 있지만, 브라우저가 연 남의 도메인이 127.0.0.1 로 다시 풀리면 그 페이지의 요청은
    '같은 출처'가 되어 CORS 가 걸리지 않는다 — 그러면 /lookup 의 화면 글자 인식 결과까지 읽힌다. 그런 요청은 Host 에
    그 도메인이 그대로 실려 오므로 여기서 걸러진다. 앱 웹뷰·가이드 사이트·우리 시험은 모두 127.0.0.1:8765 로 부른다.
    Host 가 아예 없는 호출(시험용 직접 호출)은 브라우저가 만들 수 없으므로 그대로 둔다."""

    _OK = ("127.0.0.1", "localhost", "[::1]")

    def __init__(self, app):  # noqa: D107
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            host = ""
            for k, v in scope.get("headers") or []:
                if k == b"host":
                    host = v.decode("latin-1").strip().lower()
                    break
            name = host.rsplit(":", 1)[0] if host and not host.endswith("]") else host
            if host and name not in self._OK:
                await send({"type": "http.response.start", "status": 400,
                            "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                await send({"type": "http.response.body", "body": b"bad host"})
                return
        return await self.app(scope, receive, send)


app.add_middleware(_LocalHostOnly)


class _SafeParams:
    """주소의 lang·game_lang·game_mode 가 문서 캐시 파일 이름(radar._doc_file 등)에 들어간다 —
    형식이 다르면(역슬래시·'..' 같은 경로 글자) 받지 않는다. 언어 = 영문 소문자 2자(+ '-xx'), 모드 = 영문 소문자·숫자·'-' 20자."""

    _RULES = {"lang": re.compile(r"^[a-z]{2}(-[a-z]{2})?$"), "game_lang": re.compile(r"^[a-z]{2}(-[a-z]{2})?$"),
              "glang": re.compile(r"^[a-z]{2}$"), "game_mode": re.compile(r"^[a-z][a-z0-9-]{0,19}$")}

    def __init__(self, app):  # noqa: D107
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("query_string"):
            from urllib.parse import parse_qsl

            for k, v in parse_qsl(scope["query_string"].decode("latin-1"), keep_blank_values=True):
                rule = self._RULES.get(k)
                if rule is not None and v and not rule.match(v):
                    await send({"type": "http.response.start", "status": 400,
                                "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                    await send({"type": "http.response.body", "body": b"bad " + k.encode()})
                    return
        return await self.app(scope, receive, send)


app.add_middleware(_SafeParams)


class _BodyCap:
    """본문이 있는 POST 는 출처 검사(의존성)보다 본문 읽기가 먼저라, 남의 웹페이지가 아주 큰 본문을 보내면 거절하기 전에
    메모리에 다 올린다. 이 엔진이 받는 가장 큰 본문은 백업(200KB)이라 1MB 를 넘으면 읽지 않고 413."""

    LIMIT = 1024 * 1024

    def __init__(self, app):  # noqa: D107
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)

        async def too_large():
            await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
            await send({"type": "http.response.body", "body": b"too large"})

        cl = dict(scope.get("headers") or []).get(b"content-length")
        if cl and cl.isdigit() and int(cl) > self.LIMIT:
            return await too_large()
        seen = 0

        async def capped():
            nonlocal seen
            m = await receive()
            if m.get("type") == "http.request":
                seen += len(m.get("body") or b"")
                if seen > self.LIMIT:  # 길이를 안 밝힌(chunked) 큰 본문 — 끊긴 것으로 넘긴다
                    return {"type": "http.disconnect"}
            return m

        return await self.app(scope, capped, send)


app.add_middleware(_BodyCap)


def _reject_foreign_origin(request: Request) -> None:
    """CSRF guard for state-changing endpoints. CORS stops a foreign page from
    *reading* a response, but a *simple* POST (no custom headers, text/plain
    body) is sent without a preflight — so a malicious page the user has open
    could still wipe quest progress or repoint the EFT install path via
    /quests/*. Browsers always attach an Origin header to a cross-origin POST,
    so a present-but-foreign Origin is the CSRF tell. A missing Origin means a
    non-browser caller (our own E2E / curl) — allowed."""
    origin = request.headers.get("origin")
    if origin and not _allowed_origin.match(origin):
        raise HTTPException(status_code=403, detail="forbidden_origin")


class CaptureRequest(BaseModel):
    x: int
    y: int
    width: int
    height: int
    lang: str = "ko"  # "ko" | "en" | "ru"
    game_mode: str = "regular"  # "regular" (PVP) | "pve" | "pvp-season" (시즌 래더)
    # 켜면 게임 로그의 모드가 설정과 다를 때 그 모드 시세로 조회한다(응답 mode_followed_from 에 원래 설정)
    follow_live_mode: bool = False
    mirror_x: int | None = None  # alt capture x (mirrored side), tried if primary doesn't match
    cursor_x: int | None = None  # cursor pos, used to clamp capture to that monitor
    cursor_y: int | None = None
    # Ground-item capture region (small box under the crosshair shown when
    # hovering an item on the floor during a raid). Tried before primary so
    # raid pickups work without a separate hotkey. All four must be set to
    # enable; absolute coords like primary x/y.
    ground_x: int | None = None
    ground_y: int | None = None
    ground_width: int | None = None
    ground_height: int | None = None
    # If set, skip capture/OCR entirely and look this name up directly.
    # Used by "직접 입력" / 최근 검색 재조회.
    override_text: str | None = None
    # 자동 조회(F2 없이)가 보낸 조회 — 툴팁이 보일 때만 오므로 인벤토리 툴팁 상자(primary·mirror)만 읽고 넓은 상자·구제는 생략
    auto: bool = False
    # 기록 재조회: 이름이 지금 언어 목록에 없으면(게임 언어를 바꾼 뒤 예전 기록) 이 아이템 id 로 지금 언어 이름을 찾는다
    item_id: str | None = None
    # 조회 키를 게임 스크린샷 키와 공유 중인 누름 — 툴팁·바닥 이름표가 없으면 OCR 을 건너뛴다(레이드 중 스크린샷마다 프레임 드랍)
    shared: bool = False
    # User-trained OCR corrections. Keys are lowercased OCR text, values are
    # the canonical item name to query GraphQL with.
    corrections: dict[str, str] = {}
    # Monotonic per-press counter from the client (lookupSeqRef). The server
    # uses THIS — not a ticket it assigns after the variable cursor-query +
    # clamp work — to decide rapid-F2 supersession, so the decision reflects
    # true press order regardless of which worker thread runs first. None for
    # callers that don't send it (supersession is then disabled for them).
    client_seq: int | None = None


class TraderPrice(BaseModel):
    name: str
    price: int


class BarterRequiredItem(BaseModel):
    name: str
    short_name: str | None = None
    count: float = 1
    # 레프 GP코인처럼 판매가 환산 소수를 올림한 개수면 True (카드에 "×~N")
    approx: bool | None = None


class TaskUnlockRef(BaseModel):
    """Quest gate on a barter (tarkov.dev taskUnlock). `status` mirrors
    TaskRef.task_status semantics for the lookup's game_mode; status_by_mode
    carries both servers so the frontend can re-project on mode switch
    without a re-capture."""

    id: str
    name: str
    status: str | None = None  # "started" | "completed" | "failed" | None
    status_by_mode: dict[str, str | None] = Field(default_factory=dict)


class Barter(BaseModel):
    trader: str
    level: int = 1
    task_unlock: TaskUnlockRef | None = None
    items: list[BarterRequiredItem] = []


class TaskRef(BaseModel):
    id: str | None = None
    name: str
    slug: str | None = None  # 가이드 퀘스트 페이지 슬러그(normalizedName)
    trader: str = ""
    min_level: int = 0
    count: int | None = None  # how many of THIS item this task needs
    fir: bool = False  # whether the item must be Found in Raid
    # Whether this task is on the Kappa progression. Drives the loot-tier
    # badge — Kappa items get pushed up to at least A even when ₽/slot is low.
    kappa_required: bool = False
    # 이 아이템이 걸린 목표의 택일 후보 수(1 = 콕 집은 목표). 크면 '여러 개 중 아무거나' — 판매 판정이 보관 이유로 안 쓴다
    alternatives: int | None = None
    # Quest progress for this player, derived from EFT log files when
    # the quest tracker is enabled. None means "we don't know" (no log
    # data, tracker disabled, or quest never seen).
    # `task_status` is the value for the lookup's game_mode (back-compat
    # for older overlay builds). `task_status_by_mode` has both servers so
    # the new frontend can switch the display without re-capturing.
    task_status: str | None = None  # "started" | "completed" | "failed" | None
    task_status_by_mode: dict[str, str | None] = Field(default_factory=dict)
    # 진영 전용 퀘스트면 'BEAR'|'USEC'(같은 이름 두 판이 카드에 두 줄 나오지 않게 앱이 내 진영으로 거른다)
    faction: str | None = None


class HideoutCraft(BaseModel):
    station: str
    station_id: str = ""  # hideout station id — matches get_station_list ids
    level: int = 1
    duration_sec: int = 0
    task_unlock: TaskUnlockRef | None = None  # 퀘스트를 깨야 열리는 제작
    editions: list[str] | None = None  # 이 게임 에디션에서만 되는 제작
    items: list[BarterRequiredItem] = []


class HideoutCraftUsing(BaseModel):
    """이 아이템을 재료로 쓰는 은신처 제작."""
    station: str
    station_id: str = ""
    level: int = 1
    duration_sec: int = 0
    task_unlock: TaskUnlockRef | None = None  # 퀘스트를 깨야 열리는 제작
    editions: list[str] | None = None  # 이 게임 에디션에서만 되는 제작
    # 이 제작에 조회한 아이템이 몇 개 필요한지. 제작 소수(물 필터 0.66 = 내구도
    # 소모)는 실제 값이라 float 그대로.
    need_count: float | None = None
    rewards: list[BarterRequiredItem] = []


class GunsmithRef(BaseModel):
    """조회한 아이템이 건스미스 퀘스트에 쓰임 — kind=req(반드시 포함) | ex(위키 예시 조립) | weapon(이 무기를 조립하는 퀘스트). 데이터: gunsmith.py"""
    quest: str
    kind: str = "req"
    weapon: str | None = None


class HideoutNeed(BaseModel):
    station: str
    station_id: str = ""
    station_slug: str = ""  # 가이드 시설 페이지 슬러그(normalizedName). 옛 디스크 스냅샷엔 없을 수 있음
    level: int = 1
    count: int = 1  # how many of this item the upgrade requires
    fir: bool = False  # whether this upgrade requires the item Found-in-Raid


class BarterUsing(BaseModel):
    trader: str
    level: int = 1
    task_unlock: TaskUnlockRef | None = None
    rewards: list[BarterRequiredItem] = []
    # 이 교환에 조회한 아이템이 몇 개 필요한지. 이 칸이 모델에 없으면
    # tarkov_api가 계산한 값이 응답에서 조용히 버려진다.
    need_count: int | None = None
    need_approx: bool | None = None


class BuyOffer(BaseModel):
    name: str  # trader name
    price: int  # RUB
    min_level: int = 1
    task_unlock: TaskUnlockRef | None = None  # 퀘스트를 깨야 파는 물건


class LookupResponse(BaseModel):
    raw_text: str
    # F2 경로의 툴팁 대기 결과(present·waited_ok·waited_none·label·superseded·skip). 앱이 '끝까지 기다렸는데 성공'
    # (툴팁 판정이 놓쳐 0.6초 손해)을 하루 요약 twn 으로 센다 — 해상도별 판정 실패·응답 시간 상승 근거.
    tooltip_wait: str | None = None
    tip_seen: bool | None = None  # 판정이 꺼진 PC(off)에서 고정 대기 동안 툴팁을 봤는지
    tip_bg: int | None = None  # 읽었는데 판정이 놓친 툴팁의 바탕 밝기(0~255)
    # 통계: 응답 시간 단계별(ms) — w 툴팁 대기 · c 캡처 · o OCR · m 매칭 · a 읽은 상자 수. 앱이 하루 요약에 단계별 중앙값으로 싣는다
    timing: dict[str, int] | None = None
    # 통계: 조회 때 커서가 있는 모니터 크기 [가로, 세로](물리 픽셀). 앱이 저장된 캡처 상자가 이 모니터에 맞는지 하루 요약에
    # 센다(bxm·bxf) — 상자는 첫 실행 때 주 모니터 바탕화면 기준인데 게임은 다른 해상도·모니터일 수 있다
    mon: list[int] | None = None
    # 넓은 범위 툴팁 찾기 결과(상자가 전부 빗나간 조회에서만). found = 커서 근처 툴팁 패널 수, 찾아서 읽었으면 dx·dy·w·h =
    # 커서 기준 패널 위치(물리 픽셀). 앱이 하루 요약(scn·scp·sch)과 캡처 상자 자동 조정에 쓴다.
    # 실패했으면 blk(넓은 캡처가 새까맣다 = 전용 전체 화면 등으로 게임 화면을 못 찍음)·wm(앞 창이 모니터를 꽉 채우면 full, 아니면 win)도 담는다.
    scan: dict[str, int | str] | None = None
    item_id: str | None = None  # tarkov.dev catalog id (public); used for telemetry
    item_name: str | None
    short_name: str | None = None
    width: int | None = None  # inventory grid units (1, 2, ...)
    height: int | None = None
    weight: float | None = None  # kg
    icon: str | None = None  # gridImageLink (webp URL)
    wiki: str | None = None  # Fandom wiki page (card link button) — 가이드가 다루지 않는 아이템의 대체 링크
    is_key: bool = False  # 열쇠면 카드 버튼이 가이드 열쇠 페이지로
    slug: str | None = None  # tarkov.dev normalizedName — 카드 책 버튼이 가이드 열쇠 상세(/guide/key/<slug>/)로 바로 간다
    guide_page: str | None = None  # 'keys'|'items'|'usage' — 가이드 목록 페이지에 이 아이템 행이 있음(없으면 위키)
    # 거래 불가 아이템 쓰임새(data/item_usage.json 손글 표) — [{ko,en,ru,zh}], 앱이 화면 언어로 고른다
    usage: list[dict[str, str]] = []
    is_event: bool = False  # 이벤트 아이템(카드에 작은 '이벤트' 표시)
    # 모드별 추정 진영 {pvp, pve, season: 'BEAR'|'USEC'|None} — 진영 전용 퀘스트 기록으로(faction.detect)
    faction_by_mode: dict[str, str | None] = Field(default_factory=dict)
    no_flea: bool | None = None  # 플리 금지 아이템(시세 없음일 때 '거래 불가' vs '아직 시세 없음'), 옛 스냅샷은 None
    catalog_refreshing: bool = False  # 못 찾음 뒤 아이템 목록을 새로 받는 중 → '몇 초 뒤 다시 F2'
    game_updated_hours: int | None = None  # 게임이 새 버전으로 바뀐 지 몇 시간(48시간 안일 때만)
    # 지금 켜진 게임의 모드(regular·pve·pvp-season, 게임 로그) — 설정 모드와 다르면 카드가 '모드 바꿀까요' 안내. 모르면 None
    live_game_mode: str | None = None
    # 게임 로그 모드에 맞춰 설정과 다른 모드로 조회했으면 원래 설정 모드(앱이 설정을 바꾸고 한 줄 알림). 아니면 None
    mode_followed_from: str | None = None
    base_price: int | None = None  # 게임 내부 기준가 — 플리 수수료 계산(카드 '플리 실수령')
    flea_fee_rates: list[float] | None = None  # [Ti, Tr] 판매 수수료 계수(json.tarkov.dev fleaMarket), 모르면 None
    flea_price: int | None
    flea_low_24h: int | None = None
    flea_high_24h: int | None = None
    flea_last_low: int | None = None
    flea_eur: float | None = None  # 시즌 플리가 유로일 때 원래 유로 값(flea 는 루블 환산)
    flea_currency: str | None = None  # "EUR" = 그 모드 플리를 유로로 판정, "EUR?" = 유로인데 환율을 몰라 플리 값을 비움
    flea_last_offer_count: int | None = None
    flea_change_48h_pct: float | None = None
    trader_price: int | None
    sell_for: list[TraderPrice] = []  # all traders, sorted high to low (RUB)
    barters_for: list[Barter] = []  # ways to obtain this item via trader barter
    barters_using: list[BarterUsing] = []  # barters where this item is required
    buy_for: list[BuyOffer] = []  # trader cash offers (Flea excluded)
    used_in_tasks: list[TaskRef] = []  # quests that need this item
    crafts_for: list[HideoutCraft] = []  # hideout recipes producing this item
    crafts_using: list[HideoutCraftUsing] = []  # hideout recipes consuming this item
    needed_for_hideout: list[HideoutNeed] = []  # hideout upgrades that need this item
    gunsmith: list[GunsmithRef] = []  # 건스미스 퀘스트에 쓰이는 부품이면(필수/위키 예시) — 가이드 사이트 JSON 기준
    # 이 응답의 시세가 몇 초 전 카탈로그인지와 출처(json/graphql/disk). 디스크 복원·오래된 캐시면 카드가 "N시간 전 시세" 를 단다.
    price_age_sec: int | None = None
    price_source: str | None = None
    # 그 모드 시장 가격이 마지막으로 갱신된 뒤 지난 초(원본 updated 최댓값 기준, 모르면 None).
    # 받은 시각(price_age_sec)은 새로워도 시장이 멈췄을 수 있다 — 시즌 모드가 닫히면 시즌 시세가 그렇게 된다.
    market_age_sec: int | None = None
    flea_empty: bool = False  # 그 모드 목록에 플리 값이 하나도 없음(새 시즌 — 플리마켓이 아직 안 열림)
    # Caliber for ammo / weapons. Raw is the tarkov.dev id ("Caliber545x39");
    # display is the human-friendly form ("5.45x39"). Both None for non-
    # weapon, non-ammo items, which suppresses the ammo-matrix panel.
    caliber: str | None = None
    caliber_display: str | None = None
    # When the looked-up item is an ammo PACK, these identify the round
    # inside it so the matrix can highlight that row (id match first, name
    # as fallback). Both None for non-pack lookups.
    ammo_pack_round_id: str | None = None
    ammo_pack_round_name: str | None = None
    matched_from: str | None = None
    # Which capture attempt produced this response: "primary" / "mirror" /
    # "ground" / "wide" (zoom-out rescue), or None for override_text lookups.
    # The frontend prefixes its nomatch telemetry with "wide_" so the
    # dashboard can separate rescue-path reads from normal ones.
    attempt: str | None = None
    # 사이트 연동 횟수(syh·syc·syw) — 앱이 하루 요약에 더한다(_take_site_counts)
    site: dict[str, int] | None = None
    # 계측: 매칭 방식(c 정확·f 정규화·p 퍼지·k 앞부분, tarkov_api._cache_lookup) · 조회 때 시세 목록이 있었는지
    match_kind: str | None = None
    catalog_ready: bool | None = None


def _flea_empty_for(game_mode: str) -> bool:
    try:
        import tarkov_json_fallback

        return bool(tarkov_json_fallback.flea_empty(game_mode))
    except Exception:  # noqa: BLE001
        return False


def _flea_currency_for(game_mode: str) -> str | None:
    try:
        import tarkov_json_fallback

        c = tarkov_json_fallback.flea_currency(game_mode)
    except Exception:  # noqa: BLE001
        return None
    return None if not c else (c[0] if c[1] else c[0] + "?")


def _flea_fee_rates_for(game_mode: str) -> list[float] | None:
    try:
        import tarkov_json_fallback

        r = tarkov_json_fallback.flea_fee_rates(game_mode)
        return [r[0], r[1]] if r else None
    except Exception:  # noqa: BLE001 — 수수료는 덤 정보라 조회를 막지 않는다
        return None


def _build_response(
    raw_text: str,
    price: dict,
    game_mode: str = "regular",
    attempt: str | None = None,
    lang: str = "ko",
    catalog_refreshing: bool = False,
    game_updated_hours: int | None = None,
) -> LookupResponse:
    """Single source of truth that maps a get_item_price() dict into the
    Pydantic response. Both the F2-capture and override_text paths use it,
    so adding a field touches exactly one place going forward.

    `game_mode` is forwarded to the quest tracker so task_status reflects
    the user's current server (PVP/regular vs PVE) — quest progress is
    independent between the two."""
    # Snapshot the per-mode quest status dicts once per response. The naive
    # version called `quest_status_for(qid, mode)` three times per task
    # (current mode + pvp + pve), each acquiring the tracker lock — for an
    # item used in 30 tasks (e.g. wires), that's 90 lock acquisitions per
    # lookup. Two `all_status()` calls give us flat dicts we can index
    # without locking. When the tracker is disabled we skip the snapshot
    # entirely and serve empty dicts so the per-task .get() returns None
    # — preserves the legacy behavior where disable hides all sync data.
    tracker = get_tracker()
    if tracker.is_enabled():
        pvp_status = tracker.all_status("regular")
        pve_status = tracker.all_status("pve")
        # 시즌 래더 진행도 — quest_tracker가 "Session mode: PvpSeason" 세션을
        # season 버킷으로 따로 동기화한다. 카탈로그 모드명("pvp-season")과
        # 트래커 모드명("season")은 이름 체계가 다르며 변환은
        # _normalize_request_mode 한 곳이 흡수한다.
        season_status = tracker.all_status("season")
    else:
        pvp_status = {}
        pve_status = {}
        season_status = {}
    # 손으로 '진행 중' 표시한 퀘스트 — 로그에 아무 상태도 없을 때만 진행 중으로(완료·실패 기록이 있으면 로그가 이긴다)
    try:
        import manual_quests

        for m, stx in (("pvp", pvp_status), ("pve", pve_status), ("season", season_status)):
            for q in manual_quests.get(m):
                stx.setdefault(q, "started")
    except Exception:  # noqa: BLE001
        pass
    qf = faction.quest_factions()
    faction_by_mode = {"pvp": faction.detect(pvp_status, qf), "pve": faction.detect(pve_status, qf), "season": faction.detect(season_status, qf)}
    if game_mode == "pve":
        current_status = pve_status
    elif game_mode == "pvp-season":
        current_status = season_status
    else:
        current_status = pvp_status

    def _unlock_ref(b: dict) -> TaskUnlockRef | None:
        """Barter's or craft's quest gate + the player's progress on it. The quest id
        comes straight from tarkov.dev (no normalization) so it indexes the
        same status dicts used_in_tasks already uses."""
        tu = b.get("task_unlock")
        if not tu or not tu.get("id"):
            return None
        qid = tu["id"]
        return TaskUnlockRef(
            id=qid,
            name=tu.get("name") or "",
            status=current_status.get(qid),
            status_by_mode={
                "pvp": pvp_status.get(qid),
                "pve": pve_status.get(qid),
                "season": season_status.get(qid),
            },
        )

    usage = item_usage.usage_for(price.get("id"), poster=bool(price.get("poster")))
    return LookupResponse(
        raw_text=raw_text,
        item_id=price.get("id"),
        item_name=price.get("name"),
        short_name=price.get("short_name"),
        width=price.get("width"),
        height=price.get("height"),
        weight=price.get("weight"),
        # tarkov.dev 가 아직 그림을 안 만든 새 아이템은 unknown-item-*.jpg(거의 검은 칸)로 온다 → 보내지 않는다
        # (카드는 아이콘이 없으면 그림 칸을 안 그림 · 가이드 icon_url 과 같은 기준). 디스크 스냅샷 값도 여기서 걸러진다.
        icon=None if "unknown-item" in (price.get("icon") or "") else price.get("icon"),
        wiki=price.get("wiki"),
        is_key=bool(price.get("is_key")),
        slug=price.get("slug") or None,
        # 쓰임새 표에 있는 아이템은 가이드 색인(하루 캐시)을 기다리지 않고 /guide/untradeable/ 로 — 같은 표로 만드는 페이지라 행이 늘 있다
        guide_page=guide_index.page_for(price.get("id")) or ("usage" if item_usage.in_table(price.get("id")) else None),
        usage=usage[0],
        is_event=usage[1],
        faction_by_mode=faction_by_mode,
        no_flea=price.get("no_flea"),
        base_price=price.get("base_price"),
        flea_fee_rates=_flea_fee_rates_for(game_mode),
        catalog_refreshing=catalog_refreshing,
        game_updated_hours=game_updated_hours,
        live_game_mode=_live_game_mode(),
        flea_price=price.get("flea"),
        flea_low_24h=price.get("flea_low_24h"),
        flea_high_24h=price.get("flea_high_24h"),
        flea_last_low=price.get("flea_last_low"),
        flea_eur=price.get("flea_eur"),
        flea_currency=_flea_currency_for(game_mode) or ("EUR" if price.get("flea_eur") is not None else None),
        flea_last_offer_count=price.get("flea_last_offer_count"),
        flea_change_48h_pct=price.get("flea_change_48h_pct"),
        trader_price=price.get("trader"),
        sell_for=[
            TraderPrice(name=e["name"], price=e["price"])
            for e in price.get("sell_for", [])
        ],
        barters_for=[
            Barter(
                trader=b["trader"],
                level=b.get("level", 1),
                task_unlock=_unlock_ref(b),
                items=[
                    BarterRequiredItem(
                        name=it["name"],
                        short_name=it.get("short_name"),
                        count=it.get("count", 1),
                        approx=it.get("approx"),
                    )
                    for it in b.get("items", [])
                ],
            )
            for b in price.get("barters_for", [])
        ],
        barters_using=[
            BarterUsing(
                trader=u["trader"],
                level=u.get("level", 1),
                task_unlock=_unlock_ref(u),
                need_count=u.get("need_count"),
                need_approx=u.get("need_approx"),
                rewards=[
                    BarterRequiredItem(
                        name=it["name"],
                        short_name=it.get("short_name"),
                        count=it.get("count", 1),
                    )
                    for it in u.get("rewards", [])
                ],
            )
            for u in price.get("barters_using", [])
        ],
        buy_for=[
            BuyOffer(
                name=b["name"],
                price=b["price"],
                min_level=b.get("min_level", 1),
                task_unlock=_unlock_ref(b),
            )
            for b in price.get("buy_for", [])
        ],
        used_in_tasks=[
            TaskRef(
                id=t.get("id"),
                name=t["name"],
                slug=t.get("slug"),
                trader=t.get("trader", ""),
                min_level=t.get("min_level", 0),
                count=t.get("count"),
                fir=t.get("fir", False),
                kappa_required=t.get("kappa_required", False),
                alternatives=t.get("alternatives"),
                task_status=current_status.get(t.get("id") or ""),
                task_status_by_mode={
                    "pvp": pvp_status.get(t.get("id") or ""),
                    "pve": pve_status.get(t.get("id") or ""),
                    "season": season_status.get(t.get("id") or ""),
                },
                faction=qf.get(t.get("id") or ""),
            )
            for t in price.get("used_in_tasks", [])
        ],
        crafts_for=[
            HideoutCraft(
                station=c["station"],
                station_id=c.get("station_id", ""),
                level=c.get("level", 1),
                duration_sec=c.get("duration_sec", 0),
                task_unlock=_unlock_ref(c),
                editions=c.get("editions"),
                items=[
                    BarterRequiredItem(
                        name=it["name"],
                        short_name=it.get("short_name"),
                        count=it.get("count", 1),
                    )
                    for it in c.get("items", [])
                ],
            )
            for c in price.get("crafts_for", [])
        ],
        crafts_using=[
            HideoutCraftUsing(
                station=c["station"],
                station_id=c.get("station_id", ""),
                level=c.get("level", 1),
                duration_sec=c.get("duration_sec", 0),
                task_unlock=_unlock_ref(c),
                editions=c.get("editions"),
                need_count=c.get("need_count"),
                rewards=[
                    BarterRequiredItem(
                        name=it["name"],
                        short_name=it.get("short_name"),
                        count=it.get("count", 1),
                    )
                    for it in c.get("rewards", [])
                ],
            )
            for c in price.get("crafts_using", [])
        ],
        needed_for_hideout=[
            HideoutNeed(
                station=n["station"],
                station_id=n.get("station_id", ""),
                station_slug=n.get("station_slug", "") or "",
                level=n.get("level", 1),
                count=n.get("count", 1),
                fir=n.get("fir", False),
            )
            for n in price.get("needed_for_hideout", [])
        ],
        gunsmith=[GunsmithRef(**g) for g in (gunsmith.for_item(price.get("id"), lang) or (gunsmith.for_weapon(price.get("short_name"), lang, price.get("id")) if price.get("caliber") else []))],
        price_age_sec=_catalog_age(lang, game_mode)[0],
        price_source=_catalog_age(lang, game_mode)[1],
        market_age_sec=(lambda a: None if a is None else int(a))(_market_age(lang, game_mode)),
        flea_empty=_flea_empty_for(game_mode),
        caliber=price.get("caliber"),
        caliber_display=price.get("caliber_display"),
        ammo_pack_round_id=price.get("ammo_pack_round_id"),
        ammo_pack_round_name=price.get("ammo_pack_round_name"),
        matched_from=price.get("matched_from"),
        match_kind=price.get("match_kind"),
        attempt=attempt,
    )


# 공식 빌드 확인 표식 — 키는 앱(Rust)에만 있어 앱이 계산해 넘긴다(POST /app/ident, 시작 때·30분마다).
# 사이트 연동(/health 사이트 출처)·백업 내보내기·지도 자료 보내기에 붙인다. 지금 서버는 기록만 한다.
_app_ident: dict[str, str] = {}
_app_ident_lock = threading.Lock()


def _ident() -> dict[str, str]:
    with _app_ident_lock:
        return dict(_app_ident)


@app.get("/health")
def health(request: Request = None) -> dict:
    _count_site(request, "syh")
    # features: 가이드 사이트가 이 앱이 받을 수 있는 연동을 알아보는 목록(story_sync = POST /progress/story,
    # story_progress = GET /progress 의 story.started — 게임 로그로 추정한 진행 중 스토리 챕터)
    import story_site

    # story_sync(사이트 체크 → 앱 지도 숨김)는 스위치가 켜진 판에서만 알린다(공개 연동은 story_progress)
    # app = 고정 표식 — 가이드 사이트가 후보 포트(8765·18765·28765)에서 다른 프로그램(AnkiConnect 등)과 우리 엔진을 가른다
    out = {"status": "ok", "app": "tarkov-price-overlay", "features": (["story_sync"] if story_site.sync_on() else []) + ["story_progress"]}
    origin = request.headers.get("origin") if request is not None else None
    if origin and _SITE_ORIGIN_RE.match(origin):
        # 사이트 연동 확인용(사이트가 서버 /v1/verify 에 묻는다) — 사이트 출처에만
        idn = _ident()
        out.update({"iid": idn.get("iid", ""), "ver": idn.get("ver", ""), "bp": idn.get("bp", "")})
        # 후원 확인: 확인 서버가 이 PC 를 승인해 서명 이용권을 줬을 때만 noads + pass. 사이트는 pass 를 확인 서버에 다시 물어
        # 광고를 끈다(noads 표시만으로는 안 꺼짐). 사이트 출처에만 싣는다
        import donor_check

        # 사이트가 이 앱의 익명 통계 켜짐 여부를 알 수 있게(판별만). 1 켜짐·0 꺼짐,
        # 화면이 아직 안 알려 줬으면 키 없음(모름 ≠ 꺼짐). 이 값은 엔진 밖으로 보내지 않는다
        st = _load_app_stats()
        if st is not None:
            out["stats"] = st
        lic = donor_check.site_pass(idn.get("iid", ""))
        if lic:
            out["features"].append("noads")
            out["pass"] = lic
    return out



class CatalogActiveRequest(BaseModel):
    lang: str
    game_mode: str


@app.post("/catalog/active", dependencies=[Depends(_reject_foreign_origin)])
def catalog_active_ep(req: CatalogActiveRequest) -> dict:
    """1.3.1 — 앱이 지금 쓰는 (게임 언어, 모드)를 알린다(시작·설정 변경 때). 이 조합만 10분마다 갱신된다."""
    from tarkov_api import mark_active

    mark_active(req.lang, req.game_mode, announced=True)
    return {"ok": True}


@app.get("/catalog/status")
def catalog_status_ep() -> dict:
    """시세 카탈로그 상태 — (언어/모드)별 항목 수·나이·출처(json/graphql/disk), 소스 순서, 스냅샷 폴더. 진단용."""
    from tarkov_api import catalog_status

    return catalog_status()


@app.get("/ammo")
def ammo(lang: str = "en") -> dict:
    """All ammo grouped by caliber, with the matrix-panel stats. Frontend
    fetches once on mount and filters client-side — payload is ~30KB."""
    from tarkov_api import get_ammo
    return get_ammo(lang)


@app.get("/diagnostics")
def diagnostics() -> dict:
    """One-shot environment probe for the React side. Today this only
    answers "are we admin?" so the UI can warn users that F2 won't reach
    Tarkov when EFT runs as administrator (BattlEye) and we don't.

    Add new keys here (don't break existing ones) as we surface more
    self-diagnosis hints — UAC settings, Borderless vs Exclusive Fullscreen
    detection, antivirus quarantine, etc.
    """
    is_admin: bool | None = None
    if sys.platform == "win32":
        try:
            import ctypes

            # IsUserAnAdmin returns 0 / nonzero. Wrap in try because some
            # locked-down environments raise rather than return 0.
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception as e:
            print(f"[diagnostics] elevation probe failed: {e!r}")
            is_admin = None
    return {"is_admin": is_admin, "platform": sys.platform}


@app.get("/debug/screen")
def debug_screen() -> dict:
    with mss.mss() as sct:
        monitors = sct.monitors
    return {"dpi_status": DPI_STATUS, "monitors": monitors}


def _get_cursor_pos_winapi() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None
    import ctypes

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = POINT()
    if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return None


def _clamp_to_monitor(
    x: int, y: int, width: int, height: int, cursor_x: int, cursor_y: int
) -> tuple[int, int, int, int]:
    """Keep capture inside the monitor that contains the cursor - prevents
    bleeding into a second monitor (e.g. the dev console) at screen edges."""
    with mss.mss() as sct:
        monitors = sct.monitors[1:]  # index 0 is the virtual all-monitors bbox
        for i, m in enumerate(monitors, start=1):
            mx, my, mw, mh = m["left"], m["top"], m["width"], m["height"]
            if mx <= cursor_x < mx + mw and my <= cursor_y < my + mh:
                ox, oy, ow, oh = x, y, width, height
                width = min(width, mw)
                height = min(height, mh)
                x = max(mx, min(x, mx + mw - width))
                y = max(my, min(y, my + mh - height))
                print(
                    f"[clamp] cursor=({cursor_x},{cursor_y}) -> monitor#{i} "
                    f"[{mx},{my} {mw}x{mh}]; in=({ox},{oy} {ow}x{oh}) "
                    f"out=({x},{y} {width}x{height})"
                )
                return x, y, width, height
        print(
            f"[clamp] WARN: cursor=({cursor_x},{cursor_y}) is outside every "
            f"monitor in mss list. monitors={monitors}"
        )
    return x, y, width, height


def _cursor_monitor_wh(cursor_x: int, cursor_y: int) -> tuple[int, int] | None:
    """커서가 있는 모니터의 (가로, 세로) — 통계용(LookupResponse.mon). 못 찾으면 None."""
    try:
        with mss.mss() as sct:
            for m in sct.monitors[1:]:
                if m["left"] <= cursor_x < m["left"] + m["width"] and m["top"] <= cursor_y < m["top"] + m["height"]:
                    return int(m["width"]), int(m["height"])
    except Exception:
        pass
    return None


def _monitor_center_box(
    cursor_x: int, cursor_y: int, width: int, height: int
) -> tuple[int, int, int, int] | None:
    """A (width x height) box centered on the monitor that holds the cursor.

    For centered, cursor-independent UI notifications — specifically the
    inventory-full "공간 부족 (아이템)" / "No space (Item)" label EFT shows dead
    center when your bag is full and you look at a ground/container item. That
    text sits AT the crosshair (screen center), which falls in the gap between
    the primary capture box (above the cursor) and the ground box (below it),
    so no cursor-relative attempt ever catches it. Returns None if the cursor
    isn't on any known monitor."""
    with mss.mss() as sct:
        for m in sct.monitors[1:]:
            mx, my, mw, mh = m["left"], m["top"], m["width"], m["height"]
            if mx <= cursor_x < mx + mw and my <= cursor_y < my + mh:
                # 크기는 1440p 기준값 — 그보다 큰 화면(4K 등 UI 가 커짐)에선 비율만큼 키운다(줄이지는 않음).
                # 4K 에서 긴 이름 띠가 720px 를 넘어 상자 가장자리에 닿으면 띠 판정(tooltip_detect)이 실패하고 이름이 잘릴 수 있다
                sc = max(1.0, mh / 1440)
                w = min(int(width * sc), mw)
                h = min(int(height * sc), mh)
                x = mx + mw // 2 - w // 2
                y = my + mh // 2 - h // 2
                return x, y, w, h
    return None


def _clean_updater_temp(min_age_s: float = 3600.0) -> int:
    """자동 업데이트가 받은 설치 파일 폴더를 지운다. 업데이터(tauri-plugin-updater 2.10.1 updater.rs:892-945)가
    %TEMP%\\<앱 이름>-<버전>-updater-XXXX\\ 를 keep() 으로 만들고 설치 파일을 넣은 뒤 process::exit 로 끝나 지울 기회가 없다
    → 업데이트마다 한 폴더씩 쌓인다. 이름이 정확히 우리 앱 접두사인 것만, 1시간 지난 것만(진행 중인 설치는 건드리지 않음).
    지운 폴더 수를 돌려준다 · 실패는 무시(잠긴 파일 등)."""
    import shutil
    import tempfile
    from pathlib import Path

    n = 0
    try:
        base = Path(tempfile.gettempdir())
        now = time.time()
        for pat in ("Tarkov Price Overlay-*-updater-*", "tarkov-price-overlay-*-updater-*"):
            for d in base.glob(pat):
                try:
                    if d.is_dir() and now - d.stat().st_mtime >= min_age_s:
                        shutil.rmtree(d, ignore_errors=True)
                        if not d.exists():
                            n += 1
                except OSError:
                    pass
        if n:
            print(f"[startup] removed {n} old updater temp folder(s)")
    except Exception as e:  # noqa: BLE001
        print(f"[startup] updater temp clean failed: {e!r}")
    return n


# ── 진단용 캡처 저장(개발 PC 전용) ─────────────────────────────────
# 설정 화면엔 없다. %LOCALAPPDATA%\TarkovPriceOverlay\diag_capture.on 파일이 있거나(개발 PC 에서 손으로 만든다)
# 환경변수 TARKOV_DIAG_CAPTURE=1 일 때만, 조회 시도마다 앱이 실제로 본 캡처 조각(PNG)과 OCR 조각·매칭 결과를
# diag\ 폴더에 남긴다(log.jsonl 한 줄씩). 게임 없이 OCR·매칭 회귀 테스트를 돌리기 위한 자료. 플래그는 조회마다
# 확인하므로 파일을 지우면 바로 꺼진다. 사용자 PC 엔 플래그가 없으니 아무것도 안 한다.
def _diag_dir():
    try:
        from pathlib import Path as _P
        base = _P(os.environ["TPO_DIAG_DIR"]) if os.environ.get("TPO_DIAG_DIR") else None
        if base is None:
            from quest_tracker import _state_dir
            base = _state_dir()
        if os.environ.get("TARKOV_DIAG_CAPTURE") == "1" or (base / "diag_capture.on").exists():
            d = base / "diag"
            d.mkdir(parents=True, exist_ok=True)
            return d
    except Exception as e:  # noqa: BLE001
        print(f"[diag] flag check failed: {e!r}")
    return None


def _diag_note(rec: dict) -> None:
    """진단 기록(log.jsonl)에 그림 없는 한 줄. 플래그가 없으면 아무것도 안 한다."""
    d = _diag_dir()
    if d is None:
        return
    try:
        import json as _json
        import time as _time
        with open(d / "log.jsonl", "a", encoding="utf-8") as f:
            f.write(_json.dumps({"ts": round(_time.time(), 3), **rec}, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001
        print(f"[diag] note failed: {e!r}")


def _diag_save(label: str, x: int, y: int, w: int, h: int, image, fragments: list, text: str, price: dict,
               lang: str, game_mode: str) -> None:
    d = _diag_dir()
    if d is None:
        return
    try:
        import json as _json
        import time as _time
        from datetime import datetime as _dt
        from PIL import Image as _Image
        name = f"{_dt.now().strftime('%Y%m%d-%H%M%S-%f')[:-3]}_{label}"
        arr = image[:, :, :3][:, :, ::-1] if getattr(image, "ndim", 0) == 3 and image.shape[-1] >= 3 else image
        _Image.fromarray(arr).save(d / f"{name}.png")
        rec = {"ts": round(_time.time(), 3), "file": f"{name}.png", "label": label, "region": [x, y, w, h],
               "lang": lang, "game_mode": game_mode, "fragments": fragments, "text": text,
               "matched": price.get("name"), "item_id": price.get("id") or price.get("item_id"),
               "matched_from": price.get("matched_from")}
        with open(d / "log.jsonl", "a", encoding="utf-8") as f:
            f.write(_json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[diag] saved {name}.png matched={price.get('name')!r}")
    except Exception as e:  # noqa: BLE001
        print(f"[diag] save failed: {e!r}")


# ── 툴팁 대기 ──────────────────────────────────────────────────────
# 인벤토리는 아이템에 마우스를 올리고 잠깐 뒤에야 이름 툴팁이 뜬다. 그 전에 F2 를 누르면 캡처 상자에 툴팁 대신
# 인벤토리 칸 글자(짧은 이름·개수)가 찍혀 엉뚱한 아이템으로 매칭되거나 못 찾는다. 읽기 전에 인벤토리 상자(오른쪽·거울)에
# 툴팁 패널이 있는지 보고(tooltip_detect: 순검정 바탕 + 87 테두리), 없고 조준점 아래 바닥 이름표도 없으면 툴팁이 뜰 때까지
# TOOLTIP_POLL_SEC 마다 다시 찍어 보고 뜨는 순간 읽는다(최대 TOOLTIP_WAIT_MAX_SEC). 툴팁이 이미 떠 있거나 바닥 조회면 기다리지
# 않는다. 판정이 빗나가도 결과는 대기가 없을 때와 같고 최대 대기만큼 늦어질 뿐이다.
# EFT 툴팁 지연은 공개값이 없어 상한은 실측(진단 기록의 tooltip_ms, dev/tooltip-latency.py)으로 정한다.
# TPO_TOOLTIP_WAIT=0 으로 끈다(시험·비교용).
TOOLTIP_POLL_SEC = 0.05
TOOLTIP_WAIT_MAX_SEC = 0.6

# ── 툴팁 대기 자가 보정 ────────────────────────────────────────────
# 판정기(tooltip_detect)는 작은 UI(1920x1080@100 등)에서 툴팁을 못 보고 조회마다 0.6초를 다 기다릴 수 있다
# (테두리 87·순검정 가정이 작은 UI 에서 깨짐).
# 그래서 자가 보정: '끝내 없음(waited_none)'인데 인벤토리 상자(primary/mirror)에서 아이템을 읽었다
# = 판정이 놓침. 최근 12번(창) 중 마지막 4번이 전부 놓침이거나 8번 이상 중 3/4 이상이 놓침이면 이 PC 에선 판정을 쓰지 않는다
# (상태 'off': 판정 대신 TOOLTIP_OFF_FIXED_SEC 만 고정으로 기다림 — 대기의 목적(툴팁 전에 눌러 칸 글자를 읽는 오독 방지)을
# 절반쯤 지키면서 0.6초 상한은 피한다. 기다려서 뜨는 툴팁은 보통 0.3초쯤). 창을 쓰는 이유: 모니터를 바꾼 사용자가 예전 '맞음'
# 누적 때문에 오래 못 끄지 않게. 꺼진 뒤에도 고정 대기 동안 판정을 돌려 보고, 툴팁이 보이면 바로 읽는다. 놓침 없이 3번 이어서 보이면
# 다시 켠다(횟수도 저장 — 앱을 껐다 켜도 이어진다). 상태 폴더 tooltip_wait.json 에 남겨 다음 실행도 바로 적용(TW_CALIB_VERSION 이 바뀌면 처음부터).
TW_CALIB_VERSION = 3  # 3 = 판정기 문턱 넓힘(tooltip_detect) — 예전 판정으로 배운 '끔'은 버리고 다시 배운다
TW_WINDOW = 12
TW_OFF_STREAK = 4
TW_OFF_MIN_N = 8
TW_OFF_RATIO = 0.75
TW_ON_HITS = 3
TOOLTIP_OFF_FIXED_SEC = 0.3
_tw_lock = threading.Lock()
_tw = {"loaded": False, "off": False, "hist": "", "probe_hits": 0, "seen": None}  # hist = 최근 결과('h' 맞음·'m' 놓침), 오래된 것부터


def _tw_path():
    from quest_tracker import _state_dir

    return _state_dir() / "tooltip_wait.json"


def _tw_load() -> None:
    if _tw["loaded"]:
        return
    _tw["loaded"] = True
    try:
        d = json.loads(_tw_path().read_text(encoding="utf-8-sig"))
        if d.get("calib") == TW_CALIB_VERSION:
            _tw["off"] = bool(d.get("off"))
            _tw["hist"] = "".join(c for c in str(d.get("hist") or "") if c in "hm")[-TW_WINDOW:]
            _tw["probe_hits"] = min(max(int(d.get("hits") or 0), 0), TW_ON_HITS - 1)
    except Exception:  # noqa: BLE001 — 없거나 깨졌으면 켜진 상태에서 시작
        pass
    if _tw["off"]:
        print("[tooltip] wait is OFF for this PC (detector missed before) - lookups read immediately")


def _tw_save() -> None:
    try:
        p = _tw_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(p, json.dumps({"calib": TW_CALIB_VERSION, "off": _tw["off"], "hist": _tw["hist"], "hits": _tw["probe_hits"], "ts": int(time.time())}))
        _tw["saved_hist"] = _tw["hist"]
    except Exception as e:  # noqa: BLE001
        print(f"[tooltip] calib save failed: {e!r}")


def _tw_is_off() -> bool:
    with _tw_lock:
        _tw_load()
        return _tw["off"]


def _tw_seen() -> bool | None:
    """판정이 꺼진 동안의 마지막 대기에서 툴팁을 봤는지."""
    with _tw_lock:
        return _tw["seen"]


def _tw_learn(tip_state: str, found: bool, attempt: str | None) -> None:
    """조회가 끝난 뒤 판정이 맞았는지 배운다(응답 조립 _tw 에서 호출)."""
    with _tw_lock:
        _tw_load()
        if _tw["off"]:
            # 읽었는데 판정은 못 봤으면 놓침 — 이어서 맞은 횟수를 처음부터
            if tip_state == "off" and _tw["seen"] is False and found and attempt in ("primary", "mirror") and _tw["probe_hits"]:
                _tw["probe_hits"] = 0
                _tw_save()
            return
        if tip_state in ("present", "waited_ok"):
            _tw["hist"] = (_tw["hist"] + "h")[-TW_WINDOW:]
        elif tip_state == "waited_none" and found and attempt in ("primary", "mirror"):
            _tw["hist"] = (_tw["hist"] + "m")[-TW_WINDOW:]
        else:
            return
        h = _tw["hist"]
        n = len(h)
        miss = h.count("m")
        if h.endswith("m" * TW_OFF_STREAK) or (n >= TW_OFF_MIN_N and miss / n >= TW_OFF_RATIO):
            _tw["off"] = True
            _tw["probe_hits"] = 0
            print(f"[tooltip] detector missed {miss}/{n} recent lookups on this PC - using a fixed {TOOLTIP_OFF_FIXED_SEC}s wait instead")
            _tw_save()
        elif n % 6 == 0 and h != _tw.get("saved_hist"):
            # 기록 창(12개)이 다 차면 n 이 늘 12 라 조회마다 파일을 다시 쓰게 된다 — 내용이 바뀌었을 때만
            _tw_save()


def _tip_bg_level(box) -> int | None:
    """상자에서 가장 넓은 어두운 밝기 — 판정이 놓친 툴팁의 바탕이 얼마나 밝은지 숫자 하나로 남긴다(그림·글자는 남기지 않음)."""
    if box is None:
        return None
    try:
        import numpy as np

        g = np.asarray(capture_region(*box))[..., :3].mean(axis=2).astype(np.uint8)
        return int(np.bincount(g[g < 80], minlength=80).argmax()) if (g < 80).any() else None
    except Exception:  # noqa: BLE001 — 통계용이라 실패해도 조회에는 영향 없음
        return None


def _tw_off_wait(tooltip_now, client_seq) -> str:
    """판정이 꺼진 PC 의 대기 — 최대 TOOLTIP_OFF_FIXED_SEC. 그 안에 툴팁이 보이면 바로 읽고, 이어서 TW_ON_HITS 번 보이면 판정을 다시 켠다."""
    deadline = time.perf_counter() + TOOLTIP_OFF_FIXED_SEC
    seen = False
    while True:
        try:
            seen = bool(tooltip_now())
        except Exception:  # noqa: BLE001 — 판정이 안 되면 고정 대기만
            pass
        left = deadline - time.perf_counter()
        if seen or left <= 0:
            break
        time.sleep(min(TOOLTIP_POLL_SEC, left))
        if _lookup_superseded(client_seq):
            return "superseded"
    with _tw_lock:
        _tw["seen"] = seen
        if seen:
            _tw["probe_hits"] += 1
            if _tw["probe_hits"] >= TW_ON_HITS:
                _tw.update(off=False, hist="", probe_hits=0)
                print("[tooltip] detector sees tooltips again - wait back ON")
            _tw_save()
    return "off"


def _wait_for_tooltip(attempts: list, client_seq) -> str:
    """present(이미 있음) · label(바닥 이름표) · nospace(가운데 공간 부족 띠) · waited_ok(기다려서 뜸) · waited_none(끝내 없음) · skip(판정 안 함)"""
    if os.environ.get("TPO_TOOLTIP_WAIT") == "0":
        return "skip"
    try:
        from tooltip_detect import has_label, has_nospace_banner, has_tooltip
    except Exception as e:  # noqa: BLE001
        print(f"[tooltip] detector unavailable: {e!r}")
        return "skip"
    boxes = {a[0]: a[1:] for a in attempts}
    inv = [boxes[k] for k in ("primary", "mirror") if k in boxes]
    if not inv:
        return "skip"

    def tooltip_now() -> bool:
        return any(has_tooltip(capture_region(*b)) for b in inv)

    if _tw_is_off():
        return _tw_off_wait(tooltip_now, client_seq)

    try:
        if tooltip_now():
            return "present"
        if "ground" in boxes and has_label(capture_region(*boxes["ground"])):
            return "label"
        # 가방이 가득 차 툴팁 대신 화면 가운데 빨간 '공간 부족 (아이템)' 띠 — 기다려도 툴팁은 안 뜬다.
        # 띠가 보이면 바로 nospace 로 넘겨 가운데 상자부터 읽는다.
        if "center" in boxes and has_nospace_banner(capture_region(*boxes["center"])):
            return "nospace"
        deadline = time.perf_counter() + TOOLTIP_WAIT_MAX_SEC
        while time.perf_counter() < deadline:
            time.sleep(TOOLTIP_POLL_SEC)
            if _lookup_superseded(client_seq):
                return "superseded"
            if tooltip_now():
                return "waited_ok"
        return "waited_none"
    except Exception as e:  # noqa: BLE001 — 판정 실패는 예전처럼 바로 읽는다
        print(f"[tooltip] check failed: {e!r}")
        return "skip"


# 조회 한 번(F2) 동안 _capture_and_lookup 이 쓴 시간을 더하는 곳 — 핸들러가 시작할 때 비우고 응답에 싣는다(스레드별)
_tm = threading.local()


def _tm_add(key: str, v: float) -> None:
    d = getattr(_tm, "d", None)
    if d is not None:
        d[key] = d.get(key, 0.0) + v


def _capture_and_lookup(
    x: int,
    y: int,
    width: int,
    height: int,
    lang: str,
    game_mode: str,
    label: str,
    corrections: dict[str, str],
    rescue_pool: list[str] | None = None,
    mag: float = 1.5,
    nospace_only: bool = False,
) -> tuple[str, dict]:
    """nospace_only(가운데 상자): '공간 부족 (아이템)' 문구에서 꺼낸 이름일 때만 결과로 받는다 — 그 밖의 글자는 화면 가운데
    인벤토리 칸의 짧은 이름일 수 있어(빈 곳에서 F2 → 칸 글자 'Tri-Zip' 으로 Camelbak Tri-Zip 군장) 버리고 구제 후보에도 안 넣는다."""
    import time

    t0 = time.perf_counter()
    image = capture_region(x, y, width, height)
    t1 = time.perf_counter()
    _tm_add("c", t1 - t0)
    _tm_add("a", 1)
    # Ground labels sit on the game world, not a dark tooltip panel, so the
    # tooltip-background filter would wrongly drop them — skip it for ground.
    # OCR language set follows the game-client language. The Russian client
    # shows Cyrillic item names; EasyOCR can't mix Korean + Cyrillic in one
    # reader, so use ("ru","en") for the RU client and ("ko","en") otherwise
    # (English client names are Latin and read fine with the ko+en reader).
    ocr_langs = ("ru", "en") if lang == "ru" else ("ko", "en")
    fragments = recognize_text_fragments(
        image, langs=ocr_langs, skip_bg_filter=(label == "ground"), mag_ratio=mag
    )
    # Trade-menu noise: drop price labels ("98,000₽", "#####₽") and trader
    # status lines before joining, so they neither sink the fuzzy match nor
    # become retry candidates below. Applied on every path (not just trade)
    # — the patterns only fire on price/status shapes, so there's nothing
    # to false-positive on elsewhere. If EVERYTHING looks like price noise,
    # keep the original fragments: a failed lookup with honest raw_text
    # beats returning an empty capture.
    price_noise = [f for f in fragments if is_price_or_status_line(f)]
    if price_noise and len(price_noise) < len(fragments):
        print(f"[lookup] OCR({label}) dropped price/status fragments: {price_noise!r}")
        fragments = [f for f in fragments if not is_price_or_status_line(f)]
    t2 = time.perf_counter()
    _tm_add("o", t2 - t1)
    text = " ".join(fragments).strip()
    # 가격 줄이 이름 조각에 붙었거나 두 조각('P1s'·'736')으로 갈라져 위 필터를 빠져나간 경우 — 끝 꼬리를 뗀다.
    cut = strip_price_tail(text)
    if cut != text:
        print(f"[lookup] OCR({label}) dropped price tail: {text[len(cut):].strip()!r}")
        text = cut
    print(f"[lookup] OCR({label}): {text!r} ({len(fragments)} fragments)")

    # Everything read here is a candidate for the end-of-request cold rescue
    # (single deferred network try for brand-new patch items — see
    # _cold_rescue). Collected BEFORE matching so no-match strings are kept.
    # '공간 부족' / '(이름)' 이 두 조각으로 갈라지고 앞에 다른 글자 조각이 있으면 어느 후보도 문구로 시작하지 않아
    # 진짜 공간 부족 조회까지 버리게 된다 → 뒤쪽 조각을 이어 붙인 것도 후보로(문구로 시작해야 걸리므로 일반 이름에는 영향 없음)
    nospace_cands = (text, *fragments, *(" ".join(fragments[i:]) for i in range(1, len(fragments))))
    nospace_hit = any(unwrap_nospace_item(s) for s in nospace_cands)
    if rescue_pool is not None and not (nospace_only and not nospace_hit):
        if text:
            rescue_pool.append(text)
        rescue_pool.extend(f for f in fragments if f)
    if nospace_only and not nospace_hit:
        print(f"[lookup] OCR({label}) no inventory-full label - ignoring {text!r} (could be a grid cell name)")
        return text, {"name": None}

    # Primary attempt: fuzzy-match the joined OCR text. This works whenever
    # the capture box is tight around the tooltip — EasyOCR returns a few
    # lines, joining them produces a string very close to the catalog name.
    # allow_cold=False: cache-only — the many probes in this flow must not
    # each pay a GraphQL round trip (that multiplied into ~7s lookups).
    price = get_item_price(
        text, lang=lang, game_mode=game_mode, corrections=corrections,
        allow_cold=False,
    )

    # Inventory-full pickup tooltip: "공간 부족 (프로피탈)" / "No space (X)" /
    # "Нет места (X)" shows centered when the bag is full and you look at a
    # ground/container item. The name is wrapped in parens after a status
    # prefix, so the raw OCR fuzzy-fails. Recover the parenthesized name and
    # match that. Checked BEFORE the multi-fragment retry below because the
    # whole tooltip is usually one OCR fragment (that retry needs len>1), and
    # only adopted when the inner text resolves — so it can't hurt normal names.
    if price.get("name") is None:
        for src in nospace_cands:
            inner = unwrap_nospace_item(src)
            if not inner:
                continue
            if rescue_pool is not None:
                rescue_pool.append(inner)
            inner_price = get_item_price(
                inner, lang=lang, game_mode=game_mode, corrections=corrections,
                allow_cold=False,
            )
            if inner_price.get("name"):
                print(
                    f"[lookup] OCR({label}) unwrapped inventory-full tooltip "
                    f"{src!r} -> {inner!r} -> {inner_price['name']!r}"
                )
                text, price = inner, inner_price
                break

    # Fallback: when the box catches extra non-tooltip UI (price label below
    # the tooltip, description text, an inventory icon with baked-in text
    # like "RatCola" next to the hovered item), the joined string drops
    # below the fuzzy cutoff and returns no name. Try each fragment
    # individually AND score-rank the candidates instead of returning the
    # first one that matches — otherwise a short noise fragment that
    # happens to be a real catalog item (e.g. "Cola") can win over the
    # actual long tooltip fragment.
    #
    # Scoring: PRIMARY by source fragment length (more OCR characters
    # = more confidence the fragment really represents an item name),
    # secondary by matched item name length (prefer specific matches).
    #
    # Earlier attempt used (item_name_len, frag_len) — that backfired on
    # ammo-trader columns where the OCR catches short labels like "M88z"
    # (4 chars) alongside the actual tooltip "9x19mm AP 6.3" (13 chars).
    # The short label fuzzy-mapped to "9x19mm FMJ M882 ammo pack (30 pcs)"
    # (34-char catalog name) via the shortName alias chain, winning the
    # score even though it was the noise column header, not the real
    # hovered item. Switching the primary to fragment length means the
    # longest source string wins — which is almost always the actual
    # tooltip text in EFT's layout.
    if price.get("name") is None and len(fragments) > 1:
        # Original detection order = EasyOCR top-to-bottom, left-to-right,
        # which mirrors EFT's layout (the hovered item's own name line comes
        # first). Used as the tiebreak below. First occurrence wins on dupes.
        order: dict[str, int] = {}
        for i, f in enumerate(fragments):
            order.setdefault(f, i)
        retry_candidates: list[str] = []
        seen = {text}
        for f in sorted(fragments, key=len, reverse=True):
            if f in seen or len(f) < 2:
                continue
            seen.add(f)
            retry_candidates.append(f)
            if len(retry_candidates) >= 6:
                break
        # Resolve each candidate to (fragment, price, source_len, order_idx,
        # matched_name_len).
        matches: list[tuple[str, dict, int, int, int]] = []
        for cand in retry_candidates:
            cand_price = get_item_price(
                cand, lang=lang, game_mode=game_mode, corrections=corrections,
                allow_cold=False,
            )
            cand_name = cand_price.get("name")
            if not cand_name:
                continue
            matches.append(
                (cand, cand_price, len(cand), order.get(cand, 10_000), len(cand_name))
            )
        best_cand: tuple[str, dict] | None = None
        if matches:
            # The longest source fragment is usually the real tooltip name —
            # this is what fixed the ammo-trader "M88z" short-noise case (a
            # 4-char column header losing to the 13-char tooltip). BUT when the
            # box catches a ROW OF INVENTORY ICONS, several fragments are
            # near-equal-length real short-names (CPU fan / Prokill / SAS /
            # Chainlet) and pure length picks a NEIGHBOR over the hovered item
            # (the 1.1.4 regression). So restrict to candidates within 2 chars
            # of the longest, then prefer the one that appeared FIRST in
            # detection order (top-left ≈ the item under the cursor), breaking
            # any remaining tie by the more specific (longer) catalog name.
            max_len = max(m[2] for m in matches)
            near = [m for m in matches if m[2] >= max_len - 2]
            winner = min(near, key=lambda m: (m[3], -m[4]))
            best_cand = (winner[0], winner[1])
        if best_cand is not None:
            cand, cand_price = best_cand
            print(
                f"[lookup] OCR({label}) matched via fragment "
                f"{cand!r} -> {cand_price['name']!r}"
            )
            # Replace the raw text with the winning fragment so the
            # advanced-mode "OCR" debug line shows what actually matched.
            text = cand
            price = cand_price

    t3 = time.perf_counter()
    _tm_add("m", t3 - t2)
    print(
        f"[timing/{label}] capture={t1 - t0:.3f}s ocr={t2 - t1:.3f}s "
        f"price_lookup={t3 - t2:.3f}s total={t3 - t0:.3f}s"
    )
    _diag_save(label, x, y, width, height, image, fragments, text, price, lang, game_mode)
    return text, price


def _cold_rescue(
    rescue_pool: list[str],
    lang: str,
    game_mode: str,
    corrections: dict[str, str],
) -> tuple[str, dict] | None:
    """못 찾음 뒤 마지막 한 번. 읽은 글자를 GraphQL 로 다시 찾지 않는다(GraphQL 은 422 로 죽어 있다).
    그 (언어, 서버) 아이템 목록을 백그라운드로 즉시 다시 받게만 하고(5분에 한 번), 이번 조회는 못 찾음으로
    끝낸다 — 카드가 catalog_refreshing 으로 '몇 초 뒤 다시 F2'를 안내하고, tarkov.dev 에 막 들어온 새 아이템이면 다음 F2 에 잡힌다.
    빈 캐시(첫 실행)는 흐름 안의 조회가 이미 네트워크로 갔으므로 아무것도 안 한다."""
    if not has_price_cache(lang, game_mode) or not any(len(s.strip()) >= 3 for s in rescue_pool):
        return None
    try:
        from tarkov_api import request_catalog_refresh
        if request_catalog_refresh(lang, game_mode):
            print(f"[lookup] no match - catalog refresh requested ({lang},{game_mode})")
    except Exception as e:  # noqa: BLE001
        print(f"[lookup] catalog refresh request failed: {e!r}")
    return None


# ── 게임 업데이트 직후 안내 ───────────────────────────────────────
# 게임 로그 폴더 이름의 버전(log_2026.11.03_1-39-48_1.3.0.0.48484)으로 '새 버전을 처음 본 시각'을 구한다. 이전 버전 폴더가
# 있어야만 계산한다(로그를 지웠거나 새로 깔았으면 언제 바뀌었는지 모른다 → 안내 안 함). 48시간 안이면 시간을 돌려준다.
_GAME_UPD_CACHE: dict = {"t": 0.0, "v": None}
GAME_UPDATE_HINT_HOURS = 48


def _live_game_mode() -> str | None:
    """지금 켜진 게임의 모드 — 가장 새 로그 폴더에 30분 안 기록이 있을 때(radar._live_log_mode, 10초 캐시)의 마지막 모드를
    시세 모드 이름(regular·pve·pvp-season)으로. 게임이 꺼져 있거나 모르면 None. 시세 카드의 '설정 모드와 다름' 안내용
    (지도 퀘스트는 이미 이 모드를 따르지만 시세는 설정 모드 그대로라, 모드를 잘못 두면 엉뚱한 모드 시세를 보게 된다)."""
    try:
        from pathlib import Path as _P

        import quest_tracker as qt
        import radar

        inst = qt.get_tracker()._effective_install_path()
        folders = qt._list_log_folders(inst) if inst else []
        if not folders:
            return None
        m = radar._live_log_mode(qt, _P(folders[-1]))
        return {"pvp": "regular", "pve": "pve", "season": "pvp-season"}.get(m or "")
    except Exception:  # noqa: BLE001 — 안내일 뿐이라 못 읽으면 조용히 없음
        return None


def _recent_game_update_hours() -> int | None:
    now = time.time()
    if now - _GAME_UPD_CACHE["t"] < 600:
        return _GAME_UPD_CACHE["v"]
    v = None
    try:
        import quest_tracker as qt
        import story_progress as sp
        inst = qt.get_tracker()._effective_install_path()
        metas = [sp.folder_meta(f.name) for f in (qt._list_log_folders(inst) if inst else [])]
        metas = [(ts, ver) for ts, ver in metas if ver]
        v = _hours_since_version_change(metas, now)
    except Exception as e:  # noqa: BLE001
        print(f"[lookup] game update check failed: {e!r}")
    _GAME_UPD_CACHE.update(t=now, v=v)
    return v


def _hours_since_version_change(metas: list, now: float) -> int | None:
    """metas = [("YYYY-MM-DD HH:MM:SS", 버전)…] 시간순. 마지막 버전으로 바뀐 첫 폴더부터 지금까지 시간(48시간 안일 때만).
    버전은 앞 세 자리(1.3.0)만 비교한다 — 1.3.0.0 → 1.3.0.1 같은 핫픽스는 새 아이템이 거의 없어 이틀 내내 안내하면 잡음이다."""
    from datetime import datetime as _dt
    if not metas:
        return None
    major = lambda v: ".".join(str(v).split(".")[:3])
    latest = major(metas[-1][1])
    idx = None
    for i in range(len(metas) - 1, -1, -1):
        if major(metas[i][1]) != latest:
            idx = i
            break
    if idx is None:
        return None  # 이전 버전 기록이 없다 — 언제 바뀌었는지 모른다
    first = _dt.strptime(metas[idx + 1][0], "%Y-%m-%d %H:%M:%S").timestamp()
    hours = (now - first) / 3600
    if hours < 0 or hours > GAME_UPDATE_HINT_HOURS:
        return None
    return int(hours)

# Server-side supersession for rapid F2. /lookup is a *sync* endpoint, so
# FastAPI runs each call in its own thread-pool worker — the client aborting a
# fetch only drops the HTTP wait, the worker thread still runs all 4 captures +
# the wide rescue to completion. Spamming F2 therefore stacked up to N full OCR
# passes in parallel (measured 383ms -> 1078ms under contention). A worker bails
# before its next capture once a newer press exists, so only the most recent
# lookup keeps doing OCR work. The client already discards superseded responses
# (lookupSeqRef + abort), so returning an empty body early is invisible.
#
# Ordering is keyed on the CLIENT's per-press counter (req.client_seq), NOT a
# server-assigned ticket: a ticket claimed *after* the variable cursor-query +
# clamp work (both GIL-releasing) could be handed out in the wrong order vs the
# true press order, letting the NEWEST press (the one the user wants) draw a
# lower number and falsely supersede itself. Keying on client_seq guarantees the
# newest press always holds the highest number and can never be superseded.
_lookup_seq = 0
_lookup_seq_lock = threading.Lock()


def _observe_client_seq(client_seq: int | None) -> None:
    """Record the newest press seq the client has sent so far."""
    global _lookup_seq
    if client_seq is None:
        return
    with _lookup_seq_lock:
        if client_seq > _lookup_seq:
            _lookup_seq = client_seq


def _lookup_superseded(client_seq: int | None) -> bool:
    """True iff a strictly newer press has since arrived. None (caller sent no
    seq) disables supersession for that request."""
    if client_seq is None:
        return False
    with _lookup_seq_lock:
        return client_seq < _lookup_seq


def _catalog_by_id(lang: str, game_mode: str) -> dict[str, dict]:
    """메모리에 있는 시세 목록(이름 → 항목)을 id → 항목으로. 없으면 빈 사전(네트워크로 받지 않는다)."""
    import tarkov_api as T

    with T._price_cache_lock:
        by_name = T._price_cache.get((lang, game_mode)) or {}
    out: dict[str, dict] = {}
    for e in by_name.values():
        iid = e.get("id")
        if iid and iid not in out:
            out[iid] = e
    return out


class PricesRequest(BaseModel):
    ids: list[str]
    lang: str = "ko"
    game_mode: str = "regular"


@app.post("/prices", dependencies=[Depends(_reject_foreign_origin)])
def prices_ep(req: PricesRequest) -> dict:
    """가격 알람 — 메모리의 시세 목록에서 아이템들의 지금 플리가만(네트워크 호출 없음, 목록은 10분마다 갱신된다)."""
    lang = req.lang if req.lang in ("ko", "en", "ru") else "ko"
    game_mode = req.game_mode if req.game_mode in ("regular", "pve", "pvp-season") else "regular"
    try:
        from tarkov_api import mark_active

        mark_active(lang, game_mode)
    except Exception:  # noqa: BLE001
        pass
    cat = _catalog_by_id(lang, game_mode)
    out = {}
    for iid in req.ids[:200]:
        e = cat.get(iid)
        if e:
            out[iid] = {"name": e.get("name"), "flea": e.get("flea"), "low": e.get("flea_last_low"),
                        "trader": max([s.get("price") or 0 for s in (e.get("sell_for") or [])] + [0]) or None}
    return {"prices": out, "catalog_ready": bool(cat)}


@app.get("/traders/resets")
def traders_resets(game_mode: str = "regular", lang: str = "en", keys: str = "") -> dict:
    """상인 재입고 알림 — 고른 상인(keys, 쉼표)의 다음 초기화 시각. 자료·받는 때는 trader_reset.py(주기 폴링 없음, 우리 서버 0)."""
    import trader_reset

    ks = {k for k in (keys or "").split(",") if re.fullmatch(r"[a-z0-9-]{1,40}", k)} or set(trader_reset.DEFAULT_KEYS)
    return trader_reset.get_service().get(game_mode if game_mode in ("pve", "pvp-season") else "regular",
                                          lang if lang in ("ko", "en", "ru", "zh") else "en", ks)


SCAN_HALF_W, SCAN_HALF_H = 900, 300  # 넓은 범위 찾기: 커서 좌우·상하로 볼 거리(1440p 기준)
SCAN_MAX_PANELS = 2  # 후보를 읽어 보는 최대 수 — 실패한 조회의 OCR 이 너무 늘지 않게


def _foreground_window_mode(cursor_x: int, cursor_y: int) -> str | None:
    """앞 창이 커서가 있는 모니터를 꽉 채우면 'full'(전체 화면·테두리 없는 창), 아니면 'win'(창 모드). 모르면 None.
    실패 원인 통계용 — 창 이름·프로세스는 보지 않는다."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = ctypes.windll.user32.GetForegroundWindow()
        rect = wintypes.RECT()
        if not hwnd or not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        with mss.mss() as sct:
            for m in sct.monitors[1:]:
                if m["left"] <= cursor_x < m["left"] + m["width"] and m["top"] <= cursor_y < m["top"] + m["height"]:
                    full = (rect.left <= m["left"] and rect.top <= m["top"]
                            and rect.right >= m["left"] + m["width"] and rect.bottom >= m["top"] + m["height"])
                    return "full" if full else "win"
    except Exception:  # noqa: BLE001
        pass
    return None


def _scan_for_tooltip(
    cursor_x: int, cursor_y: int, mon_h: int, lang: str, game_mode: str, corrections: dict[str, str],
    rescue_pool: list[str], mag: float, client_seq: int | None, skip_box: tuple[int, int, int, int] | None = None,
) -> tuple[str, dict, dict[str, int | str]]:
    """상자가 전부 빗나갔을 때 커서 주변을 넓게 찍어 툴팁 패널을 직접 찾아 읽는다(UI 배율·해상도로 툴팁이 상자 밖에 뜬 경우).
    패널처럼 보여도 아이템 이름과 맞아야만 결과로 쓴다. 돌려주는 값: (읽은 글자, 시세, 응답의 scan)."""
    from tooltip_detect import find_tooltips

    s = mon_h / 1440
    hw, hh = int(SCAN_HALF_W * s), int(SCAN_HALF_H * s)
    sx, sy, sw, sh = _clamp_to_monitor(cursor_x - hw, cursor_y - hh, hw * 2, hh * 2, cursor_x, cursor_y)
    wide = capture_region(sx, sy, sw, sh)
    panels = find_tooltips(wide, mon_h, (cursor_x - sx, cursor_y - sy))
    info: dict[str, int | str] = {"found": len(panels)}
    print(f"[scan] {len(panels)} tooltip panel(s) near cursor in {sw}x{sh}")
    if skip_box:
        # 이미 읽은 캡처 칸과 절반 넘게 겹치는 패널은 빼고 본다 — 그 칸이 읽은 게 바로 그 툴팁이다
        bx, by, bw, bh = skip_box

        def _inside(p: dict) -> float:
            ix = max(0, min(sx + p["x"] + p["w"], bx + bw) - max(sx + p["x"], bx))
            iy = max(0, min(sy + p["y"] + p["h"], by + bh) - max(sy + p["y"], by))
            return ix * iy / float(p["w"] * p["h"])

        panels = [p for p in panels if _inside(p) <= 0.5]
        info["found"] = len(panels)
    for p in panels[:SCAN_MAX_PANELS]:
        if _lookup_superseded(client_seq):
            break
        px, py = sx + p["x"], sy + p["y"]
        text, price = _capture_and_lookup(
            px, py, p["w"], p["h"], lang, game_mode, "scan", corrections, rescue_pool=rescue_pool, mag=mag,
        )
        if price.get("name") is not None:
            info.update(dx=px - cursor_x, dy=py - cursor_y, w=p["w"], h=p["h"])
            return text, price, info
    # 실패 원인 통계: 넓은 캡처가 새까만지, 게임이 창 모드인지
    info["blk"] = int(wide is not None and wide.size > 0 and int(wide[..., :3].max()) < 8)
    wm = _foreground_window_mode(cursor_x, cursor_y)
    if wm:
        info["wm"] = wm
    return "", {"name": None}, info


class PeekRequest(BaseModel):
    x: int
    y: int
    width: int
    height: int
    mirror_x: int | None = None
    cursor_x: int | None = None
    cursor_y: int | None = None
    prev_sig: str | None = None  # 직전에 자동으로 읽은 툴팁의 글자 모양 — 같으면 same=True


@app.post("/autoscan/peek", dependencies=[Depends(_reject_foreign_origin)])
def autoscan_peek(req: PeekRequest):
    """1.3.1 자동 조회 — 커서 옆(조회와 같은 primary·mirror 상자)에 인벤토리 툴팁이 떠 있는지만(캡처 + 픽셀 판정, OCR 없음, 수 ms).
    앱이 게임이 앞에 있고 커서가 멈췄을 때만 0.25초 간격으로 부른다."""
    import time as _t

    t0 = _t.perf_counter()
    try:
        from tooltip_detect import has_tooltip, same_sig, text_sig

        sig = None
        boxes = [(req.x, req.y, req.width, req.height)]
        if req.mirror_x is not None:
            boxes.append((req.mirror_x, req.y, req.width, req.height))
        if req.cursor_x is not None and req.cursor_y is not None:
            boxes = [_clamp_to_monitor(*b, req.cursor_x, req.cursor_y) for b in boxes]
        hit = False
        for b in boxes:
            image = capture_region(*b)
            if has_tooltip(image):
                hit, sig = True, text_sig(image)
                break
    except Exception as e:  # noqa: BLE001 — 판정 실패는 '없음'(자동 조회만 안 일어남)
        return {"tooltip": False, "error": repr(e)[:160]}
    return {"tooltip": hit, "sig": sig, "same": same_sig(sig, req.prev_sig), "ms": round((_t.perf_counter() - t0) * 1000, 1)}


@app.get("/autoscan/status")
def autoscan_status() -> dict:
    """자동 조회 설정 안내용 — tooltip_off = 이 PC 에서 툴팁 판정 자가 보정이 꺼짐(tooltip_wait.json) → 자동 조회가 거의 안 뜬다."""
    return {"tooltip_off": _tw_is_off()}


# 출처 검사: 조회는 화면을 캡처해 읽는다. 남의 페이지가 본문 형식 없는 POST(사전 요청 없음)로 이걸 돌리거나
# client_seq 를 큰 값으로 올려 이후 조회를 전부 '대체됨'으로 만들지 못하게 한다.
@app.post("/lookup", response_model=LookupResponse, dependencies=[Depends(_reject_foreign_origin)])
def lookup(req: CaptureRequest, request: Request = None) -> LookupResponse:
    followed_from = _follow_live_mode(req) if req.follow_live_mode else None
    r = _lookup_impl(req)
    if isinstance(r, LookupResponse):
        r.mode_followed_from = followed_from
        try:
            r.catalog_ready = bool(has_price_cache(req.lang, req.game_mode))
        except Exception:  # noqa: BLE001 — 계측이 조회를 막지 않게
            pass
    sc = _take_site_counts(request)
    if sc and isinstance(r, LookupResponse):
        r.site = sc
    return r


_SEASON_WARM_EVERY_SEC = 3600  # 시즌 시장이 닫혀 있는 동안 시즌 목록을 조회마다 다시 받지 않게
_season_warm_at: dict[str, float] = {}


def _follow_live_mode(req: CaptureRequest) -> str | None:
    """게임 로그 모드가 설정과 다르면 req.game_mode 를 그 모드로 바꾸고 원래 설정을 돌려준다. 안 바꿨으면 None."""
    try:
        import mode_follow

        lang = req.lang if req.lang in ("ko", "en", "ru") else "ko"
        live = _live_game_mode()
        if not live or live == req.game_mode:
            return None
        to, warm = mode_follow.pick(
            req.game_mode, live, has_list=bool(has_price_cache(lang, live)), market_age=_market_age(lang, live)
        )
        if warm and time.time() - _season_warm_at.get(lang, 0.0) > _SEASON_WARM_EVERY_SEC:
            from tarkov_api import mark_active

            _season_warm_at[lang] = time.time()
            mark_active(lang, live)  # 백그라운드로 받아 둔다 — 시장이 살아 있으면 다음 조회부터 맞춘다
        if not to:
            return None
        prev, req.game_mode = req.game_mode, to
        return prev
    except Exception:  # noqa: BLE001 — 편의 기능이라 실패하면 설정 모드 그대로 조회
        return None


def _lookup_impl(req: CaptureRequest) -> LookupResponse:
    # Register this press as early as possible (before the blocking cursor
    # query) so an in-flight older lookup notices it on its next loop check.
    # Done even for the override_text fast-path below, so a manual lookup also
    # supersedes a still-running F2 capture.
    _observe_client_seq(req.client_seq)
    winapi_cursor = _get_cursor_pos_winapi()
    print(
        f"[lookup] x={req.x} y={req.y} w={req.width} h={req.height} "
        f"lang={req.lang} game_mode={req.game_mode} mirror_x={req.mirror_x} "
        f"front_cursor=({req.cursor_x},{req.cursor_y}) "
        f"winapi_cursor={winapi_cursor}"
    )
    lang = req.lang if req.lang in ("ko", "en", "ru") else "ko"
    try:
        from tarkov_api import mark_active

        mark_active(lang, req.game_mode)  # 1.3.1 조회에 쓴 조합 = 정기 갱신 대상
    except Exception:  # noqa: BLE001
        pass
    game_mode = req.game_mode if req.game_mode in ("regular", "pve", "pvp-season") else "regular"

    # Direct-name lookup path: skip capture+OCR, use the supplied text.
    # Triggered by 최근 검색 재조회 / 직접 입력 correction submit.
    if req.override_text:
        print(f"[lookup] override_text path - name={req.override_text!r}")
        price = get_item_price(
            req.override_text,
            lang=lang,
            game_mode=game_mode,
            corrections=req.corrections,
        )
        # 이름으로 못 찾았을 때뿐 아니라 '이름이 비슷한 다른 아이템'이 잡혔을 때도 id 로 다시 찾는다
        # (영어 이름 + id 로 한국어 목록을 조회하면 다른 열쇠가 잡히는 일이 있다 — Dorm room 103 → 203 등)
        if req.item_id and price.get("id") != req.item_id:
            from tarkov_api import name_for_id

            alt = name_for_id(lang, game_mode, req.item_id)
            if alt and alt != req.override_text:
                print(f"[lookup] override_text by id - {req.override_text!r} -> {alt!r}")
                price = get_item_price(alt, lang=lang, game_mode=game_mode, corrections=req.corrections)
        return _build_response(req.override_text, price, game_mode, lang=req.lang)

    # Prefer the WinAPI-measured cursor (Python is per-monitor DPI aware,
    # so it shares a coordinate space with mss). Fall back to the value the
    # frontend sent if WinAPI fails for any reason.
    cursor_x = winapi_cursor[0] if winapi_cursor else req.cursor_x
    cursor_y = winapi_cursor[1] if winapi_cursor else req.cursor_y

    # Re-derive primary/mirror/ground capture origins from the trusted cursor
    # position plus the offsets the frontend chose, so they match the same coord
    # system as mss.monitors. (Otherwise DPI mismatch can place us on the wrong
    # screen.)
    if winapi_cursor and req.cursor_x is not None and req.cursor_y is not None:
        offset_x = req.x - req.cursor_x
        offset_y = req.y - req.cursor_y
        primary_x = winapi_cursor[0] + offset_x
        primary_y = winapi_cursor[1] + offset_y
        mirror_x_val = (
            winapi_cursor[0] - offset_x - req.width
            if req.mirror_x is not None
            else None
        )
        if req.ground_x is not None and req.ground_y is not None:
            g_offset_x = req.ground_x - req.cursor_x
            g_offset_y = req.ground_y - req.cursor_y
            ground_x_val = winapi_cursor[0] + g_offset_x
            ground_y_val = winapi_cursor[1] + g_offset_y
        else:
            ground_x_val = ground_y_val = None
    else:
        primary_x, primary_y = req.x, req.y
        mirror_x_val = req.mirror_x
        ground_x_val = req.ground_x
        ground_y_val = req.ground_y

    can_clamp = cursor_x is not None and cursor_y is not None

    # Build the ordered list of capture attempts. Primary (inventory hover,
    # right of cursor) → mirror (left of cursor, opposite-side UI) → ground
    # (small box under crosshair for raid floor items). Inventory hover is
    # the most common case so it's first; ground is the rarer fallback.
    # First attempt that returns a matched item wins.
    attempts: list[tuple[str, int, int, int, int]] = []

    px, py, pw, ph = primary_x, primary_y, req.width, req.height
    if can_clamp:
        px, py, pw, ph = _clamp_to_monitor(px, py, pw, ph, cursor_x, cursor_y)
    attempts.append(("primary", px, py, pw, ph))

    if mirror_x_val is not None:
        mx, my, mw_, mh_ = mirror_x_val, primary_y, req.width, req.height
        if can_clamp:
            mx, my, mw_, mh_ = _clamp_to_monitor(mx, my, mw_, mh_, cursor_x, cursor_y)
        attempts.append(("mirror", mx, my, mw_, mh_))

    if (
        ground_x_val is not None
        and ground_y_val is not None
        and req.ground_width
        and req.ground_height
    ):
        gx, gy, gw, gh = ground_x_val, ground_y_val, req.ground_width, req.ground_height
        if can_clamp:
            gx, gy, gw, gh = _clamp_to_monitor(gx, gy, gw, gh, cursor_x, cursor_y)
        attempts.append(("ground", gx, gy, gw, gh))

    # Inventory-full "공간 부족 (아이템)" notification shows dead-center on screen
    # (at the crosshair), which none of the cursor-relative boxes above — nor
    # the zoom-out rescue below — reach. Add a monitor-center box as the LAST
    # attempt: the loop only gets here when every cursor-relative box missed, so
    # it costs nothing on normal lookups. _capture_and_lookup's
    # unwrap_nospace_item() then pulls the item name out of the "공간 부족 (X)"
    # wrapper read here. Sized generously (a wide line, tolerant of the text
    # sitting a bit above/below true center) — tune with in-game data if needed.
    if can_clamp:
        cbox = _monitor_center_box(cursor_x, cursor_y, 720, 200)  # 높이 200: 띠가 정가운데보다 아래라 160 에선 위가 잘려 못 읽는다
        if cbox is not None:
            attempts.append(("center", *cbox))

    text, price = "", {"name": None}
    # Longest text read across attempts. On a total no-match the response
    # must carry the most informative read — the loop overwrites `text`
    # each attempt, so without this a primary that READ text but didn't
    # match got masked by a blank last attempt (raw_text=""), which both
    # showed the user a false "read nothing" hint and over-counted the
    # "empty" telemetry class the zoom-out rescue was sized against.
    best_text = ""
    # Which attempt produced the reported text: on a match, the matching
    # attempt; on a no-match, the attempt whose text we ended up reporting
    # (best_text's source) — NOT a hardcoded "primary", which would mislabel
    # ground/mirror reads in telemetry.
    attempt_used = "primary"
    # Every string read across ALL attempts, for the single deferred cold-
    # rescue at the end (in-flow probes are cache-only — see _cold_rescue).
    rescue_pool: list[str] = []
    _tm.d = {}
    tip_t0 = time.perf_counter()
    tip_state = _wait_for_tooltip(attempts, req.client_seq)
    tip_ms = round((time.perf_counter() - tip_t0) * 1000)
    print(f"[tooltip] {tip_state} ({tip_ms}ms)")
    _diag_note({"kind": "tooltip_wait", "state": tip_state, "ms": tip_ms})  # 개발 PC 에서만: F2 뒤 툴팁이 뜨기까지 실측

    mon_wh = _cursor_monitor_wh(cursor_x, cursor_y) if can_clamp else None
    # OCR 확대비: 게임 모니터가 4K(세로 2000+)면 글자가 이미 커서 1.0(OCR ~40% 빠름, 정확도 같음 — ocr.py 주석).
    # 상자 크기가 아니라 모니터로 정한다: 상자가 4K 인데 게임이 1440p 인 경우 1.0 은 손해라서.
    ocr_mag = 1.0 if mon_wh and mon_wh[1] >= 2000 else 1.5

    scan_info: dict[str, int] | None = None

    def _tw(resp: LookupResponse) -> LookupResponse:
        resp.tooltip_wait = tip_state
        resp.mon = list(mon_wh) if mon_wh else None
        resp.scan = scan_info
        d = getattr(_tm, "d", None) or {}
        resp.timing = {"w": tip_ms, **{k: round(d.get(k, 0.0) * 1000) for k in ("c", "o", "m")}, "a": int(d.get("a", 0))}
        found = resp.item_name is not None
        if tip_state == "off":
            resp.tip_seen = _tw_seen()
        if found and resp.attempt in ("primary", "mirror") and (tip_state == "waited_none" or (tip_state == "off" and _tw_seen() is False)):
            resp.tip_bg = _tip_bg_level(next((a[1:] for a in attempts if a[0] == resp.attempt), None))
        _tw_learn(tip_state, found, resp.attempt)
        return resp

    # 공유 키(스크린샷 키와 같은 키)로 누른 것인데 툴팁·바닥 이름표가 없다 = 대부분 레이드 중 지도용 스크린샷. 여기서
    # 게임 화면에 OCR 5~6번을 다 돌리면 프레임이 끊기고, 아예 건너뛰면 판정기가 툴팁을 못 보는
    # 화면(1080p, 위 자가 보정 참고)에선 진짜 조회까지 버린다
    # → 가운데 안내 상자·넓은 상자·새 아이템 구제만 빼고 셋(primary·mirror·ground)만 읽는다(OCR 5~6번 → 최대 3번). 판정이 꺼진 PC(off)도
    # 같게. 바닥 상자를 남기는 이유: 바닥 이름표 판정(has_label)도 작은 UI 에선 놓칠 수 있어, 빼면 레이드 중 바닥 아이템 조회가 사라진다.
    shared_lite = False
    if tip_state == "nospace":
        # 공간 부족 띠: 가운데 상자를 맨 앞으로(나머지는 그 뒤 그대로 — 띠가 아니면 nospace_only 라 다음 상자로 넘어간다)
        attempts = [a for a in attempts if a[0] == "center"] + [a for a in attempts if a[0] != "center"]
    if req.shared and tip_state == "off":
        # 판정이 꺼진 PC 는 위 띠 판정을 안 거친다 — 공유 키라도 띠가 보이면 가운데 상자는 남긴다
        try:
            from tooltip_detect import has_nospace_banner
            cb = next((a[1:] for a in attempts if a[0] == "center"), None)
            if cb is not None and has_nospace_banner(capture_region(*cb)):
                tip_state = "nospace"
                attempts = [a for a in attempts if a[0] == "center"] + [a for a in attempts if a[0] != "center"]
        except Exception as e:  # noqa: BLE001
            print(f"[tooltip] nospace check failed: {e!r}")
    if req.shared and tip_state in ("waited_none", "off"):
        shared_lite = True
        attempts = [a for a in attempts if a[0] in ("primary", "mirror", "ground")]
        print(f"[lookup] shared key + {tip_state} - inventory/ground boxes only, no rescue")
    # 자동 조회: 툴팁 판정(peek)이 primary·mirror 만 보고 부른다 → 같은 둘만 읽는다(헛조회·오탐 때 OCR 5~6번 → 2번, 레이드 중 프레임 보호)
    if req.auto:
        shared_lite = True
        attempts = [a for a in attempts if a[0] in ("primary", "mirror")]
        print("[lookup] auto - tooltip boxes only, no rescue")
    for label, ax, ay, aw, ah in attempts:
        if _lookup_superseded(req.client_seq):
            print(f"[lookup] superseded before {label} (seq {req.client_seq}) - aborting")
            return _build_response(best_text, {"name": None}, game_mode, attempt="superseded", lang=req.lang)
        # 커서 주변 상자가 전부 빗나갔다 → 커서 주변에서 툴팁 패널을 직접 찾는다. 가운데 상자보다 먼저 본다: 가운데 상자는 인벤토리가
        # 열려 있으면 화면 가운데의 칸 글자를 읽어 엉뚱한 아이템을 내놓는다(예: 배터리 툴팁인데 Tri-Zip 군장).
        # 공유 키의 스크린샷용 누름(shared_lite)은 가운데 상자가 빠져 있어 여기 오지 않는다.
        if label == "center" and mon_wh and tip_state != "nospace":  # 띠가 보이면 넓게 찾기보다 가운데 띠부터
            try:
                scan_text, scan_price, scan_info = _scan_for_tooltip(
                    cursor_x, cursor_y, mon_wh[1], lang, game_mode, req.corrections, rescue_pool, ocr_mag, req.client_seq,
                )
            except Exception as e:  # noqa: BLE001 — 찾기가 실패해도 다음 단계는 그대로 돈다
                print(f"[scan] failed: {e}")
                scan_text, scan_price = "", {"name": None}
            if scan_price.get("name") is not None:
                return _tw(_build_response(scan_text, scan_price, game_mode, attempt="scan", lang=req.lang))
        try:
            text, price = _capture_and_lookup(
                ax, ay, aw, ah, lang, game_mode, label, req.corrections,
                rescue_pool=rescue_pool, mag=ocr_mag, nospace_only=(label == "center"),
            )
        except Exception as e:  # noqa: BLE001
            # 한 상자의 캡처·OCR 예외(보안 화면·mss 실패 등)가 조회 전체를 500 으로 끝내지 않게
            # 그 상자만 건너뛰고 다음 상자. 전부 실패하면 '못 찾음'으로 끝난다
            print(f"[lookup] {label} capture/ocr failed: {e!r}")
            continue
        # 가운데 상자가 못 맞춘 글자(인벤토리 칸 이름일 수 있음)는 '읽은 글자'로 치지 않는다 — 치면 넓은 상자 재시도(not best_text)가
        # 막히고 실패가 '오독'으로 잡힌다
        if (label != "center" or price.get("name") is not None) and len(text.strip()) > len(best_text):
            best_text = text.strip()
            attempt_used = label
        if price.get("name") is not None:
            attempt_used = label
            break

    # 툴팁 우선: 캡처 칸 안에 툴팁이 없다고 판정됐는데(waited_none) 칸이 무언가를 읽어 아이템을 찾았다면, 칸이
    # 인벤토리 칸의 짧은 이름(Pevko·PACA 등)을 읽었을 수 있다. 커서 옆에 툴팁 패널이
    # 따로 있으면 그걸 읽어 결과를 바꾼다. 판정이 툴팁을 본 조회(present·waited_ok)·바닥·가운데 상자는 그대로. 판정을 끈 PC(off)도
    # 한다 — 판정이 꺼진 PC 에서도 미러 칸이 장비 칸 글자를 읽을 수 있다(그런 PC 는 성공 조회마다 판정 30ms 정도 더).
    if (price.get("name") is not None and tip_state in ("waited_none", "off") and attempt_used in ("primary", "mirror")
            and mon_wh and can_clamp and not _lookup_superseded(req.client_seq)):
        used = next((a[1:] for a in attempts if a[0] == attempt_used), None)
        try:
            alt_text, alt_price, alt_info = _scan_for_tooltip(
                cursor_x, cursor_y, mon_wh[1], lang, game_mode, req.corrections, rescue_pool, ocr_mag, req.client_seq,
                skip_box=used,
            )
        except Exception as e:  # noqa: BLE001 — 찾기가 실패하면 칸이 읽은 결과 그대로
            print(f"[scan] prefer-tooltip check failed: {e}")
            alt_price = {"name": None}
        if alt_price.get("name") is not None:
            print(f"[scan] box read {price.get('name')!r} from a grid cell - tooltip next to the cursor says {alt_price.get('name')!r}")
            alt_info["over"] = 1  # 칸 글자 대신 툴팁으로 바꾼 조회(통계 sco)
            scan_info = alt_info
            return _tw(_build_response(alt_text, alt_price, game_mode, attempt="scan", lang=req.lang))

    # 공유 키 + 툴팁 판정 없음(shared_lite)은 가운데 상자가 빠져 위 반복에서 넓은 범위 찾기가 돌지 않는다 — 그런데 판정은
    # 캡처 상자 안만 보므로, 상자가 툴팁을 놓친 공유 키 사용자는 늘 여기로 온다. 커서 주변에서
    # 툴팁 패널만 찾아 읽는다 — 레이드 스크린샷 누름은 패널이 거의 안 잡혀 캡처 한 번·판정 30ms 정도만 더 든다.
    if price.get("name") is None and shared_lite and mon_wh and can_clamp and not _lookup_superseded(req.client_seq):
        try:
            scan_text, scan_price, scan_info = _scan_for_tooltip(
                cursor_x, cursor_y, mon_wh[1], lang, game_mode, req.corrections, rescue_pool, ocr_mag, req.client_seq,
            )
        except Exception as e:  # noqa: BLE001
            print(f"[scan] failed: {e}")
            scan_text, scan_price = "", {"name": None}
        if scan_price.get("name") is not None:
            return _tw(_build_response(scan_text, scan_price, game_mode, attempt="scan", lang=req.lang))

    # Zoom-out rescue: production telemetry says 78% of failed lookups read
    # NOTHING at all ("empty") — the capture box missed the tooltip entirely
    # (UI-scale / resolution offsets slightly off). When every attempt came
    # back blank, retry ONCE with a box grown around the primary region
    # (60% wider, 2x taller, re-centered) before giving up. Runs only on the
    # total-miss path, so the extra OCR pass costs nothing on normal lookups.
    if price.get("name") is None and not best_text and not shared_lite and not _lookup_superseded(req.client_seq):
        ex = int(primary_x - req.width * 0.3)
        ey = int(primary_y - req.height * 0.5)
        ew = int(req.width * 1.6)
        eh = int(req.height * 2.0)
        try:
            if can_clamp:
                ex, ey, ew, eh = _clamp_to_monitor(ex, ey, ew, eh, cursor_x, cursor_y)
            wide_text, wide_price = _capture_and_lookup(
                ex, ey, ew, eh, lang, game_mode, "wide", req.corrections,
                rescue_pool=rescue_pool, mag=ocr_mag,
            )
        except Exception as e:  # noqa: BLE001 — 위 상자들과 같이, 캡처 실패(보안 화면 등)는 500 이 아니라 '못 찾음'으로
            print(f"[lookup] wide capture/ocr failed: {e!r}")
            wide_text, wide_price = "", {"name": None}
        # Adopt the wide result if it found a name — or at least read SOME
        # text (better diagnostics for the user than a silent blank). Tag the
        # response so telemetry can tell "rescued/read-by-wide" apart from a
        # plain primary read — without the tag, wide adopting text silently
        # moves capture-miss events from the "empty" bucket into "no_match"
        # and the dashboard's misread-vs-misaligned split becomes garbage.
        if wide_price.get("name") is not None or wide_text.strip():
            if wide_price.get("name") is None:
                rescued = _cold_rescue(rescue_pool, lang, game_mode, req.corrections)
                if rescued is not None:
                    return _tw(_build_response(rescued[0], rescued[1], game_mode, attempt="wide", lang=req.lang))
            return _tw(_build_response(wide_text, wide_price, game_mode, attempt="wide", lang=req.lang))

    # Deferred cold-path: one network shot at the best-read strings, for
    # brand-new patch items the (≤10min-stale) catalog cache can't know yet.
    if price.get("name") is None and rescue_pool and not shared_lite and not _lookup_superseded(req.client_seq):
        rescued = _cold_rescue(rescue_pool, lang, game_mode, req.corrections)
        if rescued is not None:
            return _tw(_build_response(rescued[0], rescued[1], game_mode, attempt=attempt_used, lang=req.lang))

    # No match: report the most informative text read across attempts.
    final_text = text if price.get("name") is not None else best_text
    no_match = price.get("name") is None
    try:
        from tarkov_api import catalog_refresh_running
        refreshing = no_match and catalog_refresh_running(lang, game_mode)
    except Exception:  # noqa: BLE001
        refreshing = False
    return _tw(_build_response(final_text, price, game_mode, attempt=attempt_used, lang=req.lang,
                           catalog_refreshing=refreshing, game_updated_hours=_recent_game_update_hours()))


# ─── Quest tracker endpoints ─────────────────────────────────────────
# All localhost-only (FastAPI binds to 127.0.0.1), no auth needed.

class QuestPathRequest(BaseModel):
    path: str = ""  # empty string clears the override → back to auto-detect


class QuestEnabledRequest(BaseModel):
    enabled: bool


class QuestResetRequest(BaseModel):
    # None  -> wipe both modes (post-wipe / pre-1.0.10 migration cleanup)
    # "pvp" -> wipe only PVP state, keep PVE intact
    # "pve" -> wipe only PVE state, keep PVP intact
    # Practical use: users who only played one mode before the per-mode
    # tracker landed; legacy state was copied into BOTH modes during migration
    # and the unused mode needs to be cleared to remove fake progress.
    game_mode: str | None = None
    # True -> WIPE RESET: also ignore log events from before this moment, so
    # old logs can't resurrect pre-wipe progress. For EFT wipes/season resets.
    # A later plain reset (from_now=False) clears the watermark again (undo).
    from_now: bool = False


@app.get("/hideout/stations")
def hideout_stations(lang: str = "en") -> list:
    """Return [{id, name, maxLevel}] for all hideout stations.
    Used by the frontend settings panel so users can set their current
    upgrade level per station (to dim already-completed rows on the card)."""
    return get_station_list(lang)


@app.get("/radar")
def radar_state(lang: str = "ko", game_mode: str = "regular", map: str | None = None, full: bool = False,
                story: str | None = None, glang: str | None = None, oat: float | None = None,
                request: Request = None) -> dict:
    """레이더(미니맵 1단계): 가장 최근 좌표 스크린샷 + 게임 로그로 판정한 맵 + 그 맵의 탈출구·트랜짓·
    진행 중 퀘스트 목표까지의 거리·상대 각도·높이 차. 게임 메모리는 읽지 않는다(radar.py 참고).
    앱이 1초마다 부르므로 지도 데이터는 스크린샷이 새로울 때나 사용자가 직접 열 때(full)만 받는다."""
    out = get_radar().state(lang=lang, game_mode=game_mode, map_override=map or None, full=full, story=story or None,
                            game_lang=glang or None, o_at=oat)  # oat = 게임에서 O 를 누른 시각(탈출구 목록 사진 판정)
    psig = get_radar().party_show_sig()
    if psig:
        out["party_sig"] = psig  # 가벼운 응답에도 — 앱이 보낸 파티원 퀘스트 목록을 엔진이 아직 갖고 있는지
    sc = _take_site_counts(request)
    return {**out, "site": sc} if sc else out


@app.get("/radar/keyspawns")
def radar_keyspawns(item_id: str, lang: str = "ko", game_mode: str = "regular", map: str | None = None) -> dict:
    """열쇠가 바닥에 나올 수 있는 자리(tarkov.dev 맵 문서 lootLoose) — 지금 맵 자리(거리·방향)와 다른 맵별 개수. 열쇠가 아니면 reason."""
    return get_radar().key_spawns(item_id, lang, game_mode, map_slug=map)


@app.get("/radar/keylocks")
def radar_keylocks(item_id: str, lang: str = "ko", game_mode: str = "regular") -> dict:
    """시세로 조회한 아이템이 열쇠면 지금 맵에서 그 열쇠로 여는 잠긴 문·트렁크(거리·방향). 아니면 locks 빈 목록."""
    return get_radar().key_locks(item_id, lang, game_mode)


@app.get("/radar/keyquests")
def radar_keyquests(item_id: str, lang: str = "ko", game_mode: str = "regular") -> dict:
    """조회한 열쇠가 퀘스트에 필요한지 — {state, quests[{…, task_status_by_mode, faction}]}. 카드의 판정 줄과 '퀘스트에 필요' 목록에 쓴다."""
    from radar import key_quest_info, story_auto_quests
    out = key_quest_info(item_id, lang, game_mode)
    if not out["quests"]:
        return out
    tracker = get_tracker()
    on = tracker.is_enabled()
    status: dict[str, dict] = {}
    for m, name in (("pvp", "regular"), ("pve", "pve"), ("season", "season")):
        st = dict(tracker.all_status(name)) if on else {}
        try:
            import manual_quests

            for q in manual_quests.get(m):
                st.setdefault(q, "started")
        except Exception:  # noqa: BLE001
            pass
        status[m] = st
    story: dict[str, set] = {}
    if on and any(q["story"] for q in out["quests"]):  # 스토리는 상태 기록이 없어 '진행 중'만 로그로 추정한다
        cur = "pve" if game_mode == "pve" else "season" if game_mode == "pvp-season" else "pvp"
        story[cur] = set(story_auto_quests(game_mode))
    qf = faction.quest_factions()
    for q in out["quests"]:
        by = {m: (("started" if q["story"] in story.get(m, ()) else None) if q["story"] else st.get(q["id"] or "")) for m, st in status.items()}
        q.update({"task_status_by_mode": by, "faction": qf.get(q["id"] or ""), "count": None, "fir": False,
                  "task_status": by["pve" if game_mode == "pve" else "season" if game_mode == "pvp-season" else "pvp"],
                  "alternatives": len(q["alts"]) + 1 if q["need"] == "any" else 1})
    return out


@app.get("/radar/map")
def radar_map(map: str, lang: str = "ko", game_mode: str = "regular") -> dict:
    """전체 지도(2단계)용 정적 좌표: 탈출구·트랜짓·위험 구역(윤곽)·잠긴 문·상자·스폰·고정 무기·스위치.
    tarkov.dev API 좌표만 쓴다(SVG 지도 없음). 맵·언어별 캐시."""
    from radar import map_features
    doc = map_features(map, lang, game_mode if game_mode in ("pve", "pvp-season") else "regular")  # 보스·광신도는 모드별, 시즌은 그 모드에만 있는 탈출구도
    if doc is None:
        raise HTTPException(status_code=404, detail="unknown_map")
    return doc


@app.get("/radar/mapimg")
def radar_map_image(map: str, layer: str | None = None):
    """전체 지도 배경 그림(tarkov.dev SVG, CC BY-NC-SA 4.0 · 비영리·출처 표기). 사이드카가 7일 캐시해 되돌려준다.
    layer = 층 그룹 id(td_maps.json layers[].g) — 그 층만 켜고 바탕은 흐리게. 없으면 바탕(지상)만."""
    from fastapi.responses import Response
    from radar import map_image_bytes
    got = map_image_bytes(map, layer or None)  # SVG 맵은 SVG, 타일 맵(연구소·미궁·쇄빙선)은 이어 붙인 PNG
    if got is None:
        raise HTTPException(status_code=404, detail="no_map_image")
    data, mime = got
    # 밖에서 받은 SVG 를 엔진 출처로 돌려주므로, 주소를 직접 열어도 그 안 스크립트가 엔진 출처로 못 돌게
    # sandbox. 앱은 SVG <image href> 로만 그려 원래 스크립트가 안 돌고 이 헤더의 영향도 없다.
    return Response(content=data, media_type=mime, headers={"Cache-Control": "public, max-age=86400",
                                                            "Content-Security-Policy": "sandbox",
                                                            "X-Content-Type-Options": "nosniff"})


class HideoutSyncRequest(BaseModel):
    """앱 프런트가 설정에서 고른 은신처 단계 {station_id: level}. 사이트 연동(/progress)에 같이 실어 준다."""
    levels: dict[str, int] = {}
    # 앱이 지금 쓰는 퀘스트 서버(pvp/pve/season). 가이드 사이트가 처음 연동할 때 사이트 기본값(PVP) 대신 이걸 따른다(1.2.6~).
    mode: str | None = None
    # 앱 설정의 진영('auto'|'BEAR'|'USEC'). 수동으로 고른 진영을 가이드 사이트(/progress faction)도 따르게 한다.
    faction: str | None = None


_hideout_levels_cache: dict[str, int] | None = None


def _hideout_levels_path():
    from quest_tracker import _state_dir

    return _state_dir() / "hideout_levels.json"


def _load_hideout_levels() -> dict[str, int]:
    global _hideout_levels_cache
    if _hideout_levels_cache is None:
        try:
            _hideout_levels_cache = {str(k): int(v) for k, v in json.loads(_hideout_levels_path().read_text(encoding="utf-8-sig")).items()}
        except Exception:  # noqa: BLE001 — 없거나 깨졌으면 빈 값
            _hideout_levels_cache = {}
    return _hideout_levels_cache


_app_mode_cache: str | None = None


def _app_mode_path():
    from quest_tracker import _state_dir

    return _state_dir() / "app_quest_mode.json"


def _load_app_mode() -> str | None:
    """앱이 마지막으로 알려 준 퀘스트 서버. 사이드카만 다시 떠도(앱은 그대로) 기억하도록 파일에도 둔다."""
    global _app_mode_cache
    if _app_mode_cache is None:
        try:
            v = json.loads(_app_mode_path().read_text(encoding="utf-8-sig")).get("mode")
            _app_mode_cache = v if v in ("pvp", "pve", "season") else ""
        except Exception:  # noqa: BLE001 — 없거나 깨졌으면 모름
            _app_mode_cache = ""
    return _app_mode_cache or None


_app_stats_cache: int | None = None
_app_stats_loaded = False


def _app_stats_path():
    from quest_tracker import _state_dir

    return _state_dir() / "app_stats.json"


def _load_app_stats() -> int | None:
    """화면이 마지막으로 알려 준 익명 통계 설정 — 1 켜짐·0 꺼짐·None 모름. 사이드카만 다시 떠도 기억하게 파일에도 둔다."""
    global _app_stats_cache, _app_stats_loaded
    if not _app_stats_loaded:
        try:
            v = json.loads(_app_stats_path().read_text(encoding="utf-8-sig")).get("on")
            _app_stats_cache = (1 if v else 0) if isinstance(v, bool) else None
        except Exception:  # noqa: BLE001 — 없거나 깨졌으면 모름
            _app_stats_cache = None
        _app_stats_loaded = True
    return _app_stats_cache


_app_faction_cache: str | None = None


def _app_faction_path():
    from quest_tracker import _state_dir

    return _state_dir() / "app_faction.json"


def _load_app_faction() -> str | None:
    """앱 설정에서 직접 고른 진영('BEAR'|'USEC'). '자동'이거나 없으면 None."""
    global _app_faction_cache
    if _app_faction_cache is None:
        try:
            v = json.loads(_app_faction_path().read_text(encoding="utf-8-sig")).get("faction")
            _app_faction_cache = v if v in faction.FACTIONS else ""
        except Exception:  # noqa: BLE001 — 없거나 깨졌으면 자동
            _app_faction_cache = ""
    return _app_faction_cache or None


@app.post("/sync/hideout", dependencies=[Depends(_reject_foreign_origin)])
def sync_hideout(req: HideoutSyncRequest) -> dict:
    global _hideout_levels_cache, _app_mode_cache, _app_faction_cache
    levels = {str(k): int(v) for k, v in (req.levels or {}).items() if int(v) > 0}
    _hideout_levels_cache = levels
    try:
        p = _hideout_levels_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(p, json.dumps(levels))
    except Exception as ex:  # noqa: BLE001
        print(f"[sync] hideout levels save failed: {ex}")
    if req.mode:
        m = _normalize_request_mode(req.mode)
        if m != _load_app_mode():
            _app_mode_cache = m
            try:
                atomic_write_text(_app_mode_path(), json.dumps({"mode": m}))
            except Exception as ex:  # noqa: BLE001
                print(f"[sync] app mode save failed: {ex}")
    if req.faction is not None:
        f = req.faction if req.faction in faction.FACTIONS else ""
        if (f or None) != _load_app_faction():
            _app_faction_cache = f
            try:
                atomic_write_text(_app_faction_path(), json.dumps({"faction": f or "auto"}))
            except Exception as ex:  # noqa: BLE001
                print(f"[sync] app faction save failed: {ex}")
    return {"ok": True, "count": len(levels), "mode": _load_app_mode(), "faction": _load_app_faction()}


@app.get("/progress")
def progress(game_mode: str | None = None, request: Request = None) -> dict:
    """가이드 사이트용 진행도 요약 — 게임 로그에서 읽은 퀘스트 상태(모드별) + 앱 설정의 은신처 단계.
    읽기 전용이고 화면 내용은 전혀 들어 있지 않다. CORS 는 _ProgressCORS 가 이 경로에만 붙인다."""
    _count_site(request, "syc")
    # 사이트 출처의 진행도 읽기 = 사이트와 연동함 → 마지막 연동 시각 기록(연동한 설치는 앱이 통계를 꺼 두었어도 보내는 근거).
    # 이 PC 안에만 두고 밖으로 보내지 않는다
    if request is not None and _SITE_ORIGIN_RE.match(request.headers.get("origin") or ""):
        _mark_site_link()
    tracker = get_tracker()
    # game_mode 없음·"auto" = 앱이 지금 쓰는 서버(사이트 첫 연동용). 앱이 아직 안 알려 줬으면 예전처럼 PVP.
    if game_mode in (None, "", "auto"):
        mode, mode_source = (_load_app_mode() or "pvp"), "app"
    else:
        mode, mode_source = _normalize_request_mode(game_mode), "request"
    st = dict(tracker.all_status(mode))
    # 손으로 '진행 중' 표시한 퀘스트도 진행 중으로(로그에 상태가 없을 때만). started_manual 에 따로 알린다
    import manual_quests

    from quest_tracker import _normalize_request_mode as _qt_mode

    manual_live = sorted(q for q in manual_quests.get(_qt_mode(mode)) if q not in st)
    for q in manual_live:
        st[q] = "started"
    by = {"completed": [], "started": [], "failed": []}
    for qid, status in st.items():
        if status in by:
            by[status].append(qid)
    # 게임 로그 폴더를 찾았는가 — 못 찾으면 완료 목록이 비어 있어도 '연동 성공'처럼 보이므로 사이트가 경고를 띄운다
    try:
        import quest_tracker as qt
        _inst = tracker._effective_install_path()
        log_ok = bool(_inst) and bool(qt._list_log_folders(_inst))
    except Exception:  # noqa: BLE001
        log_ok = False
    return {
        "ok": True,
        "log_ok": log_ok,
        "mode": mode,
        "mode_source": mode_source,
        "app_mode": _load_app_mode(),
        "started_manual": manual_live,
        # PMC 진영('BEAR'|'USEC'|None) — 가이드가 반대 진영 전용 퀘스트를 거르는 데 쓴다. 앱 설정에서 직접 고른 진영이
        # 있으면 그것(manual), 없으면 이 모드의 진영 전용 퀘스트(34개) 기록으로 추정(auto), 근거 없으면 None.
        "faction": _load_app_faction() or faction.detect(st),
        "faction_source": "manual" if _load_app_faction() else ("auto" if faction.detect(st) else None),
        "enabled": tracker.is_enabled(),
        "quest_count": len(st),
        **by,
        "hideout": _load_hideout_levels(),
        "gunsmith": gunsmith.status().get("updated") or None,
        "promo_used": sorted(_load_promo_used().keys()),  # 가이드 프로모 페이지에서 '등록함'으로 체크한 코드(계정 1회 등록이라 PC 공용)
        "story": _story_started(mode),  # 메인 스토리 — 로그로 추정한 '시작했고 아직 남은' 챕터(가이드 사이트 표시용)
    }


def _story_started(mode: str) -> dict:
    """{"started": [챕터 slug…]} — 게임 출력 로그 경고로 추정(story_progress): 시작했고 아직 안 받은 하위 퀘스트가 남은 챕터.
    목표 하나하나를 끝냈는지는 게임이 로그에 남기지 않아 모른다. 로그를 못 읽으면 빈 목록. 이 PC 안에서만 쓰인다(읽기 전용)."""
    try:
        from radar import story_auto_quests

        return {"started": sorted(story_auto_quests(mode))}
    except Exception as e:  # noqa: BLE001
        print(f"[progress] story started failed: {e!r}")
        return {"started": []}


# ── 프로모 코드 '등록함' 체크 ──────────────────────────────────────
# 가이드 /guide/promo/ 의 체크 상태를 이 PC(앱 상태 폴더)에 저장해, 브라우저를 바꿔도 같은 체크가 보이게 한다.
# 계정당 1회 등록이라 사용자 단위로 들고 있으면 되고, 화면·개인정보는 들어 있지 않다(코드 문자열뿐).
class PromoUsedRequest(BaseModel):
    used: list[str] = []


_PROMO_CODE_RE = re.compile(r"^[A-Z0-9_-]{3,24}$")
_promo_used_cache: dict[str, int] | None = None


def _promo_used_path():
    from quest_tracker import _state_dir

    return _state_dir() / "promo_used.json"


def _load_promo_used() -> dict[str, int]:
    global _promo_used_cache
    if _promo_used_cache is None:
        try:
            _promo_used_cache = {str(k): int(v) for k, v in json.loads(_promo_used_path().read_text(encoding="utf-8-sig")).items()
                                 if _PROMO_CODE_RE.match(str(k))}
        except Exception:  # noqa: BLE001 — 없거나 깨졌으면 빈 값
            _promo_used_cache = {}
    return _promo_used_cache


def _reject_foreign_site_origin(request: Request) -> None:
    """/progress/promo 전용: 가이드 사이트·로컬 검증 출처·앱 자체(Origin 없음/허용 목록)만 쓴다."""
    origin = request.headers.get("origin")
    if origin and not (_SITE_ORIGIN_RE.match(origin) or _allowed_origin.match(origin)):
        raise HTTPException(status_code=403, detail="forbidden_origin")


@app.post("/progress/promo", dependencies=[Depends(_reject_foreign_site_origin)])
def progress_promo(req: PromoUsedRequest, request: Request = None) -> dict:
    """가이드가 보낸 '등록함' 코드 전체 목록으로 교체한다(체크 해제도 반영). 응답은 저장된 목록."""
    _count_site(request, "syw")
    global _promo_used_cache
    now = int(time.time() * 1000)
    old = _load_promo_used()
    new: dict[str, int] = {}
    for c in req.used[:200]:
        code = str(c).strip().upper()
        if _PROMO_CODE_RE.match(code):
            new[code] = old.get(code) or now
    _promo_used_cache = new
    try:
        atomic_write_text(_promo_used_path(), json.dumps(new, ensure_ascii=False))
    except Exception as ex:  # noqa: BLE001
        print(f"[sync] promo_used save failed: {ex}")
    return {"ok": True, "promo_used": sorted(new.keys())}


# ── 메인 스토리: 가이드 사이트 체크 → 지도에서 끝낸 목표 숨기기 (story_site.py) ──
class StorySiteRequest(BaseModel):
    v: int = 1
    chapter: str | None = None
    done: list[str] = []
    game_mode: str | None = None
    lang: str | None = None
    clear: bool = False  # 앱 지도 패널의 '다시 보이기'


# ── 데이터 백업 ─────────────────────────────────────────────
# 사이트(구글 로그인)가 같은 PC 앱의 데이터를 백업·복원한다. 엔진은 앱과 사이트 사이에서 메모리에만 들고 있는다(디스크·외부 요청 없음).
#   사이트 출처만: GET /backup/export · POST /backup/import · GET /backup/import/status
#   앱 출처만:     POST /backup/snapshot · GET /backup/pending · POST /backup/pending/resolve
# 무엇을 백업하는지(허용 목록)는 앱(src/backup.ts)이 정한다 — 앱이 올린 것만 내보내고, 복원도 앱이 허용 목록으로 걸러 적용한다.
_BACKUP_MAX = 200 * 1024
_BACKUP_MAX_KEYS = 400
_backup_lock = threading.Lock()
_backup_snapshot: dict | None = None  # {"app_version", "install_id", "at", "data"}
_backup_pending: dict | None = None  # 사이트가 보낸 복원 1개 {"saved_at", "app_version", "install_id", "data"}
_backup_state = "none"  # none | pending | applied | rejected


def _require_site_origin(request: Request) -> None:
    origin = request.headers.get("origin") or ""
    if not _SITE_ORIGIN_RE.match(origin):
        raise HTTPException(status_code=403, detail="forbidden_origin")


def _require_app_origin(request: Request) -> None:
    """앱 웹뷰(tauri.localhost) 또는 Origin 없는 로컬 호출만. 사이트·남의 출처는 막는다.
    앱 출처 규칙(_ALLOWED_ORIGIN_RE)은 개발용 localhost:<포트> 도 받으므로, 사이트 시험 출처(localhost:8099)는 따로 막는다."""
    origin = request.headers.get("origin")
    if origin and (not _allowed_origin.match(origin) or _SITE_ORIGIN_RE.match(origin)):
        raise HTTPException(status_code=403, detail="forbidden_origin")


@app.post("/donor/register", dependencies=[Depends(_require_app_origin)])
def donor_register() -> dict:
    """후원 창을 열 때(앱 화면만) — 송금 메모용 확인 코드를 확인 서버에 한 번 등록하고 이 설치의 후원 확인을 시작한다."""
    import donor_check

    r = donor_check.register(_ident())
    return {**r, **donor_check.status(_ident())}


@app.get("/donor/status", dependencies=[Depends(_require_app_origin)])
def donor_status() -> dict:
    """후원 창 표시용 — {approved, waiting, lic_exp}. 서버에 묻지 않는다."""
    import donor_check

    return donor_check.status(_ident())


def _backup_data(raw) -> dict[str, str] | None:
    if not isinstance(raw, dict) or len(raw) > _BACKUP_MAX_KEYS:
        return None
    out = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not isinstance(v, str) or len(k) > 80:
            return None
        out[k] = v
    return out


def _backup_progress(raw) -> dict | None:
    """진행도 백업에서 복원에 쓰는 칸만 남긴다(모드·완료 퀘스트·은신처·진영·프로모). 형식이 틀리면 None."""
    if not isinstance(raw, dict):
        return None
    lst = lambda v, n: [x for x in v if isinstance(x, str) and 0 < len(x) <= 64][:n] if isinstance(v, list) else []
    hid = raw.get("hideout")
    return {
        "mode": raw.get("mode") if raw.get("mode") in ("pvp", "pve", "season") else None,
        "completed": lst(raw.get("completed"), 3000),
        "hideout": {str(k)[:64]: v for k, v in hid.items() if isinstance(v, int)} if isinstance(hid, dict) else {},
        "faction": raw.get("faction") if raw.get("faction") in ("BEAR", "USEC") else None,
        "faction_source": raw.get("faction_source") if raw.get("faction_source") in ("manual", "auto") else None,
        "promo_used": lst(raw.get("promo_used"), 200),
    }


async def _read_json_capped(request: Request):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > _BACKUP_MAX:
        raise HTTPException(status_code=413, detail="too_large")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > _BACKUP_MAX:
            raise HTTPException(status_code=413, detail="too_large")
    try:
        return json.loads(body.decode("utf-8") or "null")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="bad_json") from None


def _pending_view() -> dict | None:
    p = _backup_pending
    return dict(p) if p else None


@app.get("/backup/export", dependencies=[Depends(_require_site_origin)])
def backup_export(request: Request = None) -> dict:
    with _backup_lock:
        snap = _backup_snapshot
    if not snap:
        return {"ok": False, "reason": "not_ready"}
    _count_site(request, "bkx")
    idn = _ident()
    # 공식 빌드 확인 표식(사이트가 백업 저장 때 같이 보냄) — 스냅샷의 설치 번호와 같은 번호로 만든 값일 때만
    bp = idn.get("bp", "") if idn.get("iid") and idn.get("iid") == snap.get("install_id") else ""
    return {"ok": True, "v": 1, **snap, "bp": bp}


@app.post("/backup/import", dependencies=[Depends(_require_site_origin)])
async def backup_import(request: Request) -> dict:
    global _backup_pending, _backup_state
    j = await _read_json_capped(request)
    if not isinstance(j, dict) or j.get("v") != 1:
        raise HTTPException(status_code=400, detail="bad_backup")
    # data = 설정 백업(1.3.6~), progress = 진행도 백업(/progress 응답 그대로 — 1.3.6 전 사이트 백업은 이것만). 하나는 있어야 한다.
    data = _backup_data(j.get("data")) if j.get("data") is not None else None
    if j.get("data") is not None and data is None:
        raise HTTPException(status_code=400, detail="bad_backup")
    prog = _backup_progress(j.get("progress"))
    if data is None and prog is None:
        raise HTTPException(status_code=400, detail="bad_backup")
    iid = j.get("install_id")
    with _backup_lock:
        _backup_pending = {
            "saved_at": j.get("saved_at") if isinstance(j.get("saved_at"), (int, float)) else None,
            "app_version": str(j.get("app_version") or "")[:16],
            "install_id": iid if isinstance(iid, str) and re.fullmatch(r"[0-9a-fA-F-]{36}", iid) else None,
            "data": data,
            "progress": prog,
        }
        _backup_state = "pending"
    _count_site(request, "bki")
    return {"ok": True, "pending": True}


@app.get("/backup/import/status", dependencies=[Depends(_require_site_origin)])
def backup_import_status() -> dict:
    with _backup_lock:
        return {"state": _backup_state}


@app.post("/backup/snapshot", dependencies=[Depends(_require_app_origin)])
async def backup_snapshot(request: Request) -> dict:
    global _backup_snapshot
    j = await _read_json_capped(request)
    data = _backup_data(j.get("data")) if isinstance(j, dict) else None
    if data is None:
        raise HTTPException(status_code=400, detail="bad_snapshot")
    iid = j.get("install_id")
    with _backup_lock:
        _backup_snapshot = {
            "app_version": str(j.get("app_version") or "")[:16],
            "install_id": iid if isinstance(iid, str) and len(iid) <= 64 else None,
            "at": int(time.time() * 1000),
            "data": data,
        }
        return {"ok": True, "pending": _pending_view()}


@app.get("/backup/pending", dependencies=[Depends(_require_app_origin)])
def backup_pending() -> dict:
    with _backup_lock:
        return {"pending": _pending_view()}


class BackupResolve(BaseModel):
    accept: bool


# /site/id 는 쓰는 곳(사이트 연동 설계)이 정해질 때까지 끈다 — 꺼져 있으면 없는 경로처럼 404.
# 사이트 페이지 안의 다른 스크립트가 설치 번호를 읽지 못하게. 켜는 판에서만 True.
SITE_ID_ON = False


def _read_install_id() -> str | None:
    """앱(Rust)이 만든 이 PC 의 설치 번호 — %PROGRAMDATA%\\TarkovPriceOverlay\\install_id. 없거나 형식이 틀리면 None."""
    from pathlib import Path

    base = os.environ.get("ProgramData") or os.environ.get("PROGRAMDATA")
    if not base:
        return None
    try:
        v = (Path(base) / "TarkovPriceOverlay" / "install_id").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return v if re.fullmatch(r"[0-9a-fA-F-]{36}", v) else None


@app.get("/site/id", dependencies=[Depends(_require_site_origin)])
def site_id() -> dict:
    """가이드 사이트가 같은 PC 앱의 설치 번호를 읽는다(사이트에서 한 일과 이 앱을 잇는 데 쓴다). 사이트 출처만."""
    if not SITE_ID_ON:
        raise HTTPException(status_code=404, detail="Not Found")
    iid = _read_install_id()
    return {"ok": bool(iid), "id": iid}


@app.post("/backup/pending/resolve", dependencies=[Depends(_require_app_origin)])
def backup_resolve(req: BackupResolve) -> dict:
    global _backup_pending, _backup_state
    with _backup_lock:
        if not _backup_pending:
            return {"ok": False, "reason": "none"}
        _backup_pending = None
        _backup_state = "applied" if req.accept else "rejected"
        return {"ok": True, "state": _backup_state}


@app.post("/progress/story", dependencies=[Depends(_reject_foreign_site_origin)])
def progress_story(req: StorySiteRequest, request: Request = None) -> dict:
    _count_site(request, "syw")
    import story_site
    from radar import story_doc
    doc = story_doc()
    if req.clear:  # 앱 '다시 보이기' — 스위치와 상관없이 늘 지울 수 있게
        story_site.clear()
        return {"ok": True, "done": 0, "hidden": 0}
    if not story_site.sync_on():
        raise HTTPException(status_code=403, detail="story_sync_off")
    known = {c.get("id") for c in doc.get("chapters") or []}
    saved = story_site.save(req.chapter, req.done, known)
    marks = {m.get("id") for m in doc.get("marks") or []}
    return {"ok": True, "done": len(saved["done"]), "hidden": len(marks & set(saved["done"])), "chapter": saved["chapter"]}


# 파티원 진행 퀘스트로 '같이 할 맵' 추천 — 목록은 파티 Worker 가 중계만 하고, 계산은 여기서(퀘스트→맵 자료가 여기 있다).
_QUEST_ID_RE = re.compile(r"^[0-9a-f]{24}$")


class PartyQuestsRequest(BaseModel):
    game_mode: str = "regular"
    lang: str = "ko"
    members: list[dict] = []  # [{mid, s: [퀘스트 id]}] — 같은 모드 파티원만


@app.get("/radar/partyquests/mine")
def radar_partyquests_mine(game_mode: str = "regular") -> dict:
    """파티에 보낼 내 목록 {m, s} — 진행 중이고 지도 목표가 있는 퀘스트 id(최대 60)."""
    return get_radar().my_map_quests(game_mode)


@app.post("/radar/partyquests", dependencies=[Depends(_reject_foreign_origin)])
def radar_partyquests(req: PartyQuestsRequest) -> dict:
    lang = req.lang if req.lang in ("ko", "en", "ru", "zh") else "en"
    members = [{"mid": str(m.get("mid") or "")[:40], "s": [x for x in (m.get("s") or [])[:60] if isinstance(x, str) and _QUEST_ID_RE.match(x)]}
               for m in (req.members or [])[:5] if isinstance(m, dict)]
    return get_radar().party_quests(members, lang, req.game_mode)


class PartyShowRequest(BaseModel):
    m: str = "regular"  # 내 목록의 모드(regular·pve) — 앱이 같은 모드 파티원만 추려 보낸다
    members: list[dict] = []  # [{mid, s: [퀘스트 id]}] · 빈 목록 = 지도에서 지움
    sig: str = ""  # 앱이 붙인 표식 — /radar 응답의 party_sig 로 돌려줘 엔진이 다시 떴을 때 앱이 다시 보내게 한다


@app.post("/radar/partyquests/show", dependencies=[Depends(_reject_foreign_origin)])
def radar_partyquests_show(req: PartyShowRequest) -> dict:
    """파티원만 하는 퀘스트를 내 지도에도 그리게 그 목록을 엔진에 알려 둔다(메모리에만)."""
    members = [{"mid": str(m.get("mid") or "")[:40], "s": [x for x in (m.get("s") or [])[:60] if isinstance(x, str) and _QUEST_ID_RE.match(x)]}
               for m in (req.members or [])[:5] if isinstance(m, dict)]
    return get_radar().set_party_show(req.m, members, req.sig)


class RadarFolderRequest(BaseModel):
    path: str = ""  # 빈 문자열 = 자동 탐색으로 되돌리기


@app.get("/radar/folder")
def radar_folder() -> dict:
    """레이더가 보는 스크린샷 폴더: 현재 폴더·출처(auto/manual)·자동 탐색 결과."""
    return get_radar().folder_info()


@app.post("/radar/folder", dependencies=[Depends(_reject_foreign_origin)])
def radar_folder_set(req: RadarFolderRequest) -> dict:
    """사용자가 스크린샷 폴더를 직접 지정(문서 폴더를 옮긴 PC 등). 없는 폴더면 400."""
    try:
        return get_radar().set_folder(req.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/radar/folder/open", dependencies=[Depends(_reject_foreign_origin)])
def radar_folder_open() -> dict:
    """레이더가 보는 스크린샷 폴더를 탐색기로 연다(설정 › 폴더 열기). 폴더가 없으면 404."""
    folder = get_radar().folder_info().get("folder")
    if not folder or not os.path.isdir(folder):
        raise HTTPException(status_code=404, detail="screenshot folder not found")
    try:
        os.startfile(folder)  # type: ignore[attr-defined]  # Windows 전용
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"ok": True, "folder": folder}


class RadarPruneRequest(BaseModel):
    keep: int = 0  # 0 = 자동 정리 끔, N = 좌표 스크린샷을 최신 N장만 남김(나머지는 휴지통)


@app.post("/radar/prune", dependencies=[Depends(_reject_foreign_origin)])
def radar_prune_set(req: RadarPruneRequest) -> dict:
    """레이더용 스크린샷 자동 정리 설정. 장당 5~7MB라 F2를 자주 누르면 하루 1GB를 넘긴다."""
    try:
        return get_radar().set_prune(req.keep)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── 지도 자료 보내기(선택·기본 꺼짐) — 사용자가 켠 경우에만 앱이 부른다. 내용·형식은 map_share.py
@app.get("/mapshare/preview")
def mapshare_preview() -> dict:
    import map_share

    return map_share.preview()


class MapShareSend(BaseModel):
    force: bool = False  # True = 설정의 '지금 보내기'(간격 무시)


class AppIdent(BaseModel):
    iid: str = ""
    ver: str = ""
    bp: str = ""
    anon: str = ""
    bp_anon: str = ""
    lp: str = ""  # 후원 확인 처음 묶기 전용 증명 — donor_check /check 에만 붙인다(/health 등 사이트로 안 냄)


@app.post("/app/ident", dependencies=[Depends(_require_app_origin)])
def app_ident(req: AppIdent) -> dict:
    clean = {k: str(getattr(req, k) or "")[:64] for k in ("iid", "ver", "bp", "anon", "bp_anon", "lp")}
    with _app_ident_lock:
        _app_ident.clear()
        _app_ident.update(clean)
    return {"ok": True}


_site_link_ts: float | None = None
_site_link_loaded = False
SITE_LINK_WRITE_SEC = 3600  # 사이트가 자주 물어도 파일은 1시간에 한 번만 다시 쓴다


def _site_link_path():
    from quest_tracker import _state_dir

    return _state_dir() / "site_link.json"


def _load_site_link() -> float | None:
    """이 PC 가 가이드 사이트와 마지막으로 연동한 시각(초). 없으면 None. 사이드카만 다시 떠도 기억하게 파일에 둔다."""
    global _site_link_ts, _site_link_loaded
    if not _site_link_loaded:
        try:
            v = json.loads(_site_link_path().read_text(encoding="utf-8-sig")).get("ts")
            _site_link_ts = float(v) if isinstance(v, (int, float)) and v > 0 else None
        except Exception:  # noqa: BLE001 — 없거나 깨졌으면 연동 기록 없음
            _site_link_ts = None
        _site_link_loaded = True
    return _site_link_ts


def _mark_site_link(now: float | None = None) -> None:
    global _site_link_ts, _site_link_loaded
    now = time.time() if now is None else now
    prev = _load_site_link()
    if prev is not None and 0 <= now - prev < SITE_LINK_WRITE_SEC:
        return
    _site_link_ts, _site_link_loaded = now, True
    try:
        p = _site_link_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(p, json.dumps({"ts": now}))
    except Exception as ex:  # noqa: BLE001
        print(f"[app] site link save failed: {ex}")


@app.get("/app/site-link", dependencies=[Depends(_require_app_origin)])
def app_site_link_get() -> dict:
    """화면이 '마지막 사이트 연동 시각'을 읽는다(통계를 꺼 두었어도 연동한 적이 있으면 보냄 — reportEvent)."""
    return {"ts": _load_site_link()}


@app.post("/app/site-link", dependencies=[Depends(_require_app_origin)])
def app_site_link_post() -> dict:
    """앱의 '사이트 연동하기'(진행도를 실어 가이드 열기)가 성공했을 때 화면이 알린다."""
    _mark_site_link()
    return {"ts": _load_site_link()}


class AppStats(BaseModel):
    on: bool


@app.post("/app/stats", dependencies=[Depends(_require_app_origin)])
def app_stats(req: AppStats) -> dict:
    """화면이 시작 때·설정에서 통계를 켜고 끌 때 알린다(같은 PC 안 요청). 사이트 출처 /health 의 stats 로만 쓴다."""
    global _app_stats_cache, _app_stats_loaded
    v = 1 if req.on else 0
    if v != _load_app_stats():
        _app_stats_cache, _app_stats_loaded = v, True
        try:
            p = _app_stats_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(p, json.dumps({"on": bool(req.on)}))
        except Exception as ex:  # noqa: BLE001
            print(f"[app] stats flag save failed: {ex}")
    return {"ok": True, "stats": v}


@app.get("/mapshare/anon", dependencies=[Depends(_require_app_origin)])
def mapshare_anon() -> dict:
    """지도 자료 익명 ID — 앱이 이 ID 로 공식 빌드 확인 표식을 계산해 /app/ident 로 돌려준다."""
    import map_share

    return {"anon_id": map_share.anon_id()}


class ManualStarted(BaseModel):
    by_mode: dict = {}


@app.post("/quests/manual-started", dependencies=[Depends(_require_app_origin)])
def quests_manual_started(req: ManualStarted) -> dict:
    """앱이 손으로 '진행 중' 표시한 퀘스트(모드별)를 넘긴다 — 지도·카드·사이트 연동이 게임 로그의 진행 중에 더한다(manual_quests.py)."""
    import manual_quests

    import missing_tasks

    # aliases = 옮긴 표 전체 — 앱이 저장해 둔 다른 표시(직접 달성·숨김)도 새 번호로 고친다
    return {"ok": True, "renamed": manual_quests.set_all(req.by_mode), "aliases": missing_tasks.aliases()}


@app.get("/quests/candidates", dependencies=[Depends(_require_app_origin)])
def quests_candidates(game_mode: str = "regular", map: str = "", lang: str = "ko") -> dict:
    """'직접 퀘스트 추가하기' 목록 — 안 끝냈고 안 받은 퀘스트 전부(+직접 추가한 것). map 이 있으면 그 맵에 목표가 있는 것에 here 표시."""
    import radar

    # 반대 진영 전용 퀘스트는 뺀다 — /progress 와 같은 진영 판단(앱 설정에서 고른 진영, 없으면 진영 전용 퀘스트 기록으로 추정)
    fac = _load_app_faction()
    if not fac:
        try:
            fac = faction.detect(dict(get_tracker().all_status(game_mode)))
        except Exception:  # noqa: BLE001
            fac = None
    rows = radar.quest_candidates(lang, game_mode, map, fac)
    # 상인 이름(검색·표시용) — tarkov.dev 상인 이름표(<id> Nickname, 상인 초기화 시계와 같은 자료). 못 읽으면 빈칸
    try:
        import trader_reset

        names = trader_reset._default_names("pve" if (game_mode or "").lower() == "pve" else "regular", lang)
    except Exception:  # noqa: BLE001
        names = {}
    for r in rows:
        r["trader_name"] = names.get(f"{r['trader']} Nickname") or ""
    return {"quests": rows}


@app.post("/mapshare/send", dependencies=[Depends(_reject_foreign_origin)])
def mapshare_send(req: MapShareSend) -> dict:
    import map_share

    idn = _ident()
    # 공식 빌드 확인 표식 — 익명 ID 로 계산한 값(지금 익명 ID 와 같을 때만, '내 자료 지우기'로 바뀌면 다음 갱신 때까지 빈 값)
    anon_ok = idn.get("anon") and idn.get("anon") == map_share.load_state().get("anon_id")
    return map_share.send(force=req.force, ver=idn.get("ver", ""), bp=idn.get("bp_anon", "") if anon_ok else "")


class MapShareConsent(BaseModel):
    on: bool


@app.post("/mapshare/consent", dependencies=[Depends(_require_app_origin)])
def mapshare_consent(req: MapShareConsent) -> dict:
    """앱 설정 '지도 자료 보내기' 켬/끔 — 엔진이 보내기 전에 확인한다(map_share.send)."""
    import map_share

    return map_share.set_consent(req.on)


@app.post("/mapshare/forget", dependencies=[Depends(_reject_foreign_origin)])
def mapshare_forget() -> dict:
    import map_share

    return map_share.forget()


@app.get("/diag/env")
def diag_env() -> dict:
    """진단 정보(피드백 '진단 정보 함께 보내기'): 운영체제 + 타르코프 화면 설정(Graphics.ini DisplaySettings).
    FullScreenMode = Unity 값(0 전체 화면 · 1 테두리 없는 창 · 2 최대화 창 · 3 창 모드). 개인 정보 없음."""
    import platform
    from pathlib import Path

    out: dict = {"os": platform.platform()}
    try:
        p = Path(os.environ.get("APPDATA", "")) / "Battlestate Games" / "Escape from Tarkov" / "Settings" / "Graphics.ini"
        d = (json.loads(p.read_text(encoding="utf-8-sig")) or {}).get("DisplaySettings") or {}
        out["eft_display"] = {"display": d.get("Display"), "fullscreen_mode": d.get("FullScreenMode"), "resolution": d.get("Resolution")}
    except Exception as e:  # noqa: BLE001
        out["eft_display_error"] = type(e).__name__
    return out


@app.get("/diag/setup")
def diag_setup() -> dict:
    """설치 점검: 스크린샷 폴더·좌표 스크린샷·게임 설치 폴더·로그·화면 모드. 이 PC 안만 보고 밖으로 보내지 않는다."""
    import setup_check

    return {"items": setup_check.check(get_radar().folder_info())}


@app.post("/stats/raids", dependencies=[Depends(_require_app_origin)])
def stats_raids() -> dict:
    """하루 요약 레이드 수(맵별 rq<맵>·모드별 rmp/rmv/rmz) — 엔진이 뜬 뒤 새로 시작한 레이드만, 가져가면 비운다(raid_count)."""
    return {"c": raid_count.take()}


@app.get("/quests/status")
def quests_status() -> dict:
    """Current state of the quest log watcher: install path validity,
    how many quests we've seen, etc. The frontend polls this so it can
    surface "X quests synced" or warn that the install path is wrong."""
    st = get_tracker().get_status()
    # 모드별 추정 진영 — 설정의 '진영: 자동 (USEC)' 표시용
    try:
        tr = get_tracker()
        qf = faction.quest_factions()
        st["faction_by_mode"] = {m: faction.detect(tr.all_status(k), qf) for m, k in (("pvp", "regular"), ("pve", "pve"), ("season", "season"))}
    except Exception:  # noqa: BLE001
        st["faction_by_mode"] = {}
    st["game_build"] = _game_build()
    return st


def _game_build() -> int | None:
    """가장 최근 게임 로그 폴더 이름의 끝 번호(log_2026.11.25_16-03-28_1.3.5.0.48914 → 48914).
    앱이 하루 요약 gvb 로 보낸다 — 게임 패치 전후로 조회 실패·지도·퀘스트 로그를 나눠 보려고."""
    try:
        import quest_tracker as qt
        inst = get_tracker()._effective_install_path()
        folders = qt._list_log_folders(inst) if inst else []
        if not folders:
            return None
        m = re.search(r"_\d+\.\d+\.\d+\.\d+\.(\d{3,7})$", folders[-1].name)
        return int(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


# tarkov.dev 에도, 보충 자료에도 없는 퀘스트가 로그에 나오면
# 그 게임 id·상인·상태를 앱이 익명 통계(quest_unknown)로 한 번씩 보낸다 → 새 퀘스트의 진짜 id 를 모아 공략 자료의
# 이름·상인·순서와 짝지어 보충 자료의 임시 id 를 바꿔 끼운다(그래야 로그 자동 반영). 이름·닉네임·위치는 없다.
# 반복 과제(일일·주간 — tarkov.dev 가 안 싣고 같은 id 가 수십 번 완료됨)는 오래전에 만든 id 라 '최근 생성 id'만 낸다:
# 게임 id 앞 8자리 = 만든 시각(MongoDB ObjectId). 반복 과제 id 는 여러 해 전에 만든 것이고 새 퀘스트 id 는 최근 것이다.
_QUEST_UNKNOWN_MAX_AGE = 400 * 86400
_QUEST_UNKNOWN_MAX = 30


def quest_unknown_rows(entries: dict, known: set, now: float) -> list[dict]:
    """모드별 기록 → 자료에 없는 최근 퀘스트 [{id, tr, st, ts}] (모드 합침·같은 id 는 가장 늦은 기록)."""
    best: dict[str, dict] = {}
    for by_q in (entries or {}).values():
        for qid, e in (by_q or {}).items():
            if not _QUEST_ID_RE.match(qid) or qid in known or qid.startswith("ffffffff"):
                continue
            try:
                made = int(qid[:8], 16)
            except ValueError:
                continue
            if now - made > _QUEST_UNKNOWN_MAX_AGE or made > now + 86400:
                continue
            ts = int(e.get("ts") or 0)
            if qid not in best or ts >= best[qid]["ts"]:
                best[qid] = {"id": qid, "tr": e.get("tr") or "", "st": str(e.get("status") or "")[:1], "ts": ts}
    return sorted(best.values(), key=lambda r: r["ts"])[-_QUEST_UNKNOWN_MAX:]


@app.get("/quests/unknown", dependencies=[Depends(_require_app_origin)])
def quests_unknown() -> dict:
    import radar
    known: set = set()
    for gm in ("regular", "pve"):
        try:
            known |= set(radar.all_tasks(radar._doc(f"{gm}/tasks") or {}))
        except Exception:  # noqa: BLE001
            pass
    try:  # 시즌 문서에만 있는 퀘스트를 '없음'으로 보내지 않게(시즌 사이에는 문서가 없을 수 있다)
        known |= set(radar.all_tasks(radar._doc_soft("pvp-season/tasks") or {}))
    except Exception:  # noqa: BLE001
        pass
    if not known:  # 퀘스트 문서를 못 받았으면 전부 '없음'으로 보일 테니 아무것도 안 낸다
        return {"rows": []}
    return {"rows": quest_unknown_rows(get_tracker().all_entries(), known, time.time())}


@app.post("/quests/path", dependencies=[Depends(_reject_foreign_origin)])
def quests_set_path(req: QuestPathRequest) -> dict:
    """Override the auto-detected EFT install path. Pass an empty string
    to revert to auto-detection."""
    return get_tracker().set_install_path(req.path)


@app.post("/quests/enabled", dependencies=[Depends(_reject_foreign_origin)])
def quests_set_enabled(req: QuestEnabledRequest) -> dict:
    """Toggle the watcher on/off. When off, /lookup responses leave
    `task_status` as null and no log files are read."""
    get_tracker().set_enabled(req.enabled)
    return get_tracker().get_status()


@app.post("/quests/reset", dependencies=[Depends(_reject_foreign_origin)])
def quests_reset(req: QuestResetRequest | None = None) -> dict:
    """Wipe known quest state and re-scan from scratch. Pass `game_mode`
    to wipe only one server's state — used after migration when a
    single-mode player has fake progress copied into the unused mode.
    Pass `from_now=true` for a wipe reset (ignore pre-existing log events)."""
    mode = req.game_mode if req is not None else None
    from_now = req.from_now if req is not None else False
    get_tracker().reset(mode, from_now=from_now)
    return get_tracker().get_status()


def _wait_port_free(port: int, max_sec: float = 8.0) -> None:
    """앱을 끄고 바로 다시 켜거나 업데이트로
    재시작할 때 이전 시세 엔진이 아직 포트를 놓기 전이면 uvicorn 이 bind 실패로 즉시 종료(1) → 앱이 2초 뒤 다시 띄우고 그 사이
    조회는 '연결 실패'. 포트가 비기를 최대 max_sec 기다린 뒤 띄운다(그래도 바쁘면 그대로 시도)."""
    import socket

    t0 = time.time()
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", port))
            return
        except OSError:
            if time.time() - t0 >= max_sec:
                print(f"[startup] port {port} still busy after {max_sec:.0f}s - starting anyway")
                return
            print(f"[startup] port {port} busy (previous engine still closing?) - waiting")
            time.sleep(0.5)
        finally:
            s.close()


if __name__ == "__main__":
    import uvicorn

    # 포트는 앱(Rust)이 후보 8765·18765·28765 중 비어 있는 것으로 골라 넘긴다(깃허브 이슈 #3 AnkiConnect). 없으면 8765
    try:
        port = int(os.environ.get("TPO_ENGINE_PORT") or 8765)
    except ValueError:
        port = 8765
    if not 1024 <= port <= 65535:
        port = 8765
    _wait_port_free(port)
    uvicorn.run(app, host="127.0.0.1", port=port)
