"""툴팁 대기 자가 보정 + 포트 선점 대기 시험. 실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_tooltip_calib.py
판정기·캡처를 바꿔 끼워 '놓침 4번 연속 → 끔 → 꺼진 채 이어서 3번 보이면 켬 → 파일로 다음 실행에 이어짐'을 본다."""
import os
import socket
import tempfile
import time
from pathlib import Path

os.environ.pop("TPO_TOOLTIP_WAIT", None)
import main  # noqa: E402

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


tmp = Path(tempfile.mkdtemp()) / "tooltip_wait.json"
main._tw_path = lambda: tmp
main._tw.update(loaded=False, off=False, hist="", probe_hits=0)

# 판정기: 항상 '없음'(1080p 같은 PC)
seen = {"v": False, "calls": 0}
import tooltip_detect as td  # noqa: E402

td.has_tooltip = lambda img: (seen.__setitem__("calls", seen["calls"] + 1), seen["v"])[1]
td.has_label = lambda img: False
main.capture_region = lambda *a, **k: object()
attempts = [("primary", 0, 0, 10, 10), ("mirror", 20, 0, 10, 10), ("ground", 0, 20, 10, 10)]
main.TOOLTIP_WAIT_MAX_SEC = 0.12  # 시험은 짧게

t0 = time.perf_counter()
st = main._wait_for_tooltip(attempts, None)
eq("처음엔 기다린다(waited_none)", st, "waited_none")
eq("실제로 상한만큼 기다림", time.perf_counter() - t0 >= 0.1, True)

for i in range(3):
    main._tw_learn("waited_none", True, "primary")
eq("놓침 3번까진 켜진 채", main._tw_is_off(), False)
main._tw_learn("waited_none", True, "mirror")
eq("놓침 4번 연속 → 끔", main._tw_is_off(), True)
eq("파일에 저장됨", tmp.exists() and '"off": true' in tmp.read_text(encoding="utf-8"), True)

t0 = time.perf_counter()
st = main._wait_for_tooltip(attempts, None)
dt = time.perf_counter() - t0
eq("꺼지면 0.3초까지만 기다리고 'off'", (st, 0.25 <= dt <= 0.6), ("off", True))
main._tw_learn("off", True, "primary")
eq("꺼진 동안 학습 안 함(기록 그대로)", main._tw["hist"], "mmmm")

# 꺼진 동안에도 보이면 바로 읽고, 놓침 없이 3번 이어서 보이면 다시 켠다
seen["v"] = True
t0 = time.perf_counter()
main._wait_for_tooltip(attempts, None)
eq("툴팁이 보이면 0.3초를 다 기다리지 않음", time.perf_counter() - t0 < 0.1, True)
main._tw_learn("off", True, "primary")
main._wait_for_tooltip(attempts, None)
eq("2번 → 아직 꺼짐", (main._tw_is_off(), main._tw["probe_hits"]), (True, 2))
main._tw.update(loaded=False, off=False, hist="", probe_hits=0)  # 앱을 껐다 켬
eq("횟수가 다음 실행에 이어짐", (main._tw_is_off(), main._tw["probe_hits"]), (True, 2))
seen["v"] = False
main._wait_for_tooltip(attempts, None)
main._tw_learn("off", False, "primary")
eq("툴팁이 없던 누름(못 읽음)은 횟수를 지우지 않음", main._tw["probe_hits"], 2)
main._wait_for_tooltip(attempts, None)
main._tw_learn("off", True, "primary")
eq("읽었는데 못 봤으면 횟수를 처음부터", main._tw["probe_hits"], 0)
seen["v"] = True
for _ in range(3):
    main._wait_for_tooltip(attempts, None)
eq("이어서 3번 맞음 → 다시 켬", main._tw_is_off(), False)
import numpy as np  # noqa: E402
keep_cap = main.capture_region
main.capture_region = lambda *a, **k: np.dstack([np.full((20, 40), 23, np.uint8)] * 3)
eq("놓친 툴팁의 바탕 밝기", (main._tip_bg_level((0, 0, 40, 20)), main._tip_bg_level(None)), (23, None))
main.capture_region = keep_cap
eq("켜진 뒤 첫 판정은 '있음'", main._wait_for_tooltip(attempts, None), "present")

# 비율 규칙: 8번 중 6번 놓침(맞춘 적 있어도) → 끔
main._tw.update(off=False, hist="hh")
for _ in range(6):
    main._tw_learn("waited_none", True, "primary")
eq("8번 중 6번(75%) 놓침 → 끔", main._tw_is_off(), True)

# 창 규칙: 오래 맞다가(모니터 교체 등) 마지막 4번 연속 놓침 → 누적과 상관없이 끔
main._tw.update(off=False, hist="hhhhhhhh")
for _ in range(3):
    main._tw_learn("waited_none", True, "primary")
eq("맞음 8 뒤 놓침 3 → 아직 켜짐", main._tw_is_off(), False)
main._tw_learn("waited_none", True, "primary")
eq("마지막 4번 연속 놓침 → 끔(옛 맞음 누적과 무관)", main._tw_is_off(), True)
eq("기록은 최근 12개만", len(main._tw["hist"]) <= main.TW_WINDOW, True)

