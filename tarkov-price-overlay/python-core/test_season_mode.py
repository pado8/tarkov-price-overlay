# 11-27 시즌 2 대비 — 게임 로그의 모드 이름표 판정. 시즌 이름표가 바뀌어도('PvpSeason2' 등) 시즌으로 읽고,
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

print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
raise SystemExit(1 if fails else 0)
