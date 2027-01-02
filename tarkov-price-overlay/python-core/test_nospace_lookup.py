"""가방이 가득 찼을 때 '공간 부족 (아이템)' 띠 조회 흐름 시험.
실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_nospace_lookup.py
캡처·OCR 을 바꿔 끼워 _lookup_impl 이 띠 화면에서 가운데 상자를 읽는지, 툴팁을 끝까지 기다리지 않는지,
조회 키를 게임 스크린샷 키와 공유(shared)해도 가운데 상자가 빠지지 않는지 본다.
수정 전(1.3.8)에는 툴팁 판정이 띠를 몰라 끝까지 기다린 뒤(waited_none) 공유 키면 가운데 상자를 빼 조회가 실패했다.
"""
import os
import sys
import tempfile
import time
import types

import numpy as np

tmp = tempfile.mkdtemp(prefix="tpo-nospace-")
os.environ["LOCALAPPDATA"] = tmp
os.environ["TPO_CATALOG_DIR"] = os.path.join(tmp, "catalog")
os.environ.pop("TPO_TOOLTIP_WAIT", None)

import main  # noqa: E402

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


SW, SH = 2560, 1440
CUR = (SW // 2, SH // 2)  # 레이드 중 커서 = 화면 가운데(조준점)


def banner_screen():
    """게임 화면 가운데 상자(720x200) 크기 — 어두운 바탕 + 정가운데 아래 빨간 띠(실측 BGR) + 흰 글자 획"""
    im = np.full((200, 720, 3), 45, np.uint8)
    im[138:162, 290:430] = (22, 25, 54)
    im[143:156, 300:420:3] = 220
    return im


GREY = np.full((200, 720, 3), 45, np.uint8)
DARK = np.full((93, 400, 3), 45, np.uint8)  # 툴팁 없는 상자

main.TOOLTIP_POLL_SEC = 0.01
main.TOOLTIP_WAIT_MAX_SEC = 0.3
main._get_cursor_pos_winapi = lambda: CUR
main._cursor_monitor_wh = lambda x, y: (SW, SH)
main._clamp_to_monitor = lambda x, y, w, h, cx, cy: (x, y, w, h)
main._monitor_center_box = lambda cx, cy, w, h: (SW // 2 - w // 2, SH // 2 - h // 2, w, h)
main._lookup_superseded = lambda seq: False
main._build_response = lambda text, price, gm, **kw: types.SimpleNamespace(
    item_name=price.get("name"), attempt=kw.get("attempt"), raw_text=text,
    tooltip_wait=None, mon=None, scan=None, timing=None)


def run(center_img, shared, tw_off=False):
    """읽은 상자 순서·결과·걸린 시간"""
    read: list[str] = []
    scans: list[int] = []

    def fake_capture(x, y, w, h):
        return center_img if (w, h) == (720, 200) else DARK

    def fake_cal(ax, ay, aw, ah, lang, gm, label, corr, rescue_pool=None, mag=1.5, nospace_only=False):
        read.append(label)
        if label == "center" and center_img is not GREY:
            return "프로피탈", {"name": "프로피탈"}
        return "", {"name": None}

    def fake_scan(*a, **k):
        scans.append(1)
        return "", {"name": None}, {}

    main.capture_region = fake_capture
    main._capture_and_lookup = fake_cal
    main._scan_for_tooltip = fake_scan
    main._tw_is_off = lambda: tw_off
    main._tw_save = lambda: None
    main.TOOLTIP_OFF_FIXED_SEC = 0.0
    req = main.CaptureRequest(
        x=CUR[0] + 20, y=CUR[1] - 100, width=400, height=93, mirror_x=CUR[0] - 420,
        cursor_x=CUR[0], cursor_y=CUR[1], ground_x=CUR[0] - 142, ground_y=CUR[1] + 20,
        ground_width=284, ground_height=70, shared=shared, client_seq=1,
    )
    t0 = time.perf_counter()
    resp = main._lookup_impl(req)
    return resp, read, len(scans), time.perf_counter() - t0


for shared in (False, True):
    tag = "공유 키" if shared else "따로 키"
    resp, read, scans, dt = run(banner_screen(), shared)
    eq(f"{tag}: 띠 화면 → 아이템 찾음", resp.item_name, "프로피탈")
    eq(f"{tag}: 판정은 nospace", resp.tooltip_wait, "nospace")
    eq(f"{tag}: 가운데 상자를 맨 먼저 읽음", read[:1], ["center"])
    eq(f"{tag}: 툴팁을 끝까지 기다리지 않음", dt < main.TOOLTIP_WAIT_MAX_SEC, True)
    eq(f"{tag}: 넓게 툴팁 찾기는 건너뜀", scans, 0)

resp, read, scans, dt = run(banner_screen(), True, tw_off=True)
eq("판정 꺼진 PC + 공유 키: 띠 화면 → 아이템 찾음", (resp.item_name, resp.tooltip_wait, read[:1]), ("프로피탈", "nospace", ["center"]))

# 띠가 없을 때는 예전 그대로
resp, read, scans, dt = run(GREY, True)
eq("공유 키 + 띠 없음 → 예전처럼 가운데 상자 빼고 셋만", (resp.tooltip_wait, read), ("waited_none", ["primary", "mirror", "ground"]))
resp, read, scans, dt = run(GREY, False)
eq("따로 키 + 띠 없음 → 예전 순서(가운데는 마지막·그 전에 넓게 찾기)", (read, scans), (["primary", "mirror", "ground", "center", "wide"], 1))
resp, read, scans, dt = run(GREY, True, tw_off=True)
eq("판정 꺼진 PC + 공유 키 + 띠 없음 → 예전처럼 셋만", (resp.tooltip_wait, read), ("off", ["primary", "mirror", "ground"]))
eq("판정 꺼진 PC: 툴팁을 못 봤다고 응답에 실림(통계용)", resp.tip_seen, False)

print("\n" + ("전부 통과" if not fails else f"{fails}건 실패"))
sys.exit(1 if fails else 0)
