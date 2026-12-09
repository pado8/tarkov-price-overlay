"""툴팁 대기 시험(11-04). 실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_tooltip_wait.py
- tooltip_detect: 실제 게임 화면 조각(test_data/tip_*.png) + 합성 그림으로 툴팁·바닥 이름표 판정
- main._wait_for_tooltip: 캡처를 바꿔 끼워 '이미 있음·바닥 이름표·공간 부족 띠·기다려서 뜸·끝내 없음·끔' 경로와 대기 시간
"""
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="tpo-tipwait-"))
os.environ["LOCALAPPDATA"] = str(tmp)
os.environ["TPO_CATALOG_DIR"] = str(tmp / "catalog")
os.environ.pop("TPO_TOOLTIP_WAIT", None)

import tooltip_detect as td  # noqa: E402
import main  # noqa: E402

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


def load(name):
    rgb = np.array(Image.open(HERE / "test_data" / name).convert("RGB"))
    return rgb[:, :, ::-1].copy()  # BGR


TIP, NONE, LABEL = load("tip_tooltip.png"), load("tip_inventory_none.png"), load("tip_ground_label.png")

# 1) 실제 게임 화면 조각
eq("실제 툴팁 → 툴팁 있음", td.has_tooltip(TIP), True)
eq("툴팁 뜨기 전 인벤토리 → 툴팁 없음", td.has_tooltip(NONE), False)
eq("툴팁 뜨기 전 인벤토리 → 이름표도 없음", td.has_label(NONE), False)
eq("바닥 이름표 → 이름표 있음", td.has_label(LABEL), True)
eq("바닥 이름표 → 툴팁으로 오인 안 함", td.has_tooltip(LABEL), False)
bgra = np.dstack([TIP, np.full(TIP.shape[:2], 255, np.uint8)])
eq("mss 모양(BGRA)도 같은 판정", td.has_tooltip(bgra), True)

# 2) 합성: 순검정 + 87 테두리 + 흰 글자 = 툴팁 / 회색(45) 바탕 글자 = 아님 / 테두리 없는 검정 상자 = 이름표만
def synth(bg, box_val, border, text=True):
    im = np.full((93, 400, 3), bg, np.uint8)
    if border is not None:
        im[19:71, 39:331] = border
    im[20:70, 40:330] = box_val
    if text:
        im[35:50, 60:250:3] = 230
    return im


eq("합성 툴팁", td.has_tooltip(synth(45, 0, 87)), True)
eq("합성: 회색 바탕 글자(인벤토리 칸)", td.has_tooltip(synth(45, 45, None)), False)
eq("합성: 테두리 없는 검정 상자 → 툴팁 아님", td.has_tooltip(synth(120, 3, None)), False)
eq("합성: 테두리 없는 검정 상자 → 이름표", td.has_label(synth(120, 3, None)), True)
eq("합성: 글자 없는 검정 상자 → 툴팁 아님", td.has_tooltip(synth(45, 0, 87, text=False)), False)
eq("빈 그림 → 판정 불가는 '있음'(기다리지 않음)", td.has_tooltip(np.zeros((0, 0, 3), np.uint8)), True)

# 3) 대기 흐름 — 캡처를 바꿔 끼운다
main.TOOLTIP_POLL_SEC = 0.01
main.TOOLTIP_WAIT_MAX_SEC = 0.08
main._lookup_superseded = lambda seq: False
ATT = [("primary", 10, 10, 400, 93), ("mirror", 0, 10, 400, 93), ("ground", 5, 50, 284, 70)]


def run(seq_by_label, steps=None):
    calls = {"primary": 0, "mirror": 0, "ground": 0}
    boxes = {a[0]: a[1:] for a in ATT}

    def fake(x, y, w, h):
        lbl = next(k for k, v in boxes.items() if v == (x, y, w, h))
        i = calls[lbl]
        calls[lbl] += 1
        seq = seq_by_label[lbl]
        return seq[min(i, len(seq) - 1)]

    main.capture_region = fake
    t0 = time.perf_counter()
    r = main._wait_for_tooltip(ATT, 1)
    return r, time.perf_counter() - t0, calls


r, dt, _ = run({"primary": [TIP], "mirror": [NONE], "ground": [NONE]})
eq("이미 툴팁 → present, 기다리지 않음", (r, dt < 0.04), ("present", True))
r, dt, _ = run({"primary": [NONE], "mirror": [TIP], "ground": [NONE]})
eq("거울 쪽 툴팁도 present", r, "present")
r, dt, c = run({"primary": [NONE], "mirror": [NONE], "ground": [LABEL]})
eq("바닥 이름표 → label, 기다리지 않음", (r, dt < 0.04), ("label", True))
r, dt, c = run({"primary": [NONE, TIP], "mirror": [NONE], "ground": [NONE]})
eq("첫 확인에서 툴팁 뜸 → waited_ok, 바로 끝", (r, dt < 0.05, c["primary"]), ("waited_ok", True, 2))
r, dt, c = run({"primary": [NONE, NONE, NONE, NONE, TIP], "mirror": [NONE], "ground": [NONE]})
eq("네 번째 확인에서 뜸 → 그 순간 끝(상한 전)", (r, c["primary"], dt < main.TOOLTIP_WAIT_MAX_SEC), ("waited_ok", 5, True))
r, dt, c = run({"primary": [NONE], "mirror": [NONE], "ground": [NONE]})
eq("끝내 없음 → waited_none, 상한에서 멈춤", (r, main.TOOLTIP_WAIT_MAX_SEC <= dt < main.TOOLTIP_WAIT_MAX_SEC + 0.1), ("waited_none", True))
os.environ["TPO_TOOLTIP_WAIT"] = "0"
r, dt, c = run({"primary": [NONE], "mirror": [NONE], "ground": [NONE]})
eq("TPO_TOOLTIP_WAIT=0 → skip, 캡처 안 함", (r, c["primary"]), ("skip", 0))
os.environ.pop("TPO_TOOLTIP_WAIT", None)
main._lookup_superseded = lambda seq: True
r, dt, c = run({"primary": [NONE], "mirror": [NONE], "ground": [NONE]})
eq("기다리는 중 새 F2 → superseded 로 바로 끝", r, "superseded")


