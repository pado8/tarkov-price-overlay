# 게임 로그의 모드 이름표 판정. 시즌 이름표가 바뀌어도('PvpSeason2' 등) 시즌으로 읽고,
# 모르는 이름표는 기억해 상태 응답(unknown_mode_words)으로 알린다.
#   python test_season_mode.py
import tempfile
from pathlib import Path

import quest_tracker as qt

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


c = qt._classify_mode_word
eq("기존 시즌 이름표", c("PvpSeason"), "season")
eq("백엔드 호스트 슬러그", c("pvp-season"), "season")
eq("시즌 2 이름표(추정)", c("PvpSeason2"), "season")
eq("시즌 2 슬러그(추정)", c("pvp-season-2"), "season")
eq("PVE 는 그대로", c("Pve"), "pve")
eq("영구 PVP 는 그대로", c("Regular"), "pvp")
eq("PvE 시즌 같은 새 모드는 단정 안 함", c("PveSeason"), "unknown")
qt._UNKNOWN_MODE_WORDS.clear()
eq("모르는 이름표는 unknown", c("Arena|x"), "unknown")
eq("모르는 이름표 기억(영숫자만)", sorted(qt._UNKNOWN_MODE_WORDS), ["Arenax"])

# 로그 폴더 하나 — application 로그의 'Session mode:' 줄로 판정
with tempfile.TemporaryDirectory() as d:
    f = Path(d)
    (f / "2026.12.20_10-00-00_1.4.0.0.50000 application_000.log").write_text(
        "2026-12-20 10:00:01.000|1.4.0.0.50000|Info|application|Session mode: PvpSeason2\n", encoding="utf-8")
    eq("시즌 2 로그 폴더 → season", qt.detect_session_mode(f), "season")

# 초기화 자동 감지(_apply_detected_restart) — 완료였던 퀘스트가 다시 시작된 것이 6시간 안에 3개 이상
import os  # noqa: E402

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # 시험 상태 파일은 임시 폴더에
T0 = 1_800_000_000


def tracker_with(hits):
    t = qt.QuestTracker()
    t._status["season"] = {"q1": {"status": "started", "ts": T0}}
    t._restart_hits["season"] = dict(hits)
    return t


t = tracker_with({"a": (T0, T0 - 600), "b": (T0 + 60, T0 - 600)})
eq("2개면 감지 안 함", (t._apply_detected_restart(), t._reset_detected["season"]), (False, 0))
t = tracker_with({"a": (T0, T0 - 600), "b": (T0 + 60, T0 - 600), "c": (T0 + 7 * 3600, T0 - 600)})
eq("6시간 넘게 벌어지면 감지 안 함", t._apply_detected_restart(), False)
t = tracker_with({"a": (T0, T0 - 600), "b": (T0 + 60, T0 - 600), "c": (T0 + 120, T0 - 600)})
eq("3개 몰리면 감지", t._apply_detected_restart(), True)
eq("기준선 = 세션 시작(재시작 5분 전보다 이르면)", (t._ignore_before["season"], t._reset_detected["season"]), (T0 - 600, T0 - 600))
eq("그 모드 기록 비움", t._status["season"], {})
eq("다른 모드 기준선은 그대로", (t._ignore_before["pvp"], t._ignore_before["pve"]), (0, 0))
t2 = tracker_with({"a": (T0, 0), "b": (T0 + 60, 0), "c": (T0 + 120, 0)})
t2._apply_detected_restart()
eq("세션 시각 모르면 재시작 5분 전", t2._ignore_before["season"], T0 - qt.RESTART_SLACK_SEC)
# 수동 동기화(기준선 0)로 되돌린 뒤 같은 초기화가 다시 잡혀도 다시 적용하지 않는다
t._ignore_before["season"] = 0
t._restart_hits["season"] = {"a": (T0, T0 - 600), "b": (T0 + 60, T0 - 600), "c": (T0 + 120, T0 - 600)}
eq("되돌린 뒤 같은 초기화는 다시 안 함", (t._apply_detected_restart(), t._ignore_before["season"]), (False, 0))
t._restart_hits["season"] = {"a": (T0 + 90 * 86400, 0), "b": (T0 + 90 * 86400 + 5, 0), "c": (T0 + 90 * 86400 + 9, 0)}
eq("그보다 새 초기화는 감지", t._apply_detected_restart(), True)
eq("상태 응답에 reset_by_mode", "reset_by_mode" in t.get_status(), True)

# 새 시즌 기준선(_apply_season_start) — 개막 시각 전의 시즌 모드 기록은 지난 시즌 것
S2 = qt.SEASON_STARTS[-1]
t3 = qt.QuestTracker()
t3._ignore_before["season"] = t3._reset_detected["season"] = 0  # 앞 시험이 저장한 기준선을 지우고 시작
t3._status["season"] = {"old1": "started", "old2": "completed"}
t3._status["pvp"] = {"p1": "completed"}
eq("개막 전에는 안 함", (t3._apply_season_start(now=S2 - 10), t3._ignore_before["season"]), (False, 0))
eq("개막 뒤 한 번 적용", (t3._apply_season_start(now=S2 + 3600), t3._ignore_before["season"], t3._reset_detected["season"]), (True, S2, S2))
eq("시즌 기록은 비우고 다른 모드는 그대로", (dict(t3._status["season"]), dict(t3._status["pvp"]), t3._ignore_before["pvp"]), ({}, {"p1": "completed"}, 0))
eq("두 번째는 안 함", t3._apply_season_start(now=S2 + 7200), False)
t3._ignore_before["season"] = 0
eq("사용자가 되돌리면 다시 안 함", (t3._apply_season_start(now=S2 + 9000), t3._ignore_before["season"]), (False, 0))
t4 = qt.QuestTracker()
t4._reset_detected["season"] = 0
t4._ignore_before["season"] = S2 + 500
eq("이미 더 늦은 기준선이 있으면 그대로", (t4._apply_season_start(now=S2 + 9000), t4._ignore_before["season"]), (False, S2 + 500))
print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
raise SystemExit(1 if fails else 0)
