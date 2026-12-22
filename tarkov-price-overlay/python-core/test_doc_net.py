"""12-19 주말 점검 app-079 — 지도 문서 받기 견고성 시험(네트워크 없이 흉내).
실행: .venv/Scripts/python.exe -X utf8 test_doc_net.py"""
import gzip
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import radar
import tarkov_json_fallback as tj

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


# 1) 조금씩 흘리는 서버 — 전체 시간 상한(total)에서 끊긴다(전엔 timeout=2 인데 8초 걸려 성공)
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]


def serve():
    c, _ = srv.accept(); c.recv(4096)
    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\nContent-Type: application/json\r\n\r\n")
    try:
        for _ in range(8):
            time.sleep(1.0); c.sendall(b" ")
    except OSError:
        pass
    c.close()


threading.Thread(target=serve, daemon=True).start()
t0 = time.time()
try:
    tj._get_json(f"http://127.0.0.1:{port}/", 2, 3)
    got = "끝까지 받음"
except TimeoutError:
    got = "끊김"
eq("흘리는 서버는 전체 3초 상한에서 끊김", (got, time.time() - t0 < 5.5), ("끊김", True))

# 디스크 사본 자리를 임시 폴더로
tmp = Path(tempfile.mkdtemp())
radar._doc_file = lambda path: tmp / (path.replace("/", "__") + ".json.gz")
calls = []


def slow_fetch(path):
    calls.append(path); time.sleep(1.5); return {"v": path}


def bad_fetch(path):
    calls.append(path); raise ConnectionError("offline")


# 2) 레이더 잠금 안(_tl.defer)에서는 기다리지 않고 None + 뒤에서 받기 → 다음 호출엔 채워짐
radar._doc_fetch = slow_fetch
radar._tl.defer = True; radar._tl.missed = 0
t0 = time.time(); r = radar._doc("t/a"); dt = time.time() - t0
eq("잠금 안 첫 호출은 바로 돌아옴(없는 대로)", (r, dt < 0.5, radar._tl.missed > 0), (None, True, True))
radar._tl.defer = False
time.sleep(2.0)
eq("뒤에서 받은 뒤엔 메모리에서", radar._doc("t/a"), {"v": "t/a"})

# 3) 실패는 60초 기억 — 두 번째 호출은 받으러 가지 않는다
radar._doc_fetch = bad_fetch; calls.clear()
try:
    radar._doc("t/b"); first = "값"
except ConnectionError:
    first = "예외"
try:
    radar._doc("t/b"); second = "값"
except RuntimeError:
    second = "최근 실패"
eq("첫 실패는 예외 그대로 · 60초 안 두 번째는 받으러 안 감", (first, second, len(calls)), ("예외", "최근 실패", 1))

# 4) 7일 넘은 사본 — 받기가 실패하면 대신 쓴다
f = radar._doc_file("t/c"); f.write_bytes(gzip.compress(json.dumps({"old": 1}).encode()))
old = time.time() - 8 * 24 * 3600; os.utime(f, (old, old))
eq("7일 넘은 사본은 실패 때 대신", radar._doc("t/c"), {"old": 1})
eq("그 뒤 60초 안에도 사본", radar._doc("t/c"), {"old": 1})

# 5) 미룬 문서가 있었는지 표시
radar._tl.missed = 0
m0 = radar._missed_mark()
eq("_missed_since: 시작 뒤 미룸 없음", radar._missed_since(m0), False)
radar._note_missed()
eq("_missed_since: 시작 뒤 미룸 있음", radar._missed_since(m0), True)
m1 = radar._missed_mark()
eq("_missed_since: 시작 전부터 미룸(이번 것 아님)", radar._missed_since(m1), False)
radar._note_missed()  # 12-22: 전에 미룬 적이 있는 스레드에서도 이번에 또 미뤘으면 잡는다(전엔 늘 False)
eq("_missed_since: 전에도 미뤘고 이번에도 미룸", radar._missed_since(m1), True)

print("\n" + ("전부 통과" if not fails else f"실패 {fails}"))
raise SystemExit(1 if fails else 0)