# 다음 실행: 파일에서 이어받음 / 보정 버전이 바뀌면 처음부터
main._tw.update(loaded=False, off=False, hist="")
eq("다음 실행도 파일의 '끔' 이어받음", main._tw_is_off(), True)
tmp.write_text(tmp.read_text(encoding="utf-8").replace('"calib": %d' % main.TW_CALIB_VERSION, '"calib": 0'), encoding="utf-8")
main._tw.update(loaded=False, off=False, hist="")
eq("보정 버전이 다르면 무시(켜진 채 시작)", main._tw_is_off(), False)

# 끈 플래그(TPO_TOOLTIP_WAIT=0)는 보정과 무관하게 skip
# 되풀이 시험 — 가짜 시계로 실제 함수를 돌려 조회당 평균 대기를 잰다. 툴팁은 이미 떠 있고, 판정이 그 가운데 hit 비율만 본다
import random  # noqa: E402


class _Clock:
    now = 0.0
    perf_counter = staticmethod(lambda: _Clock.now)
    time = staticmethod(time.time)

    @staticmethod
    def sleep(v):
        _Clock.now += v


def simulate(hit, n=4000, restart=40, seed=7):
    """평균 대기(초)와 꺼진 뒤 다시 켜지기까지의 조회 수. restart 번마다 앱을 껐다 켠다."""
    rnd = random.Random(seed)
    real_time, real_max, real_seen = main.time, main.TOOLTIP_WAIT_MAX_SEC, td.has_tooltip
    main.time, main.TOOLTIP_WAIT_MAX_SEC, _Clock.now = _Clock, 0.6, 0.0
    tmp.unlink(missing_ok=True)
    main._tw.update(loaded=False, off=False, hist="", probe_hits=0)
    now = {"v": False}
    td.has_tooltip = lambda img: now["v"]
    back, off_at = [], None
    try:
        for k in range(n):
            if k % restart == 0:
                main._tw.update(loaded=False, off=False, hist="", probe_hits=0)
            now["v"] = rnd.random() < hit
            main._tw_learn(main._wait_for_tooltip(attempts, None), True, "primary")
            if main._tw_is_off():
                off_at = k if off_at is None else off_at
            elif off_at is not None:
                back.append(k - off_at)
                off_at = None
    finally:
        main.time, main.TOOLTIP_WAIT_MAX_SEC, td.has_tooltip = real_time, real_max, real_seen
    return _Clock.now / n, back


means = {h: simulate(h)[0] for h in (0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0)}
print("     판정 성공률별 조회당 평균 대기(초):", {h: round(v, 3) for h, v in means.items()})
eq("판정이 되든 안 되든 평균 대기가 고정 0.3초보다 늘지 않음", [h for h, v in means.items() if v > 0.303], [])
tmp.write_text('{"calib": %d, "off": true, "hist": "hhmmmm", "ts": 1}' % main.TW_CALIB_VERSION, encoding="utf-8")
main._tw.update(loaded=False, off=False, hist="", probe_hits=0)
eq("예전 상태 파일(횟수 칸 없음)도 읽음", (main._tw_is_off(), main._tw["probe_hits"], main._tw["hist"]), (True, 0, "hhmmmm"))
seen["v"] = True
eq("판정이 되는 PC 는 꺼진 뒤 3번 만에 돌아옴", next(n for n in range(1, 100) if main._wait_for_tooltip(attempts, None) and not main._tw_is_off()), 3)

os.environ["TPO_TOOLTIP_WAIT"] = "0"
eq("TPO_TOOLTIP_WAIT=0 → skip", main._wait_for_tooltip(attempts, None), "skip")
os.environ.pop("TPO_TOOLTIP_WAIT", None)

# 포트 선점 대기
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.bind(("127.0.0.1", 0))
port = srv.getsockname()[1]
srv.listen(1)
t0 = time.perf_counter()
main._wait_port_free(port, max_sec=1.2)
dt = time.perf_counter() - t0
eq("포트가 바쁘면 상한까지 기다렸다 넘어감", 1.0 <= dt <= 3.0, True)
srv.close()
t0 = time.perf_counter()
main._wait_port_free(port, max_sec=1.2)
eq("포트가 비면 바로", time.perf_counter() - t0 < 0.3, True)

# 기록 창이 다 찬 뒤에는 내용이 바뀔 때만 파일을 쓴다
main._tw.update(loaded=True, off=False, hist="", probe_hits=0)
main._tw.pop("saved_hist", None)
saves = []
real_save = main._tw_save


def counting_save():
    saves.append(main._tw["hist"])
    real_save()


main._tw_save = counting_save
for _ in range(main.TW_WINDOW):
    main._tw_learn("present", True, "primary")
n_fill = len(saves)
for _ in range(30):
    main._tw_learn("present", True, "primary")
eq("기록이 그대로면 30번 조회에도 더 쓰지 않음", len(saves) - n_fill, 0)
main._tw_learn("waited_none", True, "primary")
main._tw_learn("present", True, "primary")
eq("내용이 바뀌면 다시 씀", len(saves) - n_fill >= 1, True)
main._tw_save = real_save

print("\n" + ("전부 통과" if not fails else f"실패 {fails}"))
raise SystemExit(1 if fails else 0)
