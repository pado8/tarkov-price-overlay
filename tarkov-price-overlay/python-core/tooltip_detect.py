"""캡처 조각 안에 EFT 툴팁 패널(또는 바닥 이름표)이 '떠 있는지' 판정 — 11-04.

왜: 인벤토리에서는 아이템에 마우스를 올리고 잠깐 뒤에야 이름 툴팁이 뜬다. 그 전에 F2 를 누르면 캡처 상자에 툴팁 대신
인벤토리 칸 글자(짧은 이름·개수)가 찍혀 엉뚱한 아이템으로 매칭되거나 못 찾는다(사용자는 '인식을 못한다'로 느낌).
조회 직전에 툴팁이 떠 있는지 보고, 없으면 잠깐 기다렸다 다시 찍는다(main.py _wait_for_tooltip).

판정(게임 스크린샷 실측): 툴팁 안쪽은 순검정(회색값 중앙 0), 둘레 1px 테두리는 87 안팎으로 일정하다.
인벤토리 장비 칸·빈 칸도 어둡지만 바탕이 10~28 로 순검정이 아니고 87 테두리가 없다. 그래서
  툴팁  = 순검정 덩어리(어두운 픽셀 중앙 ≤ 6) + 밝은 글자 + 잘리지 않은 면 중 하나 이상이 87 테두리
  이름표 = 순검정 덩어리 + 밝은 글자(바닥 아이템 이름표는 테두리 없음)
닫힘 연산은 쓰지 않는다(1px 테두리가 메워져 바깥 어두운 영역과 합쳐진다). 캡처 상자에 툴팁이 잘려 들어오는 경우가 많아
가장자리에 닿은 덩어리는 가로세로 비율을 따지지 않는다. 거래 화면의 'SPACE 거래하기' 패널(바탕 24)은 툴팁이 아니다.

빗나가도 안전한 방향: 없는 툴팁을 '있다'고 보면 지금처럼 바로 읽고, 있는 툴팁을 '없다'고 보면 최대 대기 시간만큼 늦어질 뿐이다.

문턱은 화면 높이가 달라도 맞게 넓게 잡는다. 1440p 한 곳의 실측(글자 픽셀(>150) 비율 중앙 1.6%, 테두리 76~98)에 딱 맞추면
다른 화면(예: 1920x1080)에선 판정이 늘 '없음'이라 조회마다 대기 상한을 다 기다린다.
다른 화면 높이는 UI 가 줄거나 커져 글자 획·1px 테두리가 섞인 색으로 그려진다.
지금 규칙: 글자 >110 이 1.5% 이상, 테두리 중앙 55~110 + 그 ±18 안에 70%.
바닥 이름표(테두리 없음) 쪽은 넓혀도 검출이 안 늘고 오탐만 늘어 그대로 둔다. 그래도 빗나가는 PC 는
main.py 의 자가 보정이 받는다.
"""
from __future__ import annotations

import base64

import numpy as np

try:
    import cv2
except Exception:  # noqa: BLE001 — cv2 가 없으면 판정 불가 → 호출부가 '있다'로 취급
    cv2 = None

DARK_MAX = 32  # 덩어리로 묶을 어두운 픽셀 상한
PURE_MED_MAX = 6  # 툴팁 바탕 = 순검정(어두운 픽셀 중앙값, 실측 0)
LABEL_MED_MAX = 10  # 바닥 이름표 바탕(실측 7)
BRIGHT_MIN = 150  # 글자 픽셀 하한(바닥 이름표)
BRIGHT_FRAC_MIN = 0.01
TIP_BRIGHT_MIN = 110  # 툴팁 글자 픽셀 하한 — 작은 UI 의 가는 획은 150 을 못 넘는다
TIP_BRIGHT_FRAC_MIN = 0.015
BORDER_LO, BORDER_HI = 55, 110  # 툴팁 테두리(1440p 에서 87) 허용 범위 — 다른 화면 높이에선 배경과 섞여 50~70대·100 안팎
SQUARE_SIDES_MIN = 3  # 정사각형에 가까운 상자는 테두리 3면 이상일 때만 툴팁(짧은 이름)
BORDER_TOL = 18  # 테두리 선은 '고른 회색': 선의 70% 이상이 중앙값 ±이 안


