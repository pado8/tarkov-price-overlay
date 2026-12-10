"""12-10 후원 확인(donor_check) 시험 — 이 PC 안의 가짜 확인 서버(진짜 HTTP)로.
실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_donor_check.py
① 후원 창을 안 연 새 설치 = 서버 요청 0 ② 후원 창 열기 = 코드 등록 1번 + 확인 1번(승인 전이면 noads 없음)
③ 승인 = 이용권 저장 → 사이트 출처 /health 에 noads + pass ④ 다른 출처·다른 설치 ID 엔 안 실음
⑤ 승인 취소 = 이용권 지움 ⑥ 서버가 꺼지면 이용권 끝날 때까지 유지, 끝나면 없음 ⑦ 코드는 다시 등록 안 함."""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


ID = "00000000-0000-4000-8000-00000000000a"
ID2 = "00000000-0000-4000-8000-00000000000b"
srv = {"approved": False, "down": False, "code": 0, "check": 0, "last_q": None, "lic_exp": None}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        if srv["down"]:
            return self._send(503, {"error": "store"})
        n = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if urlparse(self.path).path == "/code":
            srv["code"] += 1
            return self._send(200, {"ok": True, "code": "TEST-CODE", "iid": body.get("iid")})
        self._send(404, {})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/check":
            return self._send(404, {})
        if srv["down"]:
            return self._send(503, {"error": "store"})
        srv["check"] += 1
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        srv["last_q"] = q
        if srv["approved"]:
            srv["lic_exp"] = int(time.time() * 1000) + 7 * 86400 * 1000
            return self._send(200, {"active": True, "until": None, "lic": "body.sig.full", "lic_exp": srv["lic_exp"], "mk": "x" * 32})
        self._send(200, {"active": False, "until": None})


httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
os.environ["TPO_DONOR_URL"] = f"http://127.0.0.1:{httpd.server_address[1]}"
os.environ["TPO_MACHINE_KEY"] = "ab" * 16

tmp = Path(tempfile.mkdtemp(prefix="tpo-donor-"))
import donor_check as D  # noqa: E402

D._state_path = lambda: tmp / "donor_check.json"
ident = {"iid": ID, "ver": "1.3.9", "bp": "bp-test"}


def wait(cond, sec=3.0):
    t = time.time()
    while time.time() - t < sec and not cond():
        time.sleep(0.02)
    return cond()


# ① 새 설치
D.start_background(lambda: ident)
time.sleep(0.5)
eq("① 후원 창을 안 연 새 설치 — 서버 요청 0", (srv["code"], srv["check"]), (0, 0))
eq("① 사이트에 실을 이용권 없음", D.site_pass(ID), "")

# ② 후원 창 열기
r = D.register(ident)
eq("② 등록 응답", (r["ok"], r["registered"]), (True, True))
eq("② 코드 등록 1번", srv["code"], 1)
eq("② 깨어나 확인 1번", wait(lambda: srv["check"] >= 1), True)
eq("② 보낸 값(설치 ID·기기 값·버전·표식)", srv["last_q"], {"id": ID, "dev": "ab" * 16, "ver": "1.3.9", "bp": "bp-test"})
eq("② 승인 전 — 이용권 없음, 대기 중", (D.site_pass(ID), D.status(ident)["waiting"]), ("", True))
eq("② 승인 전 다음 확인은 6시간 뒤", D._next_wait(D._cur(ID), time.time()), D.PENDING_SEC)

# ③ 승인
srv["approved"] = True
D.refresh(ident)
eq("③ 승인 — 이용권 저장", D.site_pass(ID), "body.sig.full")
eq("③ 창 표시 approved", D.status(ident)["approved"], True)
eq("③ 승인 뒤 다음 확인은 하루 뒤", D._next_wait(D._cur(ID), time.time()), D.RECHECK_SEC)

# /health — 진짜 엔진 함수로(사이트 출처·다른 출처). httpx 가 없어 TestClient 대신 가짜 요청 객체
import main  # noqa: E402
from fastapi import HTTPException  # noqa: E402


class Req:
    def __init__(self, origin=None):
        self.headers = {"origin": origin} if origin else {}
        self.client = None
        self.url = None


main._count_site = lambda *a, **k: None
with main._app_ident_lock:
    main._app_ident.clear()
    main._app_ident.update(ident)
h = main.health(Req("https://tarkov.aquapado.com"))
eq("③ 사이트 출처 /health — noads + pass", ("noads" in h["features"], h.get("pass")), (True, "body.sig.full"))
# ④ 다른 출처·다른 설치
h2 = main.health(Req())
eq("④ 출처 없음 — noads·pass 없음", ("noads" in h2["features"], "pass" in h2), (False, False))
h3 = main.health(Req("https://evil.example"))
eq("④ 남의 출처 — noads·pass 없음", ("noads" in h3["features"], "pass" in h3), (False, False))
eq("④ 다른 설치 ID 로는 이용권 없음", D.site_pass(ID2), "")
try:
    main._require_app_origin(Req("https://tarkov.aquapado.com"))
    blocked = False
except HTTPException as e:
    blocked = e.status_code == 403
eq("④ 사이트 출처는 /donor/register 못 부름(403)", blocked, True)
eq("⑦ 앱에서 다시 등록해도 코드는 안 보냄", (main.donor_register()["approved"], srv["code"]), (True, 1))
eq("⑦ /donor/status", main.donor_status()["approved"], True)

# ⑤ 승인 취소
srv["approved"] = False
D.refresh(ident)
eq("⑤ 승인 취소 — 이용권 지움", D.site_pass(ID), "")

# ⑥ 서버가 꺼짐 — 이용권 유지 → 끝나면 없음
srv["approved"] = True
D.refresh(ident)
srv["down"] = True
st = D.refresh(ident)
eq("⑥ 서버가 꺼져도 이용권 유지", (D.site_pass(ID), bool(st.get("error"))), ("body.sig.full", True))
eq("⑥ 실패 뒤 다음 확인은 1시간 뒤", D._next_wait(st, time.time()), D.RETRY_SEC)
eq("⑥ 이용권이 끝난 뒤엔 없음", D.site_pass(ID, now=srv["lic_exp"] / 1000 + 1), "")

# ⑧ 앱을 다시 켜도(배경 확인을 새로 시작) 마지막 확인 뒤 간격이 안 지났으면 묻지 않음 — 후원 창을 열면 바로
srv["down"] = False
D.refresh(ident)
D._started = False
D._wake.set()  # 앞의 배경 반복은 여기서 깨어 남은 시간만큼 다시 잔다
time.sleep(0.2)
before = srv["check"]
D._force.clear()
D.start_background(lambda: ident)
time.sleep(0.5)
eq("⑧ 다시 켬 — 방금 확인했으면 서버 요청 0", srv["check"] - before, 0)
D.register(ident)
eq("⑧ 후원 창을 열면 바로 확인", wait(lambda: srv["check"] - before >= 1), True)

print("전부 통과" if not fails else f"실패 {fails}")
sys.stdout.flush()
os._exit(0 if not fails else 1)
