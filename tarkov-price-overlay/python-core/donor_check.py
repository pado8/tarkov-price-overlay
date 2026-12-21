"""후원 확인(12-10) — 확인 서버가 후원을 승인한 PC 에서만 가이드 사이트(tarkov.aquapado.com) 광고를 끈다.

- 주기적으로 묻는 설치 = 후원 창을 연 적 있는 설치(want_at) 또는 이미 승인 받은 설치뿐.
- 12-15(1.4.1) 그 밖의 설치도 앱 버전마다 한 번(처음 켤 때·업데이트 뒤 첫 실행)은 묻는다 — 후원 창을 안 연 기존 후원자도
  광고가 꺼지게. 명단에 없으면 그 결과만 남기고 다음 버전까지 다시 안 묻는다(연결 실패만 1시간 뒤 다시).
- 후원 창을 처음 열 때 POST /code {iid, ver, bp} 로 송금 메모용 확인 코드(화면 donorCode.ts 와 같은 값)를 서버에 한 번 등록한다.
  관리자는 송금 메모의 코드로 이 설치를 찾아 승인한다.
- GET /check?id&dev&ver&bp → 승인이면 서버가 서명한 이용권(lic, 며칠짜리)을 받아 둔다. 승인 대기 중엔 6시간, 그 뒤엔 하루 1번 새로 받는다.
  서버에 못 닿으면 받아 둔 이용권이 끝날 때까지 그대로.
- 사이트 출처 /health 에 이용권이 있을 때만 features "noads" + pass. 사이트는 pass 를 확인 서버에 다시 물어(서명·명단·공식 빌드)
  광고를 끈다 — 앱이 noads 라고만 말해서는 안 꺼지므로 고친 앱이나 다른 PC 가 가로챌 수 없다.
- dev = 이 PC 의 윈도우 MachineGuid 를 소금과 sha256 한 앞 32자(되돌릴 수 없음). 서버는 승인을 PC 한 대에 묶는다.
  12-21: 후원 창을 안 연 설치의 자동 확인은 기기 값 없이 먼저 묻고, 명단에 있을 때(no_device)만 붙여 다시 묻는다.
시험용 환경 변수: TPO_DONOR_URL(서버 주소) · TPO_MACHINE_KEY(기기 값 대신).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

BASE_URL = "https://aquapado-license.aquapado.workers.dev"
RECHECK_SEC = 24 * 3600
PENDING_SEC = 6 * 3600  # 후원 창을 연 뒤 승인 전(14일 안)은 6시간마다 — 승인되면 하루 안에 켜지게
PENDING_DAYS = 14
RETRY_SEC = 3600
ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
KEY_RE = re.compile(r"^[0-9a-f]{32}$")
_SALT = b"tpo-device-v1:"  # 바꾸면 모든 PC 가 '다른 기기'가 된다 — 바꾸지 말 것

_lock = threading.Lock()
_save_lock = threading.Lock()
_state: dict | None = None
_wake = threading.Event()
_force = threading.Event()  # register() 가 깨우면 기다림 없이 바로 묻는다
_started = False
_machine_cache: str | None = None
_T0 = time.time()  # 모듈을 읽은 시각 = 엔진 시작 무렵


def _base() -> str:
    return (os.environ.get("TPO_DONOR_URL") or BASE_URL).rstrip("/")


def _state_path() -> Path:
    from quest_tracker import _state_dir  # 순환 import 방지

    return _state_dir() / "donor_check.json"


def machine_key() -> str | None:
    """이 PC 의 기기 값(32자 hex) — 못 읽으면 None(서버가 승인을 묶지 못해 이용권을 안 준다)."""
    global _machine_cache
    env = (os.environ.get("TPO_MACHINE_KEY") or "").strip().lower()
    if env:
        return env if KEY_RE.match(env) else None
    if _machine_cache:
        return _machine_cache
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)) as k:
            guid, _ = winreg.QueryValueEx(k, "MachineGuid")
        g = str(guid or "").strip().lower()
        if not g:
            return None
        _machine_cache = hashlib.sha256(_SALT + g.encode("utf-8")).hexdigest()[:32]
        return _machine_cache
    except Exception:  # noqa: BLE001 — 윈도우가 아니거나 레지스트리를 못 읽음
        return None


def _load() -> dict:
    try:
        d = json.loads(_state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    with _save_lock:
        try:
            p = _state_path()
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
        except OSError as e:
            print(f"[donor] save failed: {e!r}")


def _cur(iid: str) -> dict:
    """이 설치의 상태(설치 ID 가 바뀌었으면 빈 상태)."""
    global _state
    with _lock:
        if _state is None:
            _state = _load()
        st = dict(_state)
    return st if st.get("id") == iid else {"id": iid}


def _put(st: dict) -> None:
    global _state
    with _lock:
        _state = dict(st)
    _save(st)


def wanted(st: dict) -> bool:
    """서버에 물어도 되는 설치 — 후원 창을 연 적 있음 또는 승인 받은 적 있음."""
    return bool(st.get("want_at") or st.get("lic") or st.get("approved_at"))


def _ok_iid(idn: dict) -> str:
    iid = str((idn or {}).get("iid") or "").strip().lower()
    return iid if ID_RE.match(iid) else ""


def _http(req: urllib.request.Request, timeout: float) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status if hasattr(r, "status") else 200, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read().decode("utf-8") or "{}")
        except ValueError:
            d = {}
        return e.code, d if isinstance(d, dict) else {}


def register(idn: dict, timeout: float = 8.0) -> dict:
    """후원 창을 열었을 때(앱만 부름) — 서버에 확인 코드를 한 번 등록하고, 이 설치를 '묻는 설치'로 표시한 뒤 바로 확인을 깨운다.
    → {ok, registered, error?}"""
    iid = _ok_iid(idn)
    if not iid:
        return {"ok": False, "registered": False, "error": "no_install_id"}
    st = _cur(iid)
    if not st.get("want_at"):
        st["want_at"] = time.time()
    err = None
    if not st.get("code_reg"):
        body = json.dumps({"iid": iid, "ver": str(idn.get("ver") or ""), "bp": str(idn.get("bp") or "")}).encode("utf-8")
        req = urllib.request.Request(_base() + "/code", data=body, method="POST",
                                     headers={"User-Agent": "tarkov-price-overlay", "Content-Type": "application/json"})
        try:
            code, d = _http(req, timeout)
            if code == 200 and d.get("ok"):
                st["code_reg"] = True
            else:
                err = str(d.get("reason") or d.get("error") or code)
        except Exception as e:  # noqa: BLE001
            err = type(e).__name__
    _put(st)
    _force.set()
    _wake.set()
    return {"ok": err is None, "registered": bool(st.get("code_reg")), **({"error": err} if err else {})}


def refresh(idn: dict, now: float | None = None, timeout: float = 8.0, with_dev: bool = True) -> dict:
    """서버에 한 번 묻는다. 승인이면 이용권 저장, 승인 아님이면 지움, 못 닿으면(429·네트워크) 그대로.
    with_dev=False = 기기 값·처음 묶기 증명 없이(12-21 sec-028 — 명단 밖 설치의 자동 확인은 기기 값을 안 보낸다)."""
    now = time.time() if now is None else now
    iid = _ok_iid(idn)
    if not iid:
        return {}
    st = _cur(iid)
    st["tried_at"] = now
    st["auto_ver"] = str(idn.get("ver") or "")  # 12-15 이 앱 버전에서 물어봤음(_auto_left)
    key = machine_key() if with_dev else None
    q = {"id": iid, "dev": key or "", "ver": str(idn.get("ver") or ""), "bp": str(idn.get("bp") or "")}
    # 12-21 sec-010: 처음 묶기 전용 증명(lp, 기기 값까지 넣어 앱이 계산) — 1.4.1+ 는 이게 맞아야 서버가 아직 안 묶인 자리를 이 PC 에 묶는다
    if with_dev and idn.get("lp"):
        q["lp"] = str(idn.get("lp"))
    req = urllib.request.Request(_base() + "/check?" + urllib.parse.urlencode(q), headers={"User-Agent": "tarkov-price-overlay"})
    try:
        code, d = _http(req, timeout)
        if code != 200 or not isinstance(d, dict) or "active" not in d:
            st["error"] = str(d.get("error") or code)
        else:
            st.update(ok_at=now, error=None, reason=d.get("reason"))
            lic = d.get("lic")
            if d.get("active") and isinstance(lic, str) and 0 < len(lic) < 4096 and isinstance(d.get("lic_exp"), (int, float)):
                st.update(lic=lic, lic_exp=float(d["lic_exp"]), approved_at=st.get("approved_at") or now)
            else:
                st.pop("lic", None)
                st.pop("lic_exp", None)
    except Exception as e:  # noqa: BLE001
        st["error"] = f"{type(e).__name__}"[:80]
    _put(st)
    print(f"[donor] check approved={bool(st.get('lic'))} reason={st.get('reason')} err={st.get('error')}")
    return st


def site_pass(iid: str, now: float | None = None) -> str:
    """사이트 출처 /health 에 실을 이용권 — 이 설치 것이고 아직 안 끝났을 때만, 아니면 빈 글자."""
    now = time.time() if now is None else now
    iid = (iid or "").strip().lower()
    if not ID_RE.match(iid):
        return ""
    st = _cur(iid)
    lic = st.get("lic")
    exp = st.get("lic_exp")
    if isinstance(lic, str) and lic and isinstance(exp, (int, float)) and exp > now * 1000:
        return lic
    return ""


def status(idn: dict, now: float | None = None) -> dict:
    """후원 창 표시용 — {approved, waiting, lic_exp}. 서버에 묻지 않는다."""
    iid = _ok_iid(idn)
    if not iid:
        return {"approved": False, "waiting": False}
    st = _cur(iid)
    ok = bool(site_pass(iid, now))
    return {"approved": ok, "waiting": bool(st.get("want_at")) and not ok, "lic_exp": st.get("lic_exp") if ok else None}


def _next_wait(st: dict, now: float) -> float:
    if st.get("error"):
        return RETRY_SEC
    if not st.get("lic") and st.get("want_at") and now - float(st["want_at"]) < PENDING_DAYS * 86400:
        return PENDING_SEC
    return RECHECK_SEC


def _auto_left(st: dict, ver: str, now: float) -> float | None:
    """12-15(1.4.1) 묻는 설치가 아닐 때 — 이 앱 버전에서 아직 안 물었으면 0(지금), 연결 실패였으면 1시간 뒤까지 남은 초,
    이미 물었으면 None(다음 버전·후원 창 열기 전까지 요청 0)."""
    if st.get("auto_ver") != ver:
        return 0.0
    if st.get("error"):
        last = st.get("tried_at")
        return max(0.0, float(last) + RETRY_SEC - now) if isinstance(last, (int, float)) and last <= now else 0.0
    return None


def _step(get_ident: Callable[[], dict]) -> float | None:
    """배경 확인 한 번 — 필요하면 서버에 묻고, 다음까지 기다릴 초(None = 깨울 때까지)를 돌려준다."""
    idn = get_ident() or {}
    iid = _ok_iid(idn)
    if not iid:
        return 30.0  # 앱이 아직 설치 ID 를 알리지 않음(/app/ident)
    # 12-21 sec-010: 표식(bp)은 왔는데 처음 묶기 증명(lp)이 아직이면 엔진을 켠 뒤 2분까지만 기다린다
    # (앱이 두 값을 같은 요청으로 보내므로 보통 같이 온다 — 기기 값을 못 읽는 PC 는 lp 가 끝내 비어 2분 뒤 그대로 묻는다)
    if idn.get("bp") and not idn.get("lp") and time.time() - _T0 < 120:
        return 15.0
    st = _cur(iid)
    now = time.time()
    if wanted(st):
        last = st.get("tried_at")
        # 12-10 앱을 켤 때마다 묻지 않게 — 마지막으로 물은 뒤 정해진 간격이 안 지났으면 남은 만큼만 기다린다(후원 창을 열면 바로)
        left = (float(last) + _next_wait(st, now) - now) if isinstance(last, (int, float)) and last <= now else 0.0
        if _force.is_set() or left <= 0:
            _force.clear()
            st = refresh(idn)
            return _next_wait(st, time.time())
        return left
    ver = str(idn.get("ver") or "")
    left = _auto_left(st, ver, now)
    if left is None or left > 0:
        return left
    # 12-15 기존 후원자 자동 확인 — 승인이면 이용권이 생겨 그 뒤로는 wanted 길(하루 1번)
    # 12-21 보안 점검 sec-028: 먼저 기기 값 없이 묻는다. 서버는 명단 판정을 기기 값보다 먼저 해서, 명단 밖이면 그대로 '아님'이고
    # 명단에 있으면 no_device 를 준다 → 그때만 기기 값(과 처음 묶기 증명)을 붙여 한 번 더. 후원자가 아닌 설치는 기기 값을 보내지 않는다.
    st = refresh(idn, with_dev=False)
    if st.get("reason") == "no_device" and not st.get("error"):
        st = refresh(idn)
    if wanted(st):
        return _next_wait(st, time.time())
    return _auto_left(st, ver, time.time())


def start_background(get_ident: Callable[[], dict]) -> None:
    """묻는 설치(후원 창을 열었거나 승인 받은 설치): 시작 뒤 한 번 + 주기적으로.
    그 밖의 설치: 앱 버전마다 한 번만(12-15) — 그 뒤엔 register() 가 깨울 때까지 요청 0."""
    global _started
    if _started:
        return
    _started = True

    def run():
        while True:
            wait = _step(get_ident)
            _wake.wait(wait)
            _wake.clear()

    threading.Thread(target=run, daemon=True, name="donor-check").start()
