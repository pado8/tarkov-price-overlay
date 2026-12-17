"""12-18 자료에 없는 퀘스트 모으기(/quests/unknown) — 로그 알림의 상인 id 저장·최근 생성 id 만 고르기.
실행: .venv/Scripts/python.exe test_quest_unknown.py"""
import json
import sys

import quest_tracker as qt
from main import quest_unknown_rows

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
# 이 PC 로그 실측 모양(12-17 펜스 알림)
blk = json.dumps({"type": "new_message", "eventId": "x", "dialogId": MECH, "message": {
    "_id": "6b23b8e7a85a8058ab0e7606", "uid": MECH, "type": 10, "dt": 1797503207,
    "text": "quest started", "templateId": "6a880acc9216d0f5aa078305 description"}})
ev = qt._parse_quest_event(blk)
eq("알림 → 상인 id 도 꺼냄", (ev["quest_id"], ev["status"], ev.get("trader")), ("6a880acc9216d0f5aa078305", "started", MECH))
bad = json.dumps({"type": "new_message", "message": {"uid": "system", "type": 12, "dt": 1, "templateId": "6a880acc9216d0f5aa078305 x"}})
eq("상인 id 가 24자리 16진수가 아니면 안 붙임", "trader" in qt._parse_quest_event(bad), False)

NOW = 1797503207  # 2026-12-17
known = {"5936d90786f7742b1420ba5b"}
entries = {
    "pvp": {
        "6a880acc9216d0f5aa078305": {"status": "started", "ts": 1796000000, "tr": MECH},   # 2026-08 생성 → 냄
        "616041eb031af660100c9967": {"status": "completed", "ts": 1796000001},             # 2021 생성(반복 과제) → 뺌
        "5936d90786f7742b1420ba5b": {"status": "completed", "ts": 1796000002},             # 자료에 있음 → 뺌
        "ffffffff0000000000000414": {"status": "started", "ts": 1796000003},               # 보충 임시 id → 뺌
    },
    "pve": {
        "6a880acc9216d0f5aa078305": {"status": "completed", "ts": 1797000000, "tr": MECH},  # 같은 id 는 늦은 기록
        "6aad73ddedf6e9696e0f60d4": {"status": "started", "ts": 1795000000},                # 상인 모르는 옛 기록 → 빈칸
    },
}
rows = quest_unknown_rows(entries, known, NOW)
eq("최근 생성·자료에 없는 것만, 시각 순", [r["id"] for r in rows], ["6aad73ddedf6e9696e0f60d4", "6a880acc9216d0f5aa078305"])
eq("같은 id 는 가장 늦은 상태(완료)", rows[-1]["st"], "c")
eq("상인 id 그대로", rows[-1]["tr"], MECH)
eq("상인 모르면 빈칸", rows[0]["tr"], "")
eq("통계 한 줄 64자 안", max(len(f'{r["id"]}:{r["tr"]}:{r["st"]}') for r in rows) <= 64, True)
many = {"pvp": {f"6a88{i:020x}": {"status": "started", "ts": i} for i in range(50)}}
eq("최대 30개", len(quest_unknown_rows(many, set(), NOW)), 30)

# 저장본 다시 읽기: tr 유지 · 옛 저장본(tr 없음)도 그대로 — 상태 파일은 임시 폴더로 돌려 사용자 기록은 건드리지 않음
import tempfile
from pathlib import Path
_tmp = Path(tempfile.mkdtemp()) / "quest_state.json"
_orig = qt._state_file
qt._state_file = lambda: _tmp
try:
    _tmp.write_text(json.dumps({"status_by_mode": {"pvp": {
        "6a880acc9216d0f5aa078305": {"status": "started", "ts": 5, "tr": MECH},
        "5936d90786f7742b1420ba5b": {"status": "completed", "ts": 6},
        "6aad73ddedf6e9696e0f60d4": {"status": "started", "ts": 7, "tr": "nothex"}}}}), encoding="utf-8")
    t = qt.QuestTracker.__new__(qt.QuestTracker)
    qt.QuestTracker.__init__(t)
    e = t.all_entries()["pvp"]
    eq("저장본의 tr 유지", e["6a880acc9216d0f5aa078305"].get("tr"), MECH)
    eq("옛 저장본(tr 없음) 그대로", e["5936d90786f7742b1420ba5b"], {"status": "completed", "ts": 6})
    eq("이상한 tr 은 버림", "tr" in e["6aad73ddedf6e9696e0f60d4"], False)
finally:
    qt._state_file = _orig

print("실패 %d" % fails if fails else "전부 통과")
sys.exit(1 if fails else 0)