def _gray(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    if image.shape[-1] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def _border_sides(g: np.ndarray, x: int, y: int, w: int, h: int) -> int:
    """덩어리 바로 바깥 1px 선 중 '87 테두리'인 면의 수(이미지 가장자리에 잘린 면은 세지 않는다)."""
    H, W = g.shape[:2]
    sides = []
    if y - 1 >= 0:
        sides.append(g[y - 1, x:x + w])
    if y + h < H:
        sides.append(g[y + h, x:x + w])
    if x - 1 >= 0:
        sides.append(g[y:y + h, x - 1])
    if x + w < W:
        sides.append(g[y:y + h, x + w])
    n = 0
    for s in sides:
        if not s.size:
            continue
        med = float(np.median(s))
        if BORDER_LO <= med <= BORDER_HI and float((np.abs(s.astype(np.int16) - med) <= BORDER_TOL).mean()) >= 0.7:
            n += 1
    return n


def find_panel(image: np.ndarray | None, need_border: bool = True) -> dict | None:
    """툴팁 패널(need_border=True) 또는 바닥 이름표(False)처럼 보이는 덩어리. 없으면 None.

    image: mss 캡처(BGRA) 또는 BGR·회색. 크기 기준은 상자 높이 대비 비율이라 해상도·UI 배율과 무관하다.
    """
    if image is None or cv2 is None or image.size == 0:
        return None
    g = _gray(image)
    H, W = g.shape[:2]
    dark = (g < DARK_MAX).astype(np.uint8)
    n, _lab, st, _ = cv2.connectedComponentsWithStats(dark, 8)
    min_h = max(10, int(H * 0.14))
    min_w = max(28, int(W * 0.07))
    best = None
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if h < min_h or w < min_w:
            continue
        if area / float(w * h) < 0.55:
            continue
        touches = x <= 0 or y <= 0 or x + w >= W or y + h >= H
        # 이름이 짧은 아이템(달러·유로 — 두 글자)은 툴팁이 정사각형에 가까워(81x58) 가로 1.6배 조건에 걸렸다 → 자동 조회가 안 뜸.
        # 테두리가 3면 이상 확인되면 비율을 따지지 않는다(아래 SQUARE_SIDES_MIN).
        squarish = not touches and w < 1.6 * h
        if squarish and (not need_border or w < 0.9 * h):
            continue
        inner = g[y:y + h, x:x + w]
        darkpx = inner[inner < DARK_MAX]
        if darkpx.size == 0 or float(np.median(darkpx)) > (PURE_MED_MAX if need_border else LABEL_MED_MAX):
            continue  # 순검정이 아니다(장비 칸·빈 칸·거래 패널)
        bright = float((inner > (TIP_BRIGHT_MIN if need_border else BRIGHT_MIN)).mean())
        if bright < (TIP_BRIGHT_FRAC_MIN if need_border else BRIGHT_FRAC_MIN) or bright > 0.45:
            continue
        sides = _border_sides(g, x, y, w, h)
        if need_border and sides < (SQUARE_SIDES_MIN if squarish else 1):
            continue
        cand = {"x": x, "y": y, "w": w, "h": h, "bright": round(bright, 3), "touches": touches, "border": sides}
        if best is None or w * h > best["w"] * best["h"]:
            best = cand
    return best


# 넓은 범위에서 툴팁 찾기(main.py _scan_for_tooltip): 상자가 전부 빗나간 조회에서 커서 주변을 넓게 찍어 툴팁 패널을 직접 찾는다.
# 넓게 보면 무기 칸·안내 패널도 어둡게 잡히므로 find_panel 보다 조건이 빡빡하다 — 네 면 중 3면 이상 테두리, 툴팁 높이, 커서 근처.
# 크기는 모두 1440p 기준 값 × (화면 높이 / 1440). 확대·축소로 1px 테두리가 뭉개져도 잡히게 패널 바깥 1~3px 를 본다.
SCAN_H_MIN, SCAN_H_MAX = 24, 130  # 패널 높이(1440p 한 줄 58, 두 줄 79 · 무기 칸은 167 이라 걸러진다)
SCAN_W_MIN, SCAN_W_MAX = 60, 1400
SCAN_NEAR = 220  # 커서에서 패널까지 최단 거리 상한 — 툴팁은 커서 바로 옆에 뜬다
SCAN_SIDES_MIN = 3


def _scan_line_ok(s: np.ndarray) -> bool:
    if s.size < 8:
        return False
    med = float(np.median(s))
    return 40 <= med <= 125 and float((np.abs(s.astype(np.int16) - med) <= 22).mean()) >= 0.7


def _scan_sides(g: np.ndarray, x: int, y: int, w: int, h: int) -> int:
    """패널 바깥 1~3px 안에 고른 회색 선이 있는 면의 수."""
    H, W = g.shape[:2]
    n = int(any(y - d >= 0 and _scan_line_ok(g[y - d, x:x + w]) for d in (1, 2, 3)))
    n += any(y + h - 1 + d < H and _scan_line_ok(g[y + h - 1 + d, x:x + w]) for d in (1, 2, 3))
    n += any(x - d >= 0 and _scan_line_ok(g[y:y + h, x - d]) for d in (1, 2, 3))
    n += any(x + w - 1 + d < W and _scan_line_ok(g[y:y + h, x + w - 1 + d]) for d in (1, 2, 3))
    return n


def find_tooltips(image: np.ndarray | None, screen_h: int, cursor: tuple[int, int]) -> list[dict]:
    """넓은 캡처에서 툴팁 패널 후보를 커서에 가까운 순서로. cursor 는 이미지 안 좌표, screen_h 는 게임 모니터 세로."""
    if image is None or cv2 is None or image.size == 0 or screen_h <= 0:
        return []
    s = screen_h / 1440
    g = _gray(image)
    H, W = g.shape[:2]
    n, _lab, st, _ = cv2.connectedComponentsWithStats((g < DARK_MAX).astype(np.uint8), 8)
    found = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if not (SCAN_H_MIN * s <= h <= SCAN_H_MAX * s and SCAN_W_MIN * s <= w <= SCAN_W_MAX * s) or w < 1.6 * h:
            continue
        if x <= 0 or y <= 0 or x + w >= W or y + h >= H or area / float(w * h) < 0.55:
            continue
        gap_x = max(x - cursor[0], cursor[0] - (x + w), 0)
        gap_y = max(y - cursor[1], cursor[1] - (y + h), 0)
        dist = float(np.hypot(gap_x, gap_y))
        if dist > SCAN_NEAR * s:
            continue
        inner = g[y:y + h, x:x + w]
        darkpx = inner[inner < DARK_MAX]
        if darkpx.size == 0 or float(np.median(darkpx)) > PURE_MED_MAX:
            continue
        if not TIP_BRIGHT_FRAC_MIN <= float((inner > TIP_BRIGHT_MIN).mean()) <= 0.45:
            continue
        if _scan_sides(g, x, y, w, h) >= SCAN_SIDES_MIN:
            found.append({"x": x, "y": y, "w": w, "h": h, "dist": dist})
    return sorted(found, key=lambda p: p["dist"])


def has_tooltip(image: np.ndarray | None) -> bool:
    """인벤토리 툴팁이 캡처에 있나. 판정 불가(cv2 없음·빈 이미지)는 True — 기다리지 않고 지금처럼 읽게."""
    if image is None or cv2 is None or getattr(image, "size", 0) == 0:
        return True
    return find_panel(image, need_border=True) is not None


# 자동 조회에서 '아까 읽은 그 툴팁'인지 글자 모양으로 비교한다. 툴팁은 커서를 따라 움직여도 글자가 같은 픽셀로 그려진다.
# 실제 캡처: 같은 물건끼리는 다른 점이 거의 0~5개, 한 글자만 다른 물건(M855 와 M856)은 22개부터라 그 사이로 좁게 잡는다.
# 다르다고 잘못 보면 한 번 더 조회할 뿐이지만, 같다고 잘못 보면 새 물건을 놓친다.
SIG_DIFF_MAX = 4
SIG_MIN_PX = 20


def text_sig(image: np.ndarray | None) -> str | None:
    """툴팁 글자 모양을 담은 짧은 글("가로x세로:base64"). 툴팁이 없거나 글자가 너무 적으면 None."""
    if image is None or cv2 is None or getattr(image, "size", 0) == 0:
        return None
    p = find_panel(image, need_border=True)
    if p is None:
        return None
    x, y, w, h = p["x"], p["y"], p["w"], p["h"]
    m = _gray(image)[y + 2:y + h - 2, x + 2:x + w - 2] > TIP_BRIGHT_MIN
    ys, xs = np.where(m)
    if xs.size < SIG_MIN_PX:
        return None
    m = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return f"{m.shape[1]}x{m.shape[0]}:{base64.b64encode(np.packbits(m).tobytes()).decode()}"


def _sig_mask(sig: str) -> np.ndarray | None:
    try:
        size, data = sig.split(":", 1)
        w, h = (int(v) for v in size.split("x"))
        if not (0 < w <= 4000 and 0 < h <= 1000):
            return None
        bits = np.unpackbits(np.frombuffer(base64.b64decode(data), np.uint8))
        return bits[: w * h].reshape(h, w) if bits.size >= w * h else None
    except (ValueError, TypeError):
        return None


def same_sig(a: str | None, b: str | None) -> bool:
    """두 글자 모양이 같은 툴팁인가. 하나라도 없거나 깨졌으면 False(= 새로 조회)."""
    if not a or not b:
        return False
    if a == b:
        return True
    ma, mb = _sig_mask(a), _sig_mask(b)
    if ma is None or mb is None or ma.shape != mb.shape:
        return False
    return int((ma != mb).sum()) <= SIG_DIFF_MAX


def has_nospace_banner(image: np.ndarray | None) -> bool:
    """가방이 가득 찬 채 바닥·상자 아이템을 볼 때 화면 가운데 조금 아래에 뜨는 어두운 빨강 '공간 부족 (아이템)' 띠가
    캡처(모니터 가운데 상자)에 있나. 판정 불가(None·cv2 없음·흑백)는 False — 띠 판정은 '가운데 상자를 먼저 읽을까'만
    정하므로 놓쳐도 예전 흐름 그대로 돈다.
    조건: 순빨강(초록≈파랑 — 갈색 나무·벽은 초록>파랑이라 빠짐) 덩어리가 가로로 길고(가로 ≥ 세로×3.5 — 인벤토리 칸은 네모),
    상자 가로 가운데 근처·세로 가운데보다 아래에 있고 가장자리에 닿지 않으며(메뉴 '버리기' 버튼 등 빠짐), 안에 흰 글자 획이 3~45%.
    색만 느슨하게 보면 인벤토리 화면을 자주 잘못 잡으므로 조건을 조인다."""
    if image is None or cv2 is None or getattr(image, "size", 0) == 0 or image.ndim < 3:
        return False
    b = image[:, :, 0].astype(np.int16)
    gr = image[:, :, 1].astype(np.int16)
    r = image[:, :, 2].astype(np.int16)
    red = ((r - gr >= 18) & (r - b >= 18) & (np.abs(gr - b) <= 14) & (r >= 36) & (r <= 170)).astype(np.uint8)
    n, _lab, st, _ = cv2.connectedComponentsWithStats(red, 8)
    g = _gray(image)
    H, W = g.shape[:2]
    min_w = max(36, int(W * 0.05))
    max_h = max(64, int(H * 0.45))
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if h < 9 or h > max_h or w < min_w or w < 3.5 * h:
            continue
        if abs((x + w / 2) - W / 2) > W * 0.12:  # 띠는 화면 가로 가운데
            continue
        if x <= 0 or y <= 0 or x + w >= W or y + h >= H:  # 상자 가장자리에 걸친 것은 띠가 아니라 큰 UI 조각
            continue
        if y + h / 2 < H * 0.5:  # 띠는 정가운데보다 아래(1440p 에서 +50px 쯤)
            continue
        if area / float(w * h) < 0.5:
            continue
        bright = float((g[y:y + h, x:x + w] > 110).mean())
        if 0.03 <= bright <= 0.45:
            return True
    return False


def has_label(image: np.ndarray | None) -> bool:
    """레이드 바닥 아이템 이름표(검은 상자 + 흰 글자)가 캡처에 있나. 판정 불가는 True."""
    if image is None or cv2 is None or getattr(image, "size", 0) == 0:
        return True
    return find_panel(image, need_border=False) is not None
