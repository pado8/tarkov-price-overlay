"""12-19 퀘스트 알림 로그 읽은 위치(_consumable_end) — 쉴 때 엔진 CPU 낭비와 반쯤 쓰인 알림 놓침.
① '}' 없는 꼬리 줄(Ping·WebSocket 취소)을 2.5초마다 옛 로그 수백 개에서 다시 열던 것
② 퀘스트 알림은 "message": {…} 가 겹친 블록 — 반쯤 쓰인 때 읽으면 안쪽 '}' 까지 넘겨 그 알림을 놓치던 것
③ 끝난 세션 폴더(12시간)는 끝까지 읽은 뒤 다시 안 봄
실행: .venv/Scripts/python.exe test_quest_tail.py"""
import json
import sys
import tempfile
from pathlib import Path

import quest_tracker as qt

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += 0 if ok else 1
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        print("     got ", got)
        print("     want", want)


MECH = "5a7c2eca46aef81a7ca2145d"


def block(qid: str, text: str, dt: int, mtype: int = 10) -> bytes:
    # 이 PC 로그 실측 모양(12-18 'quest started' 알림, 머리 줄 + 들여 쓴 겹친 블록)
    head = f"2026-12-18 03:08:48.894|1.3.5.1.49322|Info|push-notifications|Got notification | ChatMessageReceived\n"
    body = json.dumps({"type": "new_message", "eventId": "e", "dialogId": MECH, "message": {
        "_id": "6b242532aa1bb1d99708edb6", "uid": MECH, "type": mtype, "dt": dt, "text": text,
        "templateId": f"{qid} description", "hasRewards": False}}, indent=2)
    return (head + body + "\n").encode("utf-8")


PING = b"2026-12-18 03:09:00.000|1.3.5.1.49322|Info|push-notifications|Ping\n" \
       b"2026-12-18 03:09:05.000|1.3.5.1.49322|Error|push-notifications|WebSocketException: canceled { not json\n"
PING_NO_BRACE = b"2026-12-18 03:09:00.000|1.3.5.1.49322|Info|push-notifications|Ping\n" \
                b"2026-12-18 03:09:01.000|1.3.5.1.49322|Info|push-notifications|LongPollingWebSocketRequest disposed\n"

A = block("66631489acf8442f8b05319f", "quest started", 1797530930)
# ── 조각 판정 ── (고치기 전 코드와 비교할 땐 함수가 없어 건너뜀)
if hasattr(qt, "_consumable_end"):
  eq("완전한 블록은 끝까지", qt._consumable_end(A), len(A))
  eq("'}' 없는 꼬리 줄은 줄 끝까지 넘김", qt._consumable_end(A + PING_NO_BRACE), len(A + PING_NO_BRACE))
  eq("덜 쓰인 줄(줄바꿈 없음)은 남김", qt._consumable_end(A + b"2026-12-18 03:09:00.000|Info|Pi"), len(A))
  inner = A.index(b"  }") + 3  # 안쪽 "message" 객체가 닫힌 곳
  eq("반쯤 쓰인 겹친 블록 — 블록 앞 머리 줄까지만(안쪽 '}' 로 넘기지 않음)", qt._consumable_end(A[:inner]), A.index(b"{"))
  eq("머리 줄도 줄바꿈 전이면 0", qt._consumable_end(b"2026-12-18 03:08:48.894|Info|push"), 0)
  s = b'{\n  "text": "a } b { c",\n  "x": "\\" }"\n}\n'
  eq("글자 안의 괄호·따옴표는 세지 않음", qt._consumable_end(s), len(s))
  eq("블록 밖 줄에 짝 안 맞는 '{' 가 있으면 그 뒤는 기다림", qt._consumable_end(A + PING), len(A) + PING.index(b"2026-12-18 03:09:05"))
  eq("끝난 세션은 닫히지 않은 블록까지 전부", qt._consumable_end(A[:inner], finished=True), inner)
  ko = "한글 머리 줄\n".encode("utf-8") + A
  eq("여러 바이트 글자가 있어도 바이트로 맞음", qt._consumable_end(ko), len(ko))

# ── 실제 scan_once ── 상태 파일·로그 폴더는 임시 폴더(사용자 기록은 건드리지 않음)
tmp = Path(tempfile.mkdtemp())
folder = tmp / "log_2026.12.18_2-33-18_1.3.5.1.49322"
folder.mkdir()
log = folder / "2026.12.18_2-33-18_1.3.5.1.49322 push-notifications_000.log"
_orig = (qt._state_file, qt.is_valid_install_path, qt._list_log_folders, qt._folder_age_sec, qt._push_notification_files)
qt._state_file = lambda: tmp / "quest_state.json"
qt.is_valid_install_path = lambda p: True
qt._list_log_folders = lambda p: [folder]
age = {"v": 60.0}
qt._folder_age_sec = lambda f: age["v"]
globbed = {"n": 0}


def _files(f):
    globbed["n"] += 1
    return _orig[4](f)


qt._push_notification_files = _files
try:
    t = qt.QuestTracker.__new__(qt.QuestTracker)
    qt.QuestTracker.__init__(t)
    t._enabled = True
    t._install_path = str(tmp)
    t._segments_for = lambda f: [(0, "pvp")]
    t._apply_detected_prestige = lambda folders: None
    B = block("66631489acf8442f8b0531a0", "quest finished", 1797531000, 12)
    cut = B.index(b"  }") + 3
    log.write_bytes(A + B[:cut])  # B 는 안쪽 '}' 까지만 쓰인 순간
    eq("1바퀴: 완전한 A 만", t.scan_once(), 1)
    with log.open("ab") as f:
        f.write(B[cut:])
    eq("2바퀴: 나머지가 써지면 B 를 놓치지 않음", t.scan_once(), 1)
    eq("B 상태 = 완료", t.all_entries()["pvp"]["66631489acf8442f8b0531a0"]["status"], "completed")
    with log.open("ab") as f:
        f.write(PING_NO_BRACE)
    t.scan_once()
    eq("꼬리 줄 뒤 읽은 위치 = 파일 끝(다음 바퀴에 다시 안 엶)", t._file_offsets[str(log)], log.stat().st_size)
    eq("다시 돌려도 새 이벤트 0(두 번 안 읽음)", t.scan_once(), 0)
    n0 = globbed["n"]
    t.scan_once()
    eq("진행 중 세션은 계속 봄", globbed["n"], n0 + 1)
    age["v"] = qt._FINISHED_FOLDER_SEC + 1
    t.scan_once()
    n1 = globbed["n"]
    t.scan_once()
    t.scan_once()
    eq("끝난 세션을 끝까지 읽으면 다음부터 안 봄", globbed["n"], n1)
    t.scan_once = lambda: 0
    t.set_install_path(str(tmp))
    eq("설치 경로를 바꾸면(읽은 위치 비움) 끝난 폴더 목록도 비움", t._push_done, set())
finally:
    (qt._state_file, qt.is_valid_install_path, qt._list_log_folders, qt._folder_age_sec, qt._push_notification_files) = _orig

print("실패 %d" % fails if fails else "전부 통과")
sys.exit(1 if fails else 0)