def boom(*a):
    raise RuntimeError("capture failed")


main.capture_region = boom
main._lookup_superseded = lambda seq: False
eq("캡처 오류 → skip(예전처럼 바로 읽음)", main._wait_for_tooltip(ATT, 1), "skip")

# 3-1) 12-09 가방이 가득 찰 때 화면 가운데 빨간 '공간 부족 (아이템)' 띠 — 툴팁을 끝까지 기다리지 않고 nospace
def banner(bg=45):
    im = np.full((200, 720, 3), bg, np.uint8)
    im[110:129, 290:430] = (22, 25, 54)  # 실측 BGR(어두운 빨강)
    im[115:124, 300:420:3] = 220         # 흰 글자 획
    return im


BAN = banner()
eq("빨간 공간 부족 띠 → 띠 있음", td.has_nospace_banner(BAN), True)
eq("BGRA 도 같은 판정", td.has_nospace_banner(np.dstack([BAN, np.full(BAN.shape[:2], 255, np.uint8)])), True)
eq("실제 툴팁 화면은 띠 아님", td.has_nospace_banner(TIP), False)
eq("실제 빈 인벤토리 화면은 띠 아님", td.has_nospace_banner(NONE), False)
eq("실제 바닥 이름표 화면은 띠 아님", td.has_nospace_banner(LABEL), False)
plain = BAN.copy(); plain[115:124, 300:420:3] = (22, 25, 54)
eq("글자 없는 빨간 상자는 띠 아님", td.has_nospace_banner(plain), False)
thin = np.full((200, 720, 3), 45, np.uint8); thin[110:114, 290:430] = (22, 25, 54)
eq("얇은 빨간 줄(체력 막대 등)은 띠 아님", td.has_nospace_banner(thin), False)
eq("판정 불가(None)는 False — 예전 흐름 그대로", td.has_nospace_banner(None), False)
brown = BAN.copy(); brown[110:129, 290:430] = (40, 70, 95)  # 갈색(나무 의자·벽 — 실측 오탐)
eq("갈색 상자는 띠 아님", td.has_nospace_banner(brown), False)
top = np.full((200, 720, 3), 45, np.uint8); top[0:23, 250:480] = (22, 25, 54); top[6:15, 300:420:3] = 220
eq("상자 위 끝에 걸친 빨간 버튼('버리기')은 띠 아님", td.has_nospace_banner(top), False)
side = BAN.copy(); side[110:129, 290:430] = 45; side[110:129, 20:160] = (22, 25, 54); side[115:124, 30:150:3] = 220
eq("가로 가운데에서 먼 빨간 상자는 띠 아님", td.has_nospace_banner(side), False)
sq = np.full((200, 720, 3), 45, np.uint8); sq[105:165, 330:390] = (22, 25, 54); sq[120:150, 340:380:3] = 220
eq("네모난 빨간 칸(인벤토리 바탕)은 띠 아님", td.has_nospace_banner(sq), False)

ATT_C = ATT + [("center", 600, 400, 720, 200)]


def run_c(center_img):
    boxes = {a[0]: a[1:] for a in ATT_C}
    imgs = {"primary": NONE, "mirror": NONE, "ground": NONE, "center": center_img}
    main.capture_region = lambda x, y, w, h: imgs[next(k for k, v in boxes.items() if v == (x, y, w, h))]
    t0 = time.perf_counter()
    r = main._wait_for_tooltip(ATT_C, 1)
    return r, time.perf_counter() - t0


main._lookup_superseded = lambda seq: False
r, dt = run_c(BAN)
eq("가운데 띠 → nospace, 기다리지 않음", (r, dt < 0.04), ("nospace", True))
r, dt = run_c(NONE[:200, :720] if NONE.shape[0] >= 200 else np.full((200, 720, 3), 45, np.uint8))
eq("띠 없으면 예전처럼 waited_none", r, "waited_none")

# 4) 진단 기록: 플래그가 있을 때만 대기 결과 한 줄
import json  # noqa: E402
state_dir = tmp / "TarkovPriceOverlay"
main._diag_note({"kind": "tooltip_wait", "state": "waited_ok", "ms": 123})
eq("플래그 없으면 진단 기록 없음", (state_dir / "diag" / "log.jsonl").exists(), False)
state_dir.mkdir(parents=True, exist_ok=True)
(state_dir / "diag_capture.on").write_text("", encoding="utf-8")
main._diag_note({"kind": "tooltip_wait", "state": "waited_ok", "ms": 123})
rec = json.loads((state_dir / "diag" / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
eq("플래그 있으면 대기 결과 한 줄", (rec["kind"], rec["state"], rec["ms"], "ts" in rec), ("tooltip_wait", "waited_ok", 123, True))

print("\n" + ("전부 통과" if not fails else f"{fails}건 실패"))
sys.exit(1 if fails else 0)
