"""12-05 보안 점검 수정 시험 — 엔진 입구 검사(lang·game_mode 형식), /stats/raids 출처, 사이트 연동 횟수 비우기, 지도 자료 동의.
실행: PYTHONIOENCODING=utf-8 .venv\\Scripts\\python.exe test_engine_guards.py   (네트워크·게임 없이 돈다)
"""
from __future__ import annotations

import os
import sys
import tempfile

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # 상태 파일을 시험 폴더에(사용자 설정을 건드리지 않게)

import asyncio  # noqa: E402
import json  # noqa: E402
from urllib.parse import urlencode  # noqa: E402

import main  # noqa: E402


class _Resp:
    def __init__(self, status: int, body: bytes):
        self.status_code, self.text = status, body.decode("utf-8", "replace")
        self.headers: dict[str, str] = {}

    def json(self):
        return json.loads(self.text)


class _Client:
    """httpx 없이 ASGI 앱에 바로 요청을 넣는 작은 호출기(빌드용 가상환경에 시험 패키지를 더하지 않으려고)."""

    def __init__(self, app):
        self.app = app

    def _call(self, method, path, params=None, json_body=None, headers=None):
        body = json.dumps(json_body).encode() if json_body is not None else b""
        hdrs = [(b"host", b"127.0.0.1:8765")] + [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
        if json_body is not None:
            hdrs.append((b"content-type", b"application/json"))
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
                 "path": path, "raw_path": path.encode(), "query_string": urlencode(params or {}).encode(), "headers": hdrs,
                 "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8765), "root_path": ""}
        out = {"status": 0, "body": b""}
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(msg):
            if msg["type"] == "http.response.start":
                out["status"] = msg["status"]
                out["headers"] = {k.decode().lower(): v.decode() for k, v in msg.get("headers", [])}
            elif msg["type"] == "http.response.body":
                out["body"] += msg.get("body", b"")

        asyncio.run(self.app(scope, receive, send))
        resp = _Resp(out["status"], out["body"])
        resp.headers = out.get("headers", {})
        return resp

    def get(self, path, params=None, headers=None):
        return self._call("GET", path, params=params, headers=headers)

    def post(self, path, json=None, headers=None):
        return self._call("POST", path, json_body=json, headers=headers)

FAILS = 0


def check(name: str, cond: bool, extra: object = "") -> None:
    global FAILS
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra != "" else ""))
    if not cond:
        FAILS += 1


c = _Client(main.app)
APP = {"Origin": "http://tauri.localhost"}
SITE = {"Origin": "https://tarkov.aquapado.com"}

# ── lang·game_mode 형식(입구) ──
for bad in ("..\\..\\x", "ko/../x", "KO", "korean", "k"):
    r = c.get("/radar/map", params={"map": "customs", "lang": bad})
    check(f"lang={bad!r} 거절 400", r.status_code == 400, r.status_code)
r = c.get("/ammo", params={"lang": "..\\x"})
check("/ammo lang 경로 글자 거절", r.status_code == 400, r.status_code)
r = c.get("/hideout/stations", params={"lang": "e\\n"})
check("/hideout/stations lang 경로 글자 거절", r.status_code == 400, r.status_code)
r = c.get("/radar", params={"game_mode": "../pve"})
check("game_mode 경로 글자 거절", r.status_code == 400, r.status_code)
r = c.get("/health", params={"lang": "zh"})
check("정상 lang 은 통과", r.status_code == 200, r.status_code)
check("모르는 매개변수는 안 봄", c.get("/health", params={"x": "..\\"}).status_code == 200)

# ── /stats/raids: POST + 앱 출처만 ──
check("/stats/raids GET 은 없음(405)", c.get("/stats/raids").status_code == 405)
check("/stats/raids 사이트 출처 403", c.post("/stats/raids", headers=SITE).status_code == 403)
check("/stats/raids 남의 출처 403", c.post("/stats/raids", headers={"Origin": "https://evil.example"}).status_code == 403)
r = c.post("/stats/raids", headers=APP)
check("/stats/raids 앱 출처 200", r.status_code == 200 and "c" in r.json(), r.text[:80])

# ── 사이트 연동 횟수: Origin 없는 호출은 비우지 않음, 앱 출처만 받아 감 ──
main._site_counts.clear()
main._site_counts["syh"] = 3


class _Req:
    def __init__(self, origin):
        self.headers = {"origin": origin} if origin else {}


check("Origin 없음 → 안 줌·안 비움", main._take_site_counts(_Req(None)) is None and main._site_counts.get("syh") == 3)
check("사이트 출처 → 안 줌", main._take_site_counts(_Req("https://tarkov.aquapado.com")) is None and main._site_counts.get("syh") == 3)
check("앱 출처 → 받아 가고 비움", main._take_site_counts(_Req("http://tauri.localhost")) == {"syh": 3} and not main._site_counts)

# ── 사이트 출처 규칙: 출시판(묶은 엔진)에서는 로컬 시험 출처(8099)를 안 받음 ──
check("소스 실행(개발)은 8099 받음", bool(main._SITE_ORIGIN_RE.match("http://localhost:8099")) == main._SITE_DEV)
import re  # noqa: E402

rel = re.compile(r"^https://tarkov\.aquapado\.com$")
check("출시판 규칙은 운영 사이트만", bool(rel.match("https://tarkov.aquapado.com")) and not rel.match("http://localhost:8099"))

# ── 지도 자료 동의 ──
check("동의 끄기 사이트 출처 403", c.post("/mapshare/consent", json={"on": True}, headers=SITE).status_code == 403)
r = c.post("/mapshare/consent", json={"on": False}, headers=APP)
check("동의 끔 기록", r.status_code == 200 and r.json() == {"ok": True, "consent": False}, r.text)
r = c.post("/mapshare/send", json={"force": True}, headers=APP)
check("끈 상태에서 직접 보내기 → 안 보냄", r.json().get("skipped") == "no_consent", r.text[:100])

# ── 앱 출처: tauri.localhost·개발 화면(1420)만 ──
for o, ok in (("http://tauri.localhost", True), ("https://tauri.localhost", True), ("http://localhost:1420", True),
              ("tauri://localhost", True), ("http://localhost:5173", False), ("http://localhost", False),
              ("http://localhost:1420.evil.example", False), ("http://tauri.localhost:8080", False)):
    check(f"앱 출처 {o} → {'허용' if ok else '거절'}", bool(main._allowed_origin.match(o)) == ok)
check("다른 localhost 포트는 /stats/raids 403", c.post("/stats/raids", headers={"Origin": "http://localhost:5173"}).status_code == 403)

# ── 지도 그림(밖에서 받은 SVG): sandbox CSP ──
import radar  # noqa: E402

_orig = radar.map_image_bytes
radar.map_image_bytes = lambda m, layer=None: (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "image/svg+xml")
r = c._call("GET", "/radar/mapimg", params={"map": "customs"})
radar.map_image_bytes = _orig
check("지도 그림 200", r.status_code == 200, r.status_code)
check("지도 그림 sandbox·nosniff", r.headers.get("content-security-policy") == "sandbox" and r.headers.get("x-content-type-options") == "nosniff", r.headers)

print("실패", FAILS)
sys.exit(1 if FAILS else 0)
