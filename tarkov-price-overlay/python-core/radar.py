"""레이더(미니맵 1단계) — 게임 메모리를 읽지 않는다.

- 내 위치·방향: EFT가 스크린샷을 저장할 때 파일명에 적는 좌표와 회전값
  `2026-10-26[01-30]_30.24, 1.62, 21.55_0.00000, 0.97307, 0.00000, 0.23051_15.47 (0).png`
  (x, y, z / 쿼터니언 qx, qy, qz, qw / 속도). 그래서 위치는 사용자가 스크린샷을 찍을 때만 갱신된다.
- 현재 맵: 게임 application 로그의 `scene preset path:maps/<preset>.bundle` 줄(시각 포함).
- 표시할 대상: tarkov.dev API 자료(데이터 라이선스 명시 없음 — 사이트 코드 MIT·API 코드 GPL-3.0, 자료 출처에 EFT 위키 포함)의
  탈출구·트랜짓 좌표 + 퀘스트 트래커가 아는
  '진행 중' 퀘스트의 목표 좌표(zones·possibleLocations).

방향은 '내가 바라보는 쪽 = 위'인 상대 각도로만 준다. 지도 북쪽 기준 방위는 맵마다 회전이 달라
잘못 알려 줄 위험이 있어 1단계에서는 쓰지 않는다.
"""
from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Optional

import extract_conditions
import map_labels
import extract_current
import quest_ko
import json
from fileio import atomic_write_bytes, atomic_write_text  # 원자적 쓰기
import sys

log = logging.getLogger("radar")

# ── 스크린샷 파일명 ───────────────────────────────────────────────
_NUM = r"-?\d+(?:\.\d+)?"
SHOT_RE = re.compile(
    rf"^(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\[(?P<h>\d{{1,2}})-(?P<m>\d{{2}})\]_"
    rf"(?P<x>{_NUM}), (?P<y>{_NUM}), (?P<z>{_NUM})_"
    rf"(?P<qx>{_NUM}), (?P<qy>{_NUM}), (?P<qz>{_NUM}), (?P<qw>{_NUM})"
)
SHOT_EXT = (".png", ".jpg", ".jpeg", ".bmp")


def parse_shot_name(name: str) -> Optional[dict]:
    """파일명 → {x, y, z, qx, qy, qz, qw}. 좌표가 없는 스크린샷(메뉴 등)은 None."""
    m = SHOT_RE.match(name)
    if not m:
        return None
    try:
        return {k: float(m.group(k)) for k in ("x", "y", "z", "qx", "qy", "qz", "qw")}
    except ValueError:
        return None


def heading_deg(qx: float, qy: float, qz: float, qw: float) -> Optional[float]:
    """쿼터니언이 가리키는 앞 방향(+z 축 회전)을 수평면 각도로. 0 = +z, 90 = +x (Unity, y가 위).
    위아래를 거의 수직으로 보고 있으면 수평 방향이 정해지지 않아 None."""
    fx = 2.0 * (qx * qz + qw * qy)
    fz = 1.0 - 2.0 * (qx * qx + qy * qy)
    if math.hypot(fx, fz) < 1e-6:
        return None
    return (math.degrees(math.atan2(fx, fz)) + 360.0) % 360.0


def relative(px: float, pz: float, heading: Optional[float], tx: float, tz: float) -> tuple[float, Optional[float]]:
    """(수평 거리 m, 상대 각도). 상대 각도 0 = 정면, +90 = 오른쪽, -90 = 왼쪽, ±180 = 뒤.
    방향을 모르면 각도는 None."""
    dx, dz = tx - px, tz - pz
    dist = math.hypot(dx, dz)
    if heading is None:
        return dist, None
    bearing = math.degrees(math.atan2(dx, dz))
    rel = ((bearing - heading + 540.0) % 360.0) - 180.0
    return dist, rel


# ── 맵 판정 (게임 로그) ───────────────────────────────────────────
# 프리셋 이름 → tarkov.dev normalizedName. 원본 표는 karpitony/eft-where-am-i(MIT)의
# LogWatcherService를 참고했고, 이 PC 실로그(2026-10)로 city_preset·shopping_mall·
# customs_preset·factory_day_preset·sandbox_start_preset을 확인했다.
PRESET_MAP = {
    "customs_preset": "customs", "bigmap": "customs",
    "woods_preset": "woods", "woods": "woods",
    "shoreline_preset": "shoreline", "shoreline": "shoreline",
    "shopping_mall": "interchange", "interchange": "interchange",
    "rezerv_base_preset": "reserve", "rezervbase": "reserve",
    "lighthouse_preset": "lighthouse", "lighthouse": "lighthouse",
    "city_preset": "streets-of-tarkov", "tarkovstreets": "streets-of-tarkov",
    "factory_day_preset": "factory", "factory4_day": "factory",
    "factory_night_preset": "night-factory", "factory4_night": "night-factory",
    "sandbox_preset": "ground-zero", "sandbox_start_preset": "ground-zero", "sandbox": "ground-zero",
    "sandbox_high_preset": "ground-zero-21", "sandbox_high": "ground-zero-21",
    "laboratory_preset": "the-lab", "laboratory": "the-lab",
    "labyrinth_preset": "the-labyrinth", "labyrinth": "the-labyrinth",
    "end_of_line_preset": "end-of-the-line",  # 게임 1.4.0.0 새 맵(게임 맵 묶음 파일 이름)
}
# 새 맵이 나오면 여기에 '<로그의 프리셋 이름>': '<맵 slug>' 한 줄을 넣는다. 지도 자료 문서에 아직 없는 맵은
# 아래 NEW_MAP_NAMES 에 보일 이름도 넣는다(없으면 slug 가 그대로 보인다).
NEW_MAP_NAMES: dict[str, str] = {
    "end-of-the-line": "End of the Line",  # 게임 1.4.0.0 새 맵
}
# 처음 보는 프리셋은 이름에 든 단어로 추측한다(프리셋 이름 변경·같은 맵의 변형 대비).
# 다만 그 단어가 이름의 한 토막이고 나머지가 '변형' 낱말뿐일 때만 — 새 맵 이름에 옛 맵 낱말이 섞여 있으면
# (예: 리저브와 이어진 새 벙커) 엉뚱한 맵 지도가 뜨는 것보다 '맵 모름'이 낫다.
_PRESET_VARIANT_WORDS = {"preset", "day", "night", "event", "dark", "start", "high", "base", "new", "old", "v"}
_PRESET_HINTS = [("labyrinth", "the-labyrinth"), ("terminal", "terminal"), ("icebreaker", "icebreaker"),
                 ("laboratory", "the-lab"), ("lighthouse", "lighthouse"), ("shoreline", "shoreline"),
                 ("rezerv", "reserve"), ("woods", "woods"), ("customs", "customs"), ("city", "streets-of-tarkov"),
                 ("shopping", "interchange"), ("factory", "factory"), ("sandbox", "ground-zero")]
PRESET_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\.\d+\|.*scene preset path:maps/([A-Za-z0-9_]+)\.bundle")


def map_from_preset(preset: str) -> Optional[str]:
    p = (preset or "").lower()
    if p in PRESET_MAP:
        return PRESET_MAP[p]
    parts = [x for x in re.split(r"[_\d]+", p) if x]
    for word, slug in _PRESET_HINTS:
        if word in parts and all(x == word or x in _PRESET_VARIANT_WORDS for x in parts):
            return slug
    return None


def parse_preset_lines(text: str) -> list[tuple[float, str, str]]:
    """application 로그 본문 → [(epoch 초, 프리셋, 맵 slug 또는 '')]"""
    out = []
    for line in text.splitlines():
        if "scene preset path" not in line:
            continue
        m = PRESET_RE.match(line)
        if not m:
            continue
        try:
            ts = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))  # 로그는 PC 현지 시각
        except ValueError:
            continue
        out.append((ts, m.group(2), map_from_preset(m.group(2)) or ""))
    return out


# 맵을 불러온 뒤 이보다 오래 지난 스크린샷은 다른 레이드일 수 있어 맵을 '모름'으로 둔다
MAX_RAID_AGE_SEC = 2 * 3600

# ── 레이드 끝 ───────────────────────────────────────────────
# 은신처 로딩은 'scene preset path' 줄을 안 남겨, 레이드가 끝난 뒤 은신처·메뉴에서 찍은 스크린샷이
# '직전 맵 로딩(2시간 안)'으로 지난 레이드 맵 좌표가 된다.
# 은신처는 누구나 같은 구조라 여러 사람 점이 겹쳐 공유 지도에 가짜 언덕까지 생긴다.
# 끝 = 그 로딩 뒤 처음 나오는 backend '/client/match/local/end'(PvE) · application 'GameStarted' 뒤 'PrepareSelectedProfileLocally'
# (메뉴로 돌아옴) · 다음 맵 로딩. 끝 기록이 없으면(강제 종료 등) 로딩 뒤 2시간.
RAID_END_SLACK_SEC = 3  # 끝과 같은 초에 찍힌 탈출 순간 스크린샷은 레이드 안으로
_MARK_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
# 메뉴 화면 고정 카메라 방향(좌표 스크린샷 이름에 붙는 쿼터니언) — 어느 맵에서 찍혀도 같은 값이다
MENU_CAM_Q = (0.41849, 0.37487, -0.19514, 0.80390)


def parse_raid_marks(text: str) -> list[tuple[float, str]]:
    """application·backend 로그 본문 → [(epoch 초, 'started'|'menu'|'end')] 레이드 끝 판정용 신호."""
    out = []
    for line in text.splitlines():
        if "GameStarted" in line:
            kind = "started"
        elif "PrepareSelectedProfileLocally" in line:
            kind = "menu"
        elif "/client/match/local/end" in line:
            kind = "end"
        else:
            continue
        m = _MARK_TS_RE.match(line)
        if not m:
            continue
        try:
            out.append((time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")), kind))
        except ValueError:
            continue
    return out


def raid_ends(events: list[tuple[float, str, str]], marks: list[tuple[float, str]]) -> dict[float, float]:
    """맵 로딩 시각 → 그 레이드가 끝난 시각. 끝 = 로딩 뒤 처음 나오는 'end'·다음 로딩·('started' 뒤) 'menu', 없으면 로딩 + 2시간."""
    seq = sorted([(e[0], "load") for e in events] + list(marks))
    out: dict[float, float] = {}
    for i, (t, k) in enumerate(seq):
        if k != "load" or t in out:
            continue
        end, started = t + MAX_RAID_AGE_SEC, False
        for t2, k2 in seq[i + 1:]:
            if t2 - t > MAX_RAID_AGE_SEC:
                break
            if t2 <= t:
                continue
            if k2 == "started":
                started = True
            elif k2 in ("end", "load") or (k2 == "menu" and started):
                end = t2
                break
        out[t] = end
    return out


def is_menu_camera(pose: Optional[dict]) -> bool:
    """메뉴 화면 고정 카메라로 찍은 좌표 스크린샷인지(방향 쿼터니언이 MENU_CAM_Q)."""
    if not pose:
        return False
    try:
        q = (float(pose["qx"]), float(pose["qy"]), float(pose["qz"]), float(pose["qw"]))
    except (KeyError, TypeError, ValueError):
        return False
    return all(abs(a - b) < 1e-4 for a, b in zip(q, MENU_CAM_Q))

# ── 레이드 진영(PMC/스캐브) ────────────────────────────────
# 로그인 때 고른 본 캐릭터(PMC) 프로필이 'PrepareSelectedProfileLocally/CompleteSelectedProfile ProfileId:<id>'(옛 버전 'SelectProfile') 로,
# 레이드 시작이 'NetworkGameCreate profileStatus: 'Profileid: <id>' 로 남는다. 스캐브 레이드는 스캐브 프로필(다른 id)로
# 들어간다 → 같으면 PMC, 다르면 스캐브. 프로필 id 는 판정에만 쓰고 어디에도 내보내지 않는다.
SIDE_SEL_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)[^|]*\|.*?(?:PrepareSelectedProfileLocally|CompleteSelectedProfile|SelectProfile) ProfileId:([0-9a-f]{24})")
SIDE_RAID_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)[^|]*\|.*?NetworkGameCreate profileStatus: 'Profileid: ([0-9a-f]{24})")


def parse_side_lines(text: str) -> list[tuple[float, str, str]]:
    """application 로그 본문 → [(epoch 초, 'sel'|'raid', 프로필 id)]"""
    out = []
    for line in text.splitlines():
        if "ProfileId:" not in line and "profileStatus" not in line:
            continue
        m = SIDE_SEL_RE.match(line)
        kind = "sel"
        if not m:
            m = SIDE_RAID_RE.match(line)
            kind = "raid"
        if not m:
            continue
        try:
            ts = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        out.append((ts, kind, m.group(2)))
    return out


def raid_side_at(evs: list[tuple[float, str, str]], shot_ts: float, since: Optional[float] = None) -> Optional[str]:
    """스크린샷 시각의 레이드가 'pmc'|'scav'. 레이드 시작 기록·그 전 본 프로필 기록이 없거나 너무 오래됐으면 None.
    since = 이번 레이드 맵 로딩 시각 — 그보다 앞선 레이드 줄은 지난 레이드 것이라 쓰지 않는다(진영 줄은 로딩 뒤에 찍힌다).
    진영 줄이 없는 레이드(PVE 세관 등)에서 앞선 레이드의 줄로 판정하지 않게 한다."""
    raid = None
    for ev in evs:
        if ev[1] == "raid" and ev[0] <= shot_ts + 5 and (since is None or ev[0] >= since) and (raid is None or ev[0] >= raid[0]):
            raid = ev
    if not raid or shot_ts - raid[0] > MAX_RAID_AGE_SEC:
        return None
    sel = None
    for ev in evs:
        if ev[1] == "sel" and ev[0] <= raid[0] and (sel is None or ev[0] >= sel[0]):
            sel = ev
    if not sel:
        return None
    return "pmc" if sel[2] == raid[2] else "scav"


def side_from_exits(map_slug: Optional[str], names: list[str]) -> Optional[str]:
    """내 탈출구(탈출구 목록 스크린샷에서 읽은 영어 원문 이름) → 'pmc'|'scav'|None.
    PVE 는 시내(Streets) 말고는 로그에 레이드 프로필 줄(NetworkGameCreate)이 없어 raid_side_at 이 늘 None 이다.
    탈출구는 위키 표(extract_current)에 진영이 있다.
    다른 이름 안에 통째로 든 이름은 뺀다('Path to Lighthouse' 를 읽다 스캐브 전용 'Lighthouse' 도 잡힌다).
    한쪽이 2개 이상이고 다른 쪽의 3배 이상일 때만 판정(공용은 세지 않음)."""
    if not map_slug or not names:
        return None
    keys = {n: extract_current.norm(n) for n in names}
    kept = [n for n in names if keys[n] and not any(o != n and keys[n] != keys[o] and keys[n] in keys[o] for o in names)]
    pmc = scav = 0
    for n in kept:
        _keep, fac, _k = extract_current.lookup(map_slug, n)
        if fac == "pmc":
            pmc += 1
        elif fac == "scav":
            scav += 1
    if pmc >= 2 and pmc >= 3 * scav:
        return "pmc"
    if scav >= 2 and scav >= 3 * pmc:
        return "scav"
    return None


def browse_only(slug: str, shot: Optional[dict], shot_event, now: float) -> bool:
    """직접 고른 맵을 내 위치 없이 보여 줄지. 스크린샷이 없거나, 마지막 스크린샷이 다른 맵에서 찍은 것이거나,
    어느 맵인지 모르는 오래된 것이면 True(그 좌표를 고른 맵에 찍으면 엉뚱한 자리가 된다).
    같은 맵에서 찍은 것은 오래돼도 쓴다 — 그 맵에서 마지막으로 있던 자리. shot_event = 그 스크린샷의 로딩 사건을 주는 함수."""
    if not shot:
        return True
    try:
        ev = shot_event() if shot_event else None
    except Exception:  # noqa: BLE001 — 로그를 못 읽으면 모르는 것으로
        ev = None
    own = (ev[2] or None) if ev else None
    own = EVENT_MAPS.get(own, own)
    if own:
        return MAP_BASE.get(own, own) != MAP_BASE.get(slug, slug)
    return now - float(shot.get("ts") or 0) > MAX_RAID_AGE_SEC


def map_event_at(events: list[tuple[float, str, str]], shot_ts: float,
                 ends: Optional[dict[float, float]] = None) -> Optional[tuple[float, str, str]]:
    """스크린샷 시각에 열려 있던 맵의 로딩 사건 (시각, preset, slug) — 시각 = 이번 레이드를 가르는 열쇠(내 탈출구 기억용).
    ends(raid_ends 결과)를 주면 레이드가 끝난 뒤(끝 + 3초 넘어) 찍은 스크린샷은 None(은신처·메뉴)."""
    best = None
    for ev in events:
        if ev[0] <= shot_ts + 5 and (best is None or ev[0] >= best[0]):
            best = ev
    if not best or shot_ts - best[0] > MAX_RAID_AGE_SEC:
        return None
    if ends is not None and shot_ts > ends.get(best[0], best[0] + MAX_RAID_AGE_SEC) + RAID_END_SLACK_SEC:
        return None
    return best


def loading_after(events: list[tuple[float, str, str]], shot_ts: Optional[float], now: float) -> Optional[tuple[float, str, str]]:
    """마지막 스크린샷 뒤에 시작한 맵 로딩(시각, preset, slug) — 새 레이드에 들어가는 중이거나 들어와서 아직 안 찍었다.
    게임은 로딩 화면이 시작될 때 'scene preset path' 줄을 쓴다
    (레이드 시작 1~2분 전). 스크린샷만 기다리면 첫 스크린샷 전까지
    지도가 지난 레이드 맵으로 남는다. 맵 이름을 모르는 로딩(은신처 등)·2시간 넘은 로딩·스크린샷과 5초 안(map_event_at 이
    그 스크린샷 레이드로 보는 범위)은 뺀다."""
    if not events:
        return None
    last = max(events)
    if not last[2] or now - last[0] > MAX_RAID_AGE_SEC:
        return None
    if shot_ts is not None and last[0] <= shot_ts + 5:
        return None
    return last


def map_at(events: list[tuple[float, str, str]], shot_ts: float,
           ends: Optional[dict[float, float]] = None) -> tuple[Optional[str], Optional[str]]:
    """스크린샷 시각에 열려 있던 맵 (slug, preset). 스크린샷보다 늦은 로딩은 무시(5초 여유). ends 를 주면 레이드 끝 뒤는 (None, None)."""
    best = map_event_at(events, shot_ts, ends)
    if not best:
        return None, None
    return (best[2] or None), best[1]


# ── 내 탈출구 ─────────────────────────────────────────────
# 탈출구 목록(O)을 연 채 스크린샷을 찍으면 거기 있는 탈출구만 지도에 낸다. 게임은 레이드마다 쓸 수 있는 탈출구가
# 정해져 있고 목록 창 오른쪽 위에 이름이 찍힌다(한국어 클라이언트도 탈출구 이름은 영어 원문).
# 오른쪽 위의 라임 초록 띠(목록 머리·'탈출구에 머무르십시오')를 픽셀로 먼저 가려(실사진: 띠 있음 0.09+, 없음 ≤0.0013)
# 그 사진만 영어 OCR → 이 맵 탈출구 영어 이름과 맞춘다. 탈출구 안에 서 있을 때 띠는 탈출구 하나만 보이므로 2개 이상
# 맞았을 때만 목록으로 인정하고, 같은 레이드 안에서 여러 번 읽으면 합친다.
EXFIL_GREEN_MIN = 0.02


def exfil_banner(path: Path) -> bool:
    import numpy as np
    from PIL import Image

    im = np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)
    h, w, _ = im.shape
    c = im[: int(h * 0.25), int(w * 0.55):]
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    m = (g > 150) & (g - r > 25) & (g - b > 70) & (r > 90)
    return float(m.mean()) >= EXFIL_GREEN_MIN


def exfil_list_box(im) -> Optional[tuple[int, int]]:
    """탈출구 목록 머리(라임 초록 띠)의 왼쪽 x·아래 y — 목록 열만 잘라 읽으려고. 띠를 못 찾으면 None."""
    import numpy as np

    a = np.asarray(im, dtype=np.int16)
    h, w, _ = a.shape
    x_off = int(w * 0.45)
    top = a[: int(h * 0.25), x_off:]
    r, g, b = top[..., 0], top[..., 1], top[..., 2]
    ys, xs = np.nonzero((g > 150) & (g - r > 25) & (g - b > 70) & (r > 90))
    if len(xs) < 50:
        return None
    return int(np.percentile(xs, 1)) + x_off, int(np.percentile(ys, 99))


def _join_rows(res: list, tol: Optional[float] = None) -> list[str]:
    """OCR 조각을 같은 높이끼리 x 순서로 이어 한 줄로('Primorsky Ave' / 'V-Ex' / 'Taxi' 로 나뉘면 이름이 안 맞는다).
    같은 줄 기준은 글자 높이의 절반 — 넉넉히 잡으면 두 줄로 접힌 이름의 아랫줄('Parking')이 같은 줄로 붙어 앞에 온다."""
    items = []
    heights = []
    for box, t, conf in res:
        if conf <= 0.2:
            continue
        ys = [pt[1] for pt in box]
        items.append(((min(ys) + max(ys)) / 2, min(pt[0] for pt in box), t))
        heights.append(max(ys) - min(ys))
    if tol is None:
        tol = (sorted(heights)[len(heights) // 2] * 0.5) if heights else 8
    items.sort()
    rows: list[list] = []
    for yc, x, t in items:
        if rows and abs(rows[-1][0] - yc) <= tol:
            rows[-1][1].append((x, t))
        else:
            rows.append([yc, [(x, t)]])
    return [" ".join(t for _, t in sorted(r[1])) for r in rows]


def read_exfil_lines(path: Path, lang: str = "en") -> list[str]:
    """탈출구 목록 사진 → 줄 글자들. 화면 오른쪽 위를 통째로 영어로 읽던 것(시내 6개 중 4개) → 초록 띠 아래 목록 열만,
    한국어 게임이면 한국어+영어로('탈출지점05 Klimov Street (조명탄 탈출구)' 처럼 한글이 섞인 줄을 영어 전용은 버렸다),
    같은 높이 조각은 한 줄로. 띠를 못 찾으면 예전 영역."""
    import numpy as np
    from PIL import Image

    import ocr

    im = Image.open(path).convert("RGB")
    w, h = im.size
    box = exfil_list_box(im)
    if box:
        x0, y1 = box
        crop = im.crop((x0, y1, w, min(h, y1 + int(h * 0.45))))
    else:
        crop = im.crop((int(w * 0.55), 0, w, int(h * 0.5)))
    langs = ("ko", "en") if lang == "ko" else ("en",)  # ko+en 은 앱 시작 때 이미 올라와 있다(main.py)
    res = ocr._get_reader(langs).readtext(np.asarray(crop), detail=1, paragraph=False)
    return _join_rows(res)


def match_exfils(lines: list[str], names: list[str], alias: Optional[dict] = None) -> set[str]:
    """OCR 줄 → 맞는 탈출구 영어 이름들. 줄 앞의 번호('게임종료01' → 숫자 찌꺼기)는 무시하고 이름이 들어 있으면 맞춤,
    아니면 비슷한 이름(0.8 이상). 끝 괄호를 뺀 이름도 열쇠로 — 원문 'Klimov Street (Flare)' 가 한국어 게임 화면엔
    'Klimov Street (조명탄 탈출구)'. 괄호를 빼면 다른 탈출구와 같아지는 이름은 빼지 않는다.
    alias = {게임 화면 이름: 영어 이름}(exfil_aliases) — 한국어판 화면은 ko 자료 문자열('Warehouse 17')이라 영어판
    이름('Gate Near Medblock')으로만 맞추면 비슷한 다른 탈출구('Warehouse 4')로 잘못 맞는다. 맞춘 결과는 영어 이름으로 돌려준다."""
    import difflib

    alias = {a: e for a, e in (alias or {}).items() if a and e}
    names = list(names) + [a for a in alias if a not in names]

    def norm(s: str) -> str:
        # 영어 화면 'Gate 0' 이 'Gate @' 로 읽히면 '@' 가 지워져 'gate' 만 남고 Gate 0/2/3 과
        # 똑같이 닮아 목록 앞의 Gate 2 가 골라진다 → 탈출구 이름에 없는 '@' 는 0 으로
        return re.sub(r"[^a-z0-9]+", " ", (s or "").replace("@", "0").lower()).strip()

    keys = {norm(n): n for n in names if n and len(norm(n)) >= 4}
    bare: dict[str, list[str]] = {}
    for n in names:
        b = norm(re.sub(r"\s*\([^)]*\)\s*$", "", n or ""))
        if len(b) >= 4 and b != norm(n):
            bare.setdefault(b, []).append(n)
    for b, ns in bare.items():
        if len(ns) == 1 and b not in keys:
            keys[b] = ns[0]
    def words_in(key: str, line_words: list[str]) -> bool:
        """이름의 3자 이상 단어가 줄에 순서 상관없이 다 있다(한 글자 틀림 정도는 0.8 유사도로 허용)."""
        kw = [w for w in key.split() if len(w) >= 3]
        if len(kw) < 2:
            return False
        return all(any(w == lw or difflib.SequenceMatcher(None, w, lw).ratio() >= 0.8 for lw in line_words) for w in kw)

    def jumbled(line_words: list[str]) -> list[str]:
        """단어 순서가 바뀌고 글자도 틀린 긴 이름(리저브 'Maentaing Hale in the Wall by the' = 'Hole in the Wall by the
        Mountains'). 단어 수가 같고 짝지은 단어의 평균 닮음 0.85 이상·가장 나쁜 짝 0.55 이상, 그중 가장 닮은 이름 하나."""
        lw = [w for w in line_words if not w.isdigit()]
        best = (0.0, "")
        for k, n in keys.items():
            kw = k.split()
            if len(kw) < 3 or len(kw) != len(lw):
                continue
            left, rs = list(lw), []
            for w in sorted(kw, key=len, reverse=True):
                r, g = max((difflib.SequenceMatcher(None, w, x).ratio(), x) for x in left)
                left.remove(g)
                rs.append(r)
            if min(rs) >= 0.55 and sum(rs) / len(rs) >= 0.85 and sum(rs) / len(rs) > best[0]:
                best = (sum(rs) / len(rs), n)
        return [best[1]] if best[1] else []

    out: set[str] = set()
    singles = list(lines)
    # 두 줄로 접힌 긴 이름('Cardinal Apartment Complex' / 'Parking')도 맞게 이웃 줄을 이어 붙인 것도 본다
    for i, ln in enumerate(singles + [a + " " + b for a, b in zip(lines, lines[1:])]):
        l = norm(ln)
        hit = [n for k, n in keys.items() if k in l]
        if not hit:
            tail = re.sub(r"^[0-9 ]+", "", l)
            m = difflib.get_close_matches(tail, list(keys), n=2, cutoff=0.8)
            # 1등과 같은 점수의 다른 후보가 있으면 고르지 않는다('gate' → Gate 0·2·3 이 모두 0.8)
            if len(m) == 2 and difflib.SequenceMatcher(None, tail, m[0]).ratio() == difflib.SequenceMatcher(None, tail, m[1]).ratio():
                m = []
            hit = [keys[m[0]]] if m else []
        if not hit and i < len(singles):
            # 줄 번호가 두 줄 가운데면 OCR 이 '게임종료03 rarking' 으로 묶어 'rarking Cardinal Apartment Complex'
            # 처럼 단어 순서가 바뀐다 → 한 줄 안에서만 단어 단위로(이웃 줄을 이은 것엔 안 씀 — 다른 탈출구 단어가 섞일 수 있다)
            lw = l.split()
            hit = [n for k, n in keys.items() if words_in(k, lw)] or jumbled(lw)
        out.update(hit)
    return {alias.get(n, n) for n in out}


def _exit_keys(ex: dict) -> set:
    """탈출구의 내부 이름들 — 지금 이름과 옛 이름(altNames). 퀘스트의 exitName 은 옛 이름을 쓰기도 한다."""
    return {str(n).strip() for n in [ex.get("name"), *(ex.get("altNames") or [])] if n}


def exfil_names(slug: str, mode: str = "regular") -> list[str]:
    """이 맵 탈출구의 영어 원문 이름(그 모드 지도의 extracts[].en 과 같은 값)."""
    maps_doc = _mode_maps(mode)
    loc_en = _mode_loc(mode, "en")
    for m in maps_doc.values():
        if m.get("normalizedName") == slug:
            # 우리 표에 손으로 더한 탈출구도(O 목록에 나오면 '열린 탈출구'로 잡히게 — 모드와 상관없이, 화면이 고른다)
            names = [_loc(loc_en, ex.get("name"), ex.get("name")) for ex in m.get("extracts") or []]
            keys = {extract_current.norm(n) for n in names}
            screen = EXFIL_SCREEN_NAMES.get(slug) or {}  # 지도 자료에 다른 이름으로 이미 있으면 그 이름으로 읽는다(exfil_aliases)
            return names + list(dict.fromkeys(ex["name"] for md in ("regular", "pve", "pvp-season") for ex in extract_current.extra_extracts(slug, md)
                                              if screen.get(ex["name"]) not in keys))
    return []


# 게임 탈출구 목록에 지도 자료와 다른 이름으로 나오는 탈출구: {맵: {화면 이름: 탈출구 표의 이름}}
EXFIL_SCREEN_NAMES: dict[str, dict[str, str]] = {
    "woods": {"Abandoned UN Post": "northernunroadblock"},
    "lighthouse": {"Road to Military Base V-Ex": "roadtoreservevex"},
}


def exfil_aliases(slug: str, lang: str, mode: str = "regular") -> dict:
    """{게임 화면(lang) 탈출구 이름: 영어 이름} — 영어판과 글자가 다른 것만. 한국어판 O 목록은 ko 자료 문자열
    ('Scav checkpoint'·'Warehouse 17')을 그대로 보여 준다. 영어 화면이면 빈 표."""
    maps_doc = _mode_maps(mode)
    loc_en = _mode_loc(mode, "en")
    out: dict = {}
    screen = EXFIL_SCREEN_NAMES.get(slug) or {}
    for m in maps_doc.values():
        if m.get("normalizedName") != slug:
            continue
        for ex in m.get("extracts") or []:
            en = _loc(loc_en, ex.get("name"), ex.get("name"))
            for alt in ex.get("altNames") or []:  # 새 이름과 합친 옛 이름으로 화면에 나오면 새 이름으로
                old = _loc(loc_en, alt, alt)
                if en and old and old != en:
                    out.setdefault(old, en)
            for shown, key in screen.items():
                if en and extract_current.lookup(slug, en)[2] == key:
                    out.setdefault(shown, en)
    if not lang or lang == "en":
        return out
    loc = _mode_loc(mode, lang)
    for m in maps_doc.values():
        if m.get("normalizedName") != slug:
            continue
        for ex in m.get("extracts") or []:
            en = _loc(loc_en, ex.get("name"), ex.get("name"))
            shown = _loc(loc, ex.get("name"), None)
            if shown and en and shown != en:
                out.setdefault(shown, en)
    return out


# ── 스크린샷 폴더 ─────────────────────────────────────────────────
def screenshots_dir() -> Optional[Path]:
    """문서 폴더는 OneDrive 등으로 옮겨져 있을 수 있어 셸 폴더 레지스트리부터 본다."""
    cands: list[Path] = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, "Personal")
            cands.append(Path(os.path.expandvars(val)))
    except Exception:
        pass
    home = Path(os.path.expanduser("~"))
    cands.append(home / "Documents")
    if os.environ.get("OneDrive"):
        cands.append(Path(os.environ["OneDrive"]) / "Documents")
    for d in cands:
        p = d / "Escape from Tarkov" / "Screenshots"
        if p.is_dir():
            return p
    return None


class _ShotWatcher:
    """가장 최근 '좌표 스크린샷'. 폴더 수정 시각이 그대로면 다시 훑지 않는다(초당 폴링 대비)."""

    def __init__(self) -> None:
        self._dir_key = None
        self._latest: Optional[dict] = None

    def latest(self, folder: Path) -> Optional[dict]:
        try:
            st = folder.stat()
        except OSError:
            return None
        key = (str(folder), st.st_mtime_ns)
        if key == self._dir_key:
            return self._latest
        best = None
        try:
            with os.scandir(folder) as it:
                for ent in it:
                    n = ent.name
                    if not n.lower().endswith(SHOT_EXT) or "]_" not in n:
                        continue
                    try:
                        mt = ent.stat().st_mtime
                    except OSError:
                        continue
                    if best is None or mt > best[0]:
                        pose = parse_shot_name(n)
                        if pose:
                            best = (mt, n, pose)
        except OSError:
            return self._latest
        self._dir_key = key
        self._latest = None if best is None else {"ts": best[0], "name": best[1], **best[2]}
        return self._latest


class _LogMaps:
    """최근 로그 폴더들의 맵 로딩 기록. 파일 크기가 그대로면 다시 읽지 않는다."""

    def __init__(self) -> None:
        self._files: dict[str, tuple[int, list, list]] = {}

    def _read(self, folders: list[Path]) -> list[tuple[list, list]]:
        out = []
        for f in folders:
            for lf in f.glob("*application*.log"):
                try:
                    size = lf.stat().st_size
                except OSError:
                    continue
                key = str(lf)
                hit = self._files.get(key)
                if not (hit and hit[0] == size):
                    try:
                        text = lf.read_text(encoding="utf-8", errors="ignore")
                        hit = (size, parse_preset_lines(text), parse_side_lines(text), parse_raid_marks(text))
                    except OSError:
                        hit = (size, [], [], [])
                    self._files[key] = hit
                out.append((hit[1], hit[2], hit[3]))
        return out

    def events(self, folders: list[Path]) -> list[tuple[float, str, str]]:
        return sorted(e for evs, _, _ in self._read(folders) for e in evs)

    def sides(self, folders: list[Path]) -> list[tuple[float, str, str]]:
        """[(시각, 'sel'|'raid', 프로필 id)] — 레이드 진영 판정용(raid_side_at)"""
        return sorted(e for _, sd, _ in self._read(folders) for e in sd)

    def raid_state(self, folders: list[Path]) -> Optional[dict]:
        """레이드 중인지 끝났는지(끝나면 앱이 미니맵을 숨긴다): 가장 최근 로그 폴더(지금 게임 세션)의 application 로그로
        {'state': 'raid'|'out'|'menu', 'ts': 그 상태가 된 시각}. 맵 로딩·레이드 시작 뒤 메뉴(PrepareSelectedProfileLocally)가
        나오면 'out'(레이드가 끝나 은신처·메뉴) — 레이드 끝 몇 초 안에 찍힌다.
        backend 의 /client/match/local/end 는 늘 찍히지는 않아 쓰지 않는다. 로딩·시작이 마지막이면 'raid',
        세션에 레이드가 없었으면 'menu'. 폴더가 없으면 None."""
        if not folders:
            return None
        rows = self._read(folders[-1:])
        seq = sorted([(t, "load") for evs, _, _ in rows for (t, _p, _m) in evs] +
                     [(t, k) for _, _, mk in rows for (t, k) in mk if k in ("started", "menu")])
        state, ts = "menu", None
        for t, k in seq:
            if k in ("load", "started"):
                state, ts = "raid", t if state != "raid" else ts
            elif k == "menu" and state == "raid":
                state, ts = "out", t
        return {"state": state, "ts": ts}


class _GameAlive:
    """레이드 끝 화면·레이드 안에서 게임을 꺼 버리면 로그에 끝 줄이 없어
    상태가 계속 'raid' 로 남는다. 상태가 'raid' 인 동안만 10초마다
    실행 중인 프로그램 이름을 훑어(프로그램을 열지 않는다) 게임이 사라졌으면 'out' 으로 본다. 이 앱이 켜진 뒤 게임을 한 번이라도
    봤을 때만 — 이름을 못 훑는 PC 에서는 예전처럼 로그만 쓴다."""

    EVERY_SEC = 10.0
    EXE = "escapefromtarkov.exe"

    def __init__(self) -> None:
        self._at = 0.0
        self._seen = False  # 이 앱이 켜진 뒤 게임을 본 적이 있다
        self._gone_at: Optional[float] = None
        self._gone_n = 0

    @staticmethod
    def running() -> Optional[bool]:
        """게임이 켜져 있나. 훑지 못하면 None."""
        try:
            import ctypes
            from ctypes import wintypes

            class PE(ctypes.Structure):
                _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                            ("heap", ctypes.c_size_t), ("mod", wintypes.DWORD), ("threads", wintypes.DWORD),
                            ("ppid", wintypes.DWORD), ("pri", ctypes.c_long), ("flags", wintypes.DWORD),
                            ("exe", ctypes.c_wchar * 260)]

            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
            k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
            k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PE)]
            k.CloseHandle.argtypes = [wintypes.HANDLE]
            h = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
            if not h or h == wintypes.HANDLE(-1).value:
                return None
            try:
                e = PE()
                e.dwSize = ctypes.sizeof(PE)
                ok = k.Process32FirstW(h, ctypes.byref(e))
                if not ok:
                    return None
                while ok:
                    if e.exe.lower() == _GameAlive.EXE:
                        return True
                    ok = k.Process32NextW(h, ctypes.byref(e))
                return False
            finally:
                k.CloseHandle(h)
        except Exception:  # noqa: BLE001 — 윈도우가 아니거나 막힌 PC
            return None

    def apply(self, rs: Optional[dict], now: Optional[float] = None) -> Optional[dict]:
        if not rs or rs.get("state") != "raid":
            return rs
        now = time.time() if now is None else now
        if now - self._at >= self.EVERY_SEC or now < self._at:
            self._at = now
            r = self.running()
            if r:
                self._seen, self._gone_at, self._gone_n = True, None, 0
            elif r is False:
                self._gone_n += 1
                if self._gone_n >= 2 and self._gone_at is None:  # 두 번 잇따라 없을 때만(훑기 한 번 놓친 것으로 내리지 않게)
                    self._gone_at = now
        if self._seen and self._gone_at is not None:
            return {"state": "out", "ts": self._gone_at}
        return rs


_game_alive = _GameAlive()


# ── 레이드 시계 ──────────────────────────────────────────────
# 게임 output 로그는 레이드가 시작될 때마다
#   GameTimer utcNow:12/13/2026 16:09:23 start:… escape:12/13/2026 16:49:23 PastTime:00:00:00.001 … (startTime:…, sessionTime:00:40:00)
# 를 남긴다. 남은 시간 = escape − utcNow 라서 PvP 스캐브처럼 진행 중인 판에
# 들어가도(PastTime 17분 등) 맞다. 판 도중 서버가 끝을 당기면 'Escape dateTime update to:<새 끝> from:<옛 끝>' 이 뒤따른다.
# 날짜 모양은 PC 언어 설정에 따라 다를 수 있어 여러 모양을 시험하고, 못 읽으면 sessionTime − PastTime.
# output 로그는 한 세션에 20MB 까지 커져 처음 한 번만 끝까지 읽고 그 뒤로는 새로 붙은 부분만 읽는다.
_CLK_TS = r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?)\|"
CLOCK_TIMER_RE = re.compile(_CLK_TS + r".*?GameTimer utcNow:(\S+ \S+) start:\S+ \S+ escape:(\S+ \S+) PastTime:([\d:.]+).*?sessionTime:([\d:.]*)\)")
CLOCK_ESC_RE = re.compile(_CLK_TS + r".*?Escape dateTime update to:(\S+ \S+) from:")
_CLK_FMTS = ("%m/%d/%Y %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S")
CLOCK_MAX_SEC = 3 * 3600  # 이보다 긴 남은 시간은 잘못 읽은 것
# 시즌 특성으로 그 판에 PMC 에게 열린 스캐브 탈출구 — 레이드가 시작될 때 output 로그에
#   [exfiltration] PMC scav exits applied (<프로필>): [ex_customs_scav_milbase_cp]
# 가 찍힌다(대괄호 안 = 탈출구 내부 이름, 여러 개면 쉼표). 프로필 번호는 읽지 않는다.
PMC_SCAV_EXITS_RE = re.compile(_CLK_TS + r".*?PMC scav exits applied \([^)]*\): \[([^\]]*)\]")


def parse_pmc_scav_exits(text: str) -> list[tuple[float, list[str]]]:
    """[(줄 시각, [탈출구 내부 이름])] — 시각 순."""
    out = []
    for ln in text.splitlines():
        m = PMC_SCAV_EXITS_RE.match(ln)
        ts = _clk_line_epoch(m.group(1)) if m else None
        if ts is not None:
            out.append((ts, [x.strip() for x in m.group(2).split(",") if x.strip()]))
    return sorted(out)


def _clk_line_epoch(ts: str) -> Optional[float]:
    try:
        return time.mktime(time.strptime(ts[:19], "%Y-%m-%d %H:%M:%S")) + (float("0" + ts[19:]) if len(ts) > 19 else 0.0)
    except ValueError:
        return None


def _clk_span(s: str) -> Optional[float]:
    """'00:17:32.8080000' → 초"""
    m = re.fullmatch(r"(?:(\d+)\.)?(\d+):(\d\d):(\d\d(?:\.\d+)?)", s or "")
    if not m:
        return None
    return int(m.group(1) or 0) * 86400 + int(m.group(2)) * 3600 + int(m.group(3)) * 60 + float(m.group(4))


def _clk_dt(s: str, fmt: str) -> Optional[float]:
    import calendar
    try:
        return float(calendar.timegm(time.strptime(s, fmt)))
    except ValueError:
        return None


def parse_clock_lines(text: str, base: Optional[dict] = None) -> tuple[Optional[dict], Optional[dict]]:
    """output 로그 본문 → (마지막 시계 {'ts': 줄 시각, 'end': 끝 시각(epoch), 'total': 레이드 전체 초|None}, 다음 읽기용 기준).
    기준(base) = 마지막 GameTimer 줄 {'ts', 'now'(utcNow epoch), 'fmt'} — 'Escape dateTime update' 줄은 utcNow 가 없어 이걸로 잰다."""
    clock = None
    for line in text.splitlines():
        if "GameTimer utcNow:" in line:
            m = CLOCK_TIMER_RE.match(line)
            if not m:
                continue
            t = _clk_line_epoch(m.group(1))
            if t is None:
                continue
            left, fmt, now_e = None, None, None
            for f in _CLK_FMTS:
                a, b = _clk_dt(m.group(2), f), _clk_dt(m.group(3), f)
                if a is not None and b is not None and 0 < b - a <= CLOCK_MAX_SEC:
                    left, fmt, now_e = b - a, f, a
                    break
            total = _clk_span(m.group(5))
            if left is None:
                past = _clk_span(m.group(4))
                if total and past is not None and 0 < total - past <= CLOCK_MAX_SEC:
                    left = total - past
            if left is None:
                continue
            base = {"ts": t, "now": now_e, "fmt": fmt}
            clock = {"ts": t, "end": t + left, "total": total}
        elif "Escape dateTime update to:" in line and base and base.get("fmt"):
            m = CLOCK_ESC_RE.match(line)
            if not m:
                continue
            t = _clk_line_epoch(m.group(1))
            e = _clk_dt(m.group(2), base["fmt"])
            if t is None or e is None or t < base["ts"]:
                continue
            left = e - (base["now"] + (t - base["ts"]))
            if 0 < left <= CLOCK_MAX_SEC:
                clock = {"ts": t, "end": t + left, "total": (clock or {}).get("total")}
    return clock, base


# BTR 출발 신호 — 시간표만으로는 예상이 정류장 한 칸(±2.5분)쯤 어긋날 수 있다. output 로그에
#   2026-12-16 01:40:29.492|…|Warn|output|Can not play a disabled audio source
#   …  Audio.Vehicles.BTR.BtrSoundController:OnReadyToDeparture(BtrReadyToDepartureEvent)
# 처럼 BTR 이 정류장을 떠나기 직전 시각이 남는다(소리가 꺼진 — 멀리 있는 — 때만 찍혀 판의 일부). 그 시각으로 앱이 노선 시간표를 맞춘다.
BTR_DEP_MARK = b"OnReadyToDeparture"
_TS_LINE_RE = re.compile(rb"(?m)^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?)\|")
BTR_DEP_KEEP = 300


def btr_departures_in(chunk: bytes, tail_ts: Optional[float] = None) -> tuple[list[float], Optional[float]]:
    """output 로그 조각 → (BTR 출발 신호 시각 목록, 조각의 마지막 시각 줄). 신호 줄은 시각이 없어 바로 앞 시각 줄(경고)의 시각을 쓴다.
    조각 맨 앞에 신호가 있으면 앞 조각의 마지막 시각(tail_ts)."""
    out: list[float] = []
    i = chunk.find(BTR_DEP_MARK)
    while i != -1:
        last = None
        for m in _TS_LINE_RE.finditer(chunk, max(0, i - 4096), i):
            last = m
        t = _clk_line_epoch(last.group(1).decode("ascii", "ignore")) if last else tail_ts
        if t is not None and (not out or t - out[-1] > 2):
            out.append(t)
        i = chunk.find(BTR_DEP_MARK, i + len(BTR_DEP_MARK))
    tail = tail_ts
    j = chunk.rfind(b"\n20")
    for m in _TS_LINE_RE.finditer(chunk, max(0, j)):
        tail = _clk_line_epoch(m.group(1).decode("ascii", "ignore")) or tail
    return out, tail


class _RaidClock:
    """가장 새 로그 폴더의 output 로그에서 마지막 레이드 시계(+ BTR 출발 신호). 파일마다 읽은 자리를 기억해 새로 붙은 부분만 읽는다."""

    def __init__(self) -> None:
        self._files: dict[str, dict] = {}
        self.pex: list[tuple[float, list[str]]] = []  # PMC 에게 열린 스캐브 탈출구 줄(시각, 내부 이름들)

    def latest(self, folder: Optional[Path]) -> Optional[dict]:
        if not folder:
            return None
        best = None
        for lf in sorted(Path(folder).glob("*output_*.log")):
            key = str(lf)
            st = self._files.get(key) or {"pos": 0, "clock": None, "base": None, "deps": [], "tail": None}
            try:
                size = lf.stat().st_size
                if size < st["pos"]:  # 파일이 새로 쓰였다
                    st = {"pos": 0, "clock": None, "base": None, "deps": [], "tail": None}
                if size > st["pos"]:
                    with open(lf, "rb") as fh:
                        fh.seek(st["pos"])
                        chunk = fh.read(size - st["pos"])
                    cut = chunk.rfind(b"\n") + 1  # 덜 쓰인 마지막 줄은 다음에
                    if cut > 0:
                        # 시계 줄만 골라 글자로 바꾼다(20MB 전부를 줄 단위로 훑지 않게)
                        keep = [ln for ln in chunk[:cut].split(b"\n") if b"GameTimer utcNow:" in ln or b"Escape dateTime update to:" in ln]
                        if keep:
                            c, st["base"] = parse_clock_lines(b"\n".join(keep).decode("utf-8", "ignore"), st["base"])
                            if c:
                                st["clock"] = c
                        pex = [ln for ln in chunk[:cut].split(b"\n") if b"PMC scav exits applied" in ln]
                        if pex:
                            st["pex"] = ((st.get("pex") or []) + parse_pmc_scav_exits(b"\n".join(pex).decode("utf-8", "ignore")))[-8:]
                        deps, st["tail"] = btr_departures_in(chunk[:cut], st.get("tail"))
                        if deps:
                            st["deps"] = (st.get("deps") or [])[-BTR_DEP_KEEP:] + deps
                        st["pos"] += cut
            except OSError:
                continue
            self._files[key] = st
            if st.get("pex"):
                self.pex = st["pex"]
            c = st["clock"]
            if c and (best is None or c["ts"] > best["ts"]):
                best = dict(c, deps=[d for d in (st.get("deps") or []) if d >= c["ts"] - 5])  # 이 레이드 시계 뒤의 출발 신호만
        return best


def pmc_scav_exits_for(rows: list, rs: Optional[dict]) -> list[str]:
    """이번 레이드(로딩 뒤)에 찍힌 마지막 'PMC 에게 열린 스캐브 탈출구' 줄의 내부 이름들. 레이드 중이 아니면 []."""
    if not rows or not rs or rs.get("state") != "raid" or rs.get("ts") is None:
        return []
    hit = [names for ts, names in rows if ts >= float(rs["ts"]) - 2]
    return list(hit[-1]) if hit else []


def raid_clock_for(clock: Optional[dict], rs: Optional[dict], now: float) -> Optional[dict]:
    """레이드 중이고, 시계 줄이 이번 레이드(로딩 뒤) 것이며, 아직 안 끝났을 때만 앱에 보낼 시계."""
    if not clock or not rs or rs.get("state") != "raid":
        return None
    if rs.get("ts") is not None and clock["ts"] < float(rs["ts"]) - 2:
        return None  # 지난 레이드 시계
    if clock["end"] < now - 60:
        return None
    out = {"end": round(clock["end"])}
    if clock.get("total"):
        out["total"] = round(clock["total"])
    deps = [round(d, 1) for d in (clock.get("deps") or []) if d <= now + 5][-40:]
    if deps:
        out["btr_dep"] = deps  # BTR 출발 신호(epoch 초) — 앱이 노선 시간표를 맞춘다(btrModel.ts)
    return out


def pmc_scav_exit_names(slug: str, internal: list[str]) -> list[str]:
    """탈출구 내부 이름 → 지도 자료의 영어 원문 이름(지도 탈출구의 en 과 같은 값). 자료에 없는 이름은 뺀다."""
    try:
        maps = (_doc("regular/maps") or {}).get("maps") or {}
        loc_en = _doc("regular/maps_en") or {}
    except Exception:  # noqa: BLE001
        return []
    base = MAP_BASE.get(slug, slug)
    m = next((x for x in maps.values() if x.get("normalizedName") == base), None) or {}
    want = {x.lower() for x in internal}
    out = []
    for e in m.get("extracts") or []:
        if (e.get("name") or "").lower() in want:
            n = _loc(loc_en, e.get("name"), e.get("name"))
            if n and n not in out:
                out.append(n)
    return out


# ── tarkov.dev 데이터 ─────────────────────────────────────────────
_DATA_TTL = 6 * 3600
_data_lock = threading.Lock()
_data: dict[str, tuple[float, object]] = {}


# 메모리 캐시만 있으면 앱을 켤 때마다 첫 지도가 문서(지도 9MB·퀘스트·로케일)를 다시 받느라 ~5초 걸린다.
# 받은 문서를 상태 폴더 mapdata/ 에 gzip 으로 두고, 다음 실행부터는 7일 안의 디스크 사본을 바로 쓴다.
# 6시간(_DATA_TTL)이 지난 사본이면 그대로 쓰면서 뒤에서 새로 받는다(같은 문서는 한 번에 하나만).
_DOC_DISK_MAX_AGE = 7 * 24 * 3600
# 지도 문서 받기가 레이더 잠금(RadarState._lock)을 쥔 채 오래(최대 150초) 걸리면 1초 가벼운 폴링까지 막힌다.
# 그래서 잠금 안(state)에서는 네트워크를 기다리지 않고 뒤에서 받게 한 뒤 바로 돌아온다(_tl.defer) — 그때 만든 결과는 캐시하지 않는다(_tl.missed)
# · 받기 실패는 60초 기억 · 7일 넘은 디스크 사본은 받기가 실패하면 대신 쓴다.
_DOC_FAIL_TTL = 60
_doc_fail: dict[str, float] = {}
_tl = threading.local()


def _note_missed() -> None:
    # 횟수로 세어 '시작 뒤에 늘었나'를 본다(_missed_since) — 켜기만 하는 깃발이면 한 번 미룬 스레드에서 늘 False 가 되어
    # 문서가 없을 때 만든 빈 결과가 6시간 캐시된다.
    _tl.missed = int(getattr(_tl, "missed", 0)) + 1


def _missed_mark() -> int:
    return int(getattr(_tl, "missed", 0))


def _missed_since(mark: int) -> bool:
    """mark = 시작 때 _missed_mark() 값. 그 뒤로 뒤로 미룬 문서가 있었으면 True(그 결과는 캐시하지 말 것)."""
    return _missed_mark() > mark
_doc_refreshing: set[str] = set()


def _doc_soft(path: str):
    """없어도 지도를 그릴 수 있는 문서(시즌 문서) — 못 받으면 None. 빠진 것으로 적어 두어 이번 결과가 캐시에 굳지 않게 한다."""
    try:
        return _doc(path)
    except Exception as e:  # noqa: BLE001
        log.warning("mapdata optional doc failed (%s): %r", path, e)
        _note_missed()
        return None


def _doc_file(path: str) -> Path:
    from quest_tracker import _state_dir  # 순환 import 방지

    # 이름에 들어가는 lang 등은 입구(main._SafeParams)에서도 거르지만, 여기서도 영문·숫자·'_'·'-' 만 남긴다(역슬래시·'..' 같은 경로 글자 차단)
    return _state_dir() / "mapdata" / (re.sub(r"[^A-Za-z0-9_-]", "_", path.replace("/", "__")) + ".json.gz")


def _compact_mapdata(path: str, doc):
    """Keep only the data used by the radar's map and item lookups."""
    if not isinstance(doc, dict):
        return doc
    kind = path.rsplit("/", 1)[-1]
    if kind == "maps":
        # Boss markers come from individual map entries, not the global mob table.
        doc.pop("mobs", None)
    elif kind == "items" and isinstance(doc.get("items"), dict):
        # The price catalog uses its own full documents. Radar and Gunsmith
        # only need the display names and item types keyed by ID.
        items = doc["items"]
        for item_id, item in items.items():
            if isinstance(item, dict):
                items[item_id] = {field: item[field] for field in ("name", "shortName", "types") if field in item}
        return {"items": items}
    return doc


def _doc_fetch(path: str):
    import gzip

    import tarkov_json_fallback as tj  # 지연 import — 시험에서 네트워크 없이 모듈을 쓸 수 있게

    doc = (tj._get(path) or {}).get("data")
    if doc is not None:
        try:
            f = _doc_file(path)
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False).encode("utf-8"), 5))
            os.replace(tmp, f)
        except Exception as e:  # noqa: BLE001 — 디스크 사본은 덤
            log.warning("mapdata save failed (%s): %r", path, e)
    return _compact_mapdata(path, doc)


def _doc_refresh_bg(path: str) -> None:
    with _data_lock:
        if path in _doc_refreshing:
            return
        _doc_refreshing.add(path)

    def run():
        try:
            doc = _doc_fetch(path)
            with _data_lock:
                if doc is not None:
                    _data[path] = (time.time(), doc)
                    _doc_fail.pop(path, None)
                else:
                    _doc_fail[path] = time.time()
        except Exception as e:  # noqa: BLE001 — 실패하면 디스크 사본을 계속 쓴다
            with _data_lock:
                _doc_fail[path] = time.time()
            log.warning("mapdata refresh failed (%s): %r", path, e)
        finally:
            with _data_lock:
                _doc_refreshing.discard(path)

    threading.Thread(target=run, daemon=True, name="mapdata-refresh").start()


_MAPS_CLEAN: dict = {}  # 경로 → (원본 문서 id, 다듬은 문서)
_EXTRACT_SAME_M = 4.0      # 이 거리 안의 같은 진영 탈출구 둘 = 같은 탈출구의 옛 이름·새 이름
_EXTRACT_STRAY_M = 300.0   # 그 맵의 어느 스폰에서도 이만큼 넘게 떨어진 탈출구 = 다른 맵 것이 섞인 자료 오류


def _has_same_spot(m: dict) -> bool:
    """같은 진영 탈출구 둘이 같은 자리(_EXTRACT_SAME_M 안)에 있는 맵인가."""
    pts = [(e.get("faction"), e["position"].get("x", 0.0), e["position"].get("z", 0.0)) for e in m.get("extracts") or [] if isinstance(e.get("position"), dict)]
    return any(a[0] == b[0] and math.hypot(a[1] - b[1], a[2] - b[2]) <= _EXTRACT_SAME_M for i, a in enumerate(pts) for b in pts[:i])


def _clean_map_extracts(m: dict, loc_en: dict) -> dict:
    """맵 한 장의 탈출구 목록을 다듬는다.
    · 게임 패치 뒤 지도 자료에 같은 탈출구가 옛 이름과 새 이름으로 같은 자리에 둘 올라온다 → 새 이름 하나로 합치고,
      새 이름을 탈출구 표의 옛 이름과 잇는다(진영·시즌 조건이 그대로 붙게).
    · 다른 맵의 탈출구가 섞여 들어와 지도 밖 수백 m 에 찍히는 것은 뺀다(전체 보기가 그쪽까지 넓어진다)."""
    exs = m.get("extracts") or []
    if not exs:
        return m
    slug = MAP_BASE.get(m.get("normalizedName") or "", m.get("normalizedName") or "")
    sp = [(s["position"].get("x", 0.0), s["position"].get("z", 0.0)) for s in m.get("spawns") or [] if isinstance(s.get("position"), dict)]
    rows = extract_current.table().get(slug) or {}

    def known(e) -> str:
        en = _loc(loc_en, e.get("name"), None) if loc_en else None
        ok, _fac, key = extract_current.lookup(slug, en) if en else (False, None, "")
        return key if ok and key in rows else ""

    out: list = []
    for e in exs:
        p = e.get("position") if isinstance(e.get("position"), dict) else None
        if p and sp and min(math.hypot(p.get("x", 0.0) - x, p.get("z", 0.0) - z) for x, z in sp) > _EXTRACT_STRAY_M:
            continue
        twin = next((i for i, o in enumerate(out) if p and isinstance(o.get("position"), dict) and o.get("faction") == e.get("faction")
                     and math.hypot(o["position"].get("x", 0.0) - p.get("x", 0.0), o["position"].get("z", 0.0) - p.get("z", 0.0)) <= _EXTRACT_SAME_M), None)
        if twin is None or not loc_en:
            out.append(e)
            continue
        ka, kb = known(out[twin]), known(e)
        if ka and kb and ka != kb:  # 둘 다 표에 있는 이름 = 서로 다른 탈출구
            out.append(e)
            continue
        old_key, new = (ka, e) if ka else (kb, out[twin])  # 표에 없는 쪽이 새 이름
        if ka and kb and extract_current.norm(_loc(loc_en, e.get("name"), None)) == kb:  # 둘 다 표와 이어지면 표에 적힌 그대로인 쪽이 옛 이름
            new = out[twin]
        if old_key:
            en = _loc(loc_en, new.get("name"), None)
            if en:
                extract_current.RUNTIME_ALIASES.setdefault(slug, {})[extract_current.norm(en)] = old_key
        gone = e if new is out[twin] else out[twin]
        # 옛 이름은 남겨 둔다 — 게임 탈출구 목록에 옛 이름으로 나오면 새 이름으로 읽는다(exfil_aliases)
        merged = dict(new, altNames=list(new.get("altNames") or []) + [gone.get("name")])
        if not merged.get("transferItem") and gone.get("transferItem"):
            merged["transferItem"] = gone["transferItem"]  # 요금·필요 물건이 옛 이름 줄에만 적혀 있을 때
        out[twin] = merged
    return m if len(out) == len(exs) and all(a is b for a, b in zip(out, exs)) else dict(m, extracts=out)


def _doc(path: str):
    """_doc_raw 와 같되, 지도 문서(…/maps)는 탈출구 목록을 다듬어서 준다(_clean_map_extracts). 원본 문서가 바뀔 때만 다시 다듬는다."""
    doc = _doc_raw(path)
    if not path.endswith("/maps") or not isinstance(doc, dict) or not isinstance(doc.get("maps"), dict):
        return doc
    hit = _MAPS_CLEAN.get(path)
    if hit and hit[0] is doc:
        return hit[1]
    try:
        # 이름 문서는 같은 자리에 둘이 겹친 맵이 있을 때만 읽는다(합칠 쪽을 이름으로 고른다)
        twins = any(_has_same_spot(m) for m in doc["maps"].values() if isinstance(m, dict))
        loc_en = (_doc_raw("regular/maps_en") or {}) if twins else {}
        clean = dict(doc, maps={k: (_clean_map_extracts(m, loc_en) if isinstance(m, dict) else m) for k, m in doc["maps"].items()})
    except Exception as e:  # noqa: BLE001 — 다듬기가 실패해도 지도는 원본대로 보인다
        log.warning("mapdata clean failed (%s): %r", path, e)
        return doc
    if loc_en or not twins:  # 이름 문서를 아직 못 받았으면 다음에 다시 다듬는다
        _MAPS_CLEAN[path] = (doc, clean)
    return clean


def _doc_raw(path: str):
    """json.tarkov.dev 문서(data 부분). 메모리 6시간 → 디스크 사본(7일 안, 6시간 넘었으면 뒤에서 새로 받기) → 네트워크."""
    now = time.time()
    with _data_lock:
        hit = _data.get(path)
        if hit and now - hit[0] < _DATA_TTL:
            return hit[1]
    try:
        f = _doc_file(path)
        age = now - f.stat().st_mtime if f.exists() else None
    except Exception:  # noqa: BLE001
        f, age = None, None
    stale = None  # 7일 넘은 사본 — 받기가 실패할 때만 쓴다
    if f is not None and age is not None:
        try:
            import gzip

            doc = _compact_mapdata(path, json.loads(gzip.decompress(f.read_bytes())))
            if age < _DOC_DISK_MAX_AGE:
                with _data_lock:
                    _data[path] = (now, doc)
                if age >= _DATA_TTL:
                    _doc_refresh_bg(path)
                return doc
            stale = doc
        except Exception as e:  # noqa: BLE001 — 깨진 사본이면 네트워크로
            log.warning("mapdata load failed (%s): %r", path, e)
    with _data_lock:
        failed_at = _doc_fail.get(path, 0.0)
    if now - failed_at < _DOC_FAIL_TTL or getattr(_tl, "defer", False):
        # 방금 실패했으면 60초 동안 다시 받으러 가지 않는다 · 레이더 잠금 안이면 뒤에서 받고 지금은 없는 대로(다음 폴링에 채워짐)
        if now - failed_at >= _DOC_FAIL_TTL:
            _doc_refresh_bg(path)
        _note_missed()
        if stale is None and now - failed_at < _DOC_FAIL_TTL and not getattr(_tl, "defer", False):
            raise RuntimeError(f"mapdata fetch failed recently: {path}")
        return stale
    try:
        doc = _doc_fetch(path)
    except Exception:
        with _data_lock:
            _doc_fail[path] = now
        if stale is not None:
            log.warning("mapdata fetch failed (%s) — using copy older than 7 days", path)
            return stale
        raise
    with _data_lock:
        if doc is not None:  # 빈 응답은 기억하지 않는다 — 기억하면 6시간 동안 '자료 없음'으로 굳어 지도가 빈다(앱을 다시 켜야 풀림)
            _data[path] = (now, doc)
            _doc_fail.pop(path, None)
        # 빈 응답은 '실패 60초'에도 넣지 않는다 — 다음 호출에 바로 다시 받는다(test_mapdata_cache ⑦)
    return doc if doc is not None else stale


def _loc(table: dict, key, fallback=None):
    if key is None:
        return fallback
    v = (table or {}).get(key)
    return v.strip() if isinstance(v, str) and v.strip() else fallback


def _transit_name(loc_maps: dict, t: dict, fallback: str) -> str:
    """환승 이름. 새 환승은 번역 문서에 글이 아직 없어 내부 키가 그대로 온다(번역이 없거나 키와 같음) → 목적지 맵 이름으로."""
    key = t.get("description")
    v = _loc(loc_maps, key, None)
    if v and v != key:
        return v
    dest = t.get("map")
    dest_id = dest.get("id") if isinstance(dest, dict) else dest
    mm = ((_doc("regular/maps") or {}).get("maps") or {}).get(dest_id) or {}
    slug = mm.get("normalizedName") or ""
    return _loc(loc_maps, mm.get("name"), None) or NEW_MAP_NAMES.get(slug) or fallback


_HANGUL = re.compile(r"[가-힣]")


def _disp_name(loc_maps: dict, loc_en: Optional[dict], key, lang: str = "") -> str:
    """탈출구 표시 이름. 한국어 로케일이 번역 없이 옛 영어 이름을 그대로 둔 경우('Warehouse 17'·'Scav checkpoint')가 있어,
    한글이 없는 문자열이면 영어 로케일(현재 이름)을 쓴다. 한글 번역('Klimov Street (조명탄 탈출구)')은 그대로.
    게임 한국어판은 탈출구 이름을 영어로 보여 주므로 한국어 보충 번역은 쓰지 않는다(게임 표기 그대로).
    게임 한국어판 화면은 ko 자료 문자열을 한글이 없어도 그대로 보여 준다 — 세관 스캐브 목록의
    'Scav checkpoint'·'Railroad To Tarkov'(영어판은 Reserve Checkpoint·Railroad to Tarkov), 해안선 "Smuggler's Path (Co-op)".
    그래서 lang == "ko" 면 ko 문자열을 그대로 쓴다(게임 표기 그대로).
    ru·zh 화면도 게임 자료의 그 언어 문자열 그대로(사이트 ru·zh 맵 쪽과 같게,
    러시아어가 게임 원어) — 'Старая заправка'·'老加油站'. 그 밖의 언어·자료가 비면 영어판."""
    ko = _loc(loc_maps, key, None)
    en = _loc(loc_en, key, None) if loc_en else None
    if ko and (_HANGUL.search(ko) or not en or lang in ("ko", "ru", "zh")):
        return ko
    return en or ko or (key or "")


def _mode_doc(game_mode: str) -> str:
    """퀘스트 데이터를 받을 json 경로의 모드. 시즌은 'pvp-season'(문서는 _jdoc 이 일반 문서와 합쳐 준다)."""
    g = (game_mode or "").lower()
    return "pve" if g == "pve" else "pvp-season" if g == "pvp-season" else "regular"


_jdoc_cache: dict[str, tuple[int, int, dict]] = {}


_missing_loc_cache: dict[str, tuple[int, dict]] = {}


def _with_missing_loc(doc, lang: str):
    """퀘스트 번역 문서에 보충 퀘스트 문구를 더한 사본(없는 키만 — 받은 문서가 이긴다). 그 언어가 없으면 영어."""
    import missing_tasks

    add = missing_tasks.loc(lang)
    if not add or not isinstance(doc, dict):
        return doc
    hit = _missing_loc_cache.get(lang)
    if hit and hit[0] == id(doc):
        return hit[1]
    out = dict(doc)
    for k, v in add.items():
        out.setdefault(k, v)
    _missing_loc_cache[lang] = (id(doc), out)
    return out


def _jdoc(jmode: str, suffix: str):
    """모드별 json 문서 — 퀘스트 번역(tasks_<언어>)에는 보충 퀘스트 문구를 더한다(_jdoc_raw)."""
    d = _jdoc_raw(jmode, suffix)
    if suffix.startswith("tasks_"):
        return _with_missing_loc(d, suffix[len("tasks_"):])
    return d


def _jdoc_raw(jmode: str, suffix: str):
    """모드별 json 문서(tasks·tasks_<lang>·items…). 시즌은 pvp-season 문서를 먼저 쓰고 빠진 것은 일반(regular)
    문서로 채운다 — 일반 문서만 읽으면 시즌 전용 퀘스트가 지도·열쇠·이름에서 빠진다.
    시즌 문서를 못 받으면 일반 문서 그대로. 한 단계 아래 dict(tasks·items)도 합친다."""
    if jmode != "pvp-season":
        return _doc(f"{jmode}/{suffix}")
    base = _doc(f"regular/{suffix}")
    s = _doc(f"pvp-season/{suffix}")
    if not isinstance(s, dict) or not s:
        return base
    if not isinstance(base, dict) or not base:
        return s
    hit = _jdoc_cache.get(suffix)
    if hit and hit[0] == id(base) and hit[1] == id(s):
        return hit[2]
    out = dict(base)
    for k, v in s.items():
        out[k] = {**out[k], **v} if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    _jdoc_cache[suffix] = (id(base), id(s), out)
    return out


_key_names_cache: dict[tuple, tuple[float, dict]] = {}


_OPTIONAL_KEYS: Optional[list] = None


def optional_keys() -> list[dict]:
    """'필수 아님' 열쇠 표(data/optional_keys.json) — [{task, key, why{언어}}]. 못 읽으면 빈 목록."""
    global _OPTIONAL_KEYS
    if _OPTIONAL_KEYS is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            raw = json.loads((base / "data" / "optional_keys.json").read_text(encoding="utf-8"))
            _OPTIONAL_KEYS = [k for k in (raw.get("keys") or []) if isinstance(k, dict) and k.get("task") and k.get("key")]
        except Exception:  # noqa: BLE001
            _OPTIONAL_KEYS = []
    return _OPTIONAL_KEYS


_OPT_OBJ_WHY = {  # 자료에 '선택 목표'로 표시된 목표에만 붙은 열쇠의 이유
    "ko": "선택 목표에만 쓰여 없어도 퀘스트 완료 가능",
    "en": "only used by an optional objective, the quest can be completed without it",
    "ru": "нужен только для необязательной цели, квест можно выполнить без него",
    "zh": "只用于可选目标，没有它也能完成任务",
}


def _kid(k):
    return k.get("id") if isinstance(k, dict) else k


def optional_objective_keys(task: dict) -> set[str]:
    """그 퀘스트에서 '선택 목표'(optional)에만 붙은 열쇠 — 필수 목표에도 붙어 있으면 빼지 않는다."""
    opt: set[str] = set()
    req: set[str] = set()
    for o in (task or {}).get("objectives") or []:
        ks = {i for i in (_kid(k) for grp in o.get("requiredKeys") or [] for k in grp or []) if isinstance(i, str) and i}
        (opt if o.get("optional") else req).update(ks)
    return opt - req


def quest_key_optional(active, lang: str, tasks: Optional[dict] = None) -> list[dict]:
    """진행 중 퀘스트에 걸린 '필수 아님' 열쇠 → [{key, task, why}] (why = 그 언어, 없으면 영어) — 앱이 열쇠를 누를 때 보여 준다.
    표(optional_keys.json) + 자료에서 선택 목표에만 붙은 열쇠(tasks 를 주면)."""
    act = set(active or ())
    out = []
    seen: set[tuple] = set()
    for k in optional_keys():
        if k["task"] in act:
            why = k.get("why") or {}
            out.append({"key": k["key"], "task": k["task"], "why": why.get(lang) or why.get("en") or ""})
            seen.add((k["task"], k["key"]))
    for tid in sorted(act):
        for key in sorted(optional_objective_keys((tasks or {}).get(tid) or {})):
            if (tid, key) not in seen:
                out.append({"key": key, "task": tid, "why": _OPT_OBJ_WHY.get(lang) or _OPT_OBJ_WHY["en"]})
    return out


def quest_key_ids(tasks: dict, active) -> list[str]:
    """진행 중 퀘스트에 필요한 열쇠(퀘스트가 끝나면 빠진다): 진행 중 퀘스트(active)의
    목표 requiredKeys(대체 열쇠 포함)와 퀘스트 neededKeys 의 아이템 id 목록(맵 무관). 앱이 '내 열쇠'에 자동으로 더한다."""
    def kid(k):
        return k.get("id") if isinstance(k, dict) else k

    # '필수 아님' 표(optional_keys.json)의 (퀘스트, 열쇠)는 그 퀘스트 몫에서 뺀다 — 다른 진행 중 퀘스트가 꼭 쓰면 남는다
    opt = {(k["task"], k["key"]) for k in optional_keys()}
    ids: set[str] = set()
    for tid in active or ():
        t = (tasks or {}).get(tid)
        if not t:
            continue
        mine: set[str] = set()
        for o in t.get("objectives") or []:
            for grp in o.get("requiredKeys") or []:
                mine.update(i for i in (kid(k) for k in grp or []) if isinstance(i, str) and i)
        for nk in t.get("neededKeys") or []:
            mine.update(i for i in (kid(k) for k in (nk or {}).get("keys") or []) if isinstance(i, str) and i)
        skip = optional_objective_keys(t)  # 선택 목표에만 붙은 열쇠(neededKeys 에 같이 있어도)는 자동에서 뺀다
        ids.update(i for i in mine if (tid, i) not in opt and i not in skip)
    return sorted(ids)


def quest_key_names(jmode: str, lang: str, tasks: dict) -> dict:
    """퀘스트 목표의 requiredKeys 에 나오는 아이템 id → 표시 이름(현재 언어 표, 없으면 영어 표, 그래도 없으면 짧은 이름).
    items 문서(5천 종)는 한 번만 훑고 결과(열쇠 100여 개)만 (모드, 언어)별로 6시간 캐시. 문서를 못 받으면 빈 dict(열쇠 표시만 빠진다)."""
    key = (jmode, lang)
    with _data_lock:
        hit = _key_names_cache.get(key)
        if hit and time.time() - hit[0] < _DATA_TTL:
            return hit[1]
    ids: set[str] = set()
    for t in (tasks or {}).values():
        for o in t.get("objectives") or []:
            for grp in o.get("requiredKeys") or []:
                ids.update(i for i in grp if isinstance(i, str))
    if not ids:  # 퀘스트 문서가 아직 안 왔거나 비었다 — 빈 결과를 기억하면 문서가 온 뒤에도 6시간 동안 열쇠가 안 나온다
        return {}
    out: dict = {}
    missed0 = _missed_mark()
    failed = False
    if ids:
        try:
            items = (_jdoc(jmode, "items") or {}).get("items") or {}
            loc = _jdoc(jmode, f"items_{lang}") or {}
            loc_en = loc if lang == "en" else (_jdoc(jmode, "items_en") or {})
        except Exception as e:
            log.warning(f"[radar] 열쇠 이름 문서 로드 실패: {e}")
            items, loc, loc_en = {}, {}, {}
            failed = True
        for i in ids:
            it = items.get(i) or {}
            nm = _loc(loc, it.get("name")) or _loc(loc_en, it.get("name")) or _loc(loc, it.get("shortName")) or _loc(loc_en, it.get("shortName"))
            if nm:
                out[i] = nm
    if failed or _missed_since(missed0):  # 문서를 못 받았거나 뒤로 미뤘으면 캐시하지 않음
        return out
    with _data_lock:
        _key_names_cache[key] = (time.time(), out)
    return out


# 같은 지형을 쓰는 맵 변형 → 대표 맵(퀘스트 구역·스토리 위치·지도 그림이 대표 맵 기준으로 적혀 있다).
# build_targets·story_targets·map_image_meta 가 전부 이 표를 쓴다(표가 곳마다 다르면 the-lab-dark 같은 변형 맵에서 상인 퀘스트가 빠진다).
MAP_BASE = {"night-factory": "factory", "infected-factory": "factory", "ground-zero-21": "ground-zero",
            "the-lab-dark": "the-lab", "infected-lab": "the-lab"}
# 지도 퀘스트 모드를 로그에서 읽을지 — '가장 새 로그 폴더에 LIVE_LOG_SEC 안에 바뀐 파일이 있다' = 지금 켜진 게임.
# 게임이 켜져 있으면 output·network-messages 로그가 계속 바뀐다. 폴더 나이만 보면
# 게임을 끈 뒤 설정을 다른 모드로 바꿔도 지난 모드를 따르고, 손 '진행 중' 표시도 그 모드 칸에 들어간다.
# 지도 폴링(0.4초)마다 돌므로 파일 시각은 10초 캐시, 모드 구간은 application 로그 크기가 그대로면 다시 안 읽는다
# (매번 로그를 통째로 다시 읽으면 폴링 한 번에 2~10ms).
LIVE_LOG_SEC = 30 * 60
_QM_CACHE: dict = {}  # 폴더 → (확인 시각, 마지막 기록 시각, 모드, application 로그 크기)


def _live_log_mode(qt, newest: Path) -> Optional[str]:
    """가장 새 로그 폴더가 지금 켜진 게임이면 그 폴더의 마지막 모드(pvp·pve·season·mixed 등), 아니면 None."""
    now = time.time()
    key = str(newest)
    hit = _QM_CACHE.get(key)
    if hit and now - hit[0] < 10:
        last_write, mode = hit[1], hit[2]
    else:
        try:
            files = [f for f in newest.iterdir() if f.is_file()]
            last_write = max((f.stat().st_mtime for f in files), default=0.0)
            size = sum(f.stat().st_size for f in files if "application_" in f.name)
        except OSError:
            return None
        if hit and hit[3] == size:
            mode = hit[2]
        else:
            segs = qt._mode_segments(newest)
            mode = segs[-1][1] if segs else None
        _QM_CACHE.clear()  # 가장 새 폴더 하나만 들고 있는다
        _QM_CACHE[key] = (now, last_write, mode, size)
    return mode if now - last_write < LIVE_LOG_SEC else None


# 이벤트 변형(오염된 공장·연구소): tarkov.dev 에 맵 항목만 있고 탈출구 등 데이터가 비어 있다(탈출구 0).
# 같은 맵을 쓰는 이벤트라 지도 선택 목록에서는 빼고, 로그·수동 선택으로 들어오면 일반 맵 데이터로 통째로 대신한다.
EVENT_MAPS = {"infected-factory": "factory", "infected-lab": "the-lab"}
# 야간 공장처럼 같은 지도의 변형은 직접 고르는 목록에서만 뺀다. 로그로 그 맵이 잡히면 그 맵으로 보인다.
MAP_LIST_HIDE = {"night-factory", "the-lab-dark", "ground-zero-21"}  # 그라운드 제로 21+ 도 그라운드 제로와 같은 지도

_STORY: Optional[dict] = None


def story_doc() -> dict:
    """스토리(메인 퀘스트) 챕터 목록과 목표 위치 — data/story_marks.json.
    위치 출처 = szepiz/tarkov-quest-data firstparty story-marks(CC0, 손으로 찍고 게임에서 확인, 2026-08-26). tarkov.dev 는
    스토리 챕터 데이터를 운영에 내지 않고, 게임도 스토리 단계 진행을 로그에 남기지 않아 자동 감지가 안 된다 →
    사용자가 '진행 중인 챕터'를 고르면 그 챕터 목표만 지도에 낸다. 표시 이름은 tarkov.dev 번역표(챕터 = '<questId> name',
    목표 = 목표 id 키)로, 없으면 파일의 영어 문구."""
    global _STORY
    if _STORY is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _STORY = json.loads((base / "data" / "story_marks.json").read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 스토리 데이터 로드 실패: {e}")
            _STORY = {"chapters": [], "marks": []}
    return _STORY


_BTR_MODEL: Optional[dict] = None


def btr_model_for(slug: str) -> Optional[dict]:
    """BTR 예상 위치 — data/btr_model.json 의 그 맵 노선 모델(정류장·노선 4개·구간 주행 초·정차 범위·등장 구간·도로 곡선).
    게임 로그의 BTR 출발 신호로 대조 확인한 자료.
    앱이 레이드 시계로 지금 위치를 계산한다. 없는 맵은 None."""
    global _BTR_MODEL
    if _BTR_MODEL is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _BTR_MODEL = json.loads((base / "data" / "btr_model.json").read_text(encoding="utf-8")).get("maps") or {}
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] BTR 모델 로드 실패: {e}")
            _BTR_MODEL = {}
    return _BTR_MODEL.get(slug)


def _btr_model_loc(model: Optional[dict], m: dict, loc_maps: dict, loc_en: Optional[dict]) -> Optional[dict]:
    """BTR 예상 이름표(노선 모델 정류장 이름, 영어)를 지도 정류장과 같은 언어로. 모델 이름 = 영어 자료 값이라
    영어 이름으로 tarkov.dev btrStops 키를 찾아 그 언어 값으로 바꾼다. 짝이 없는 정류장(등대 — 게임 자료에 키 없음)·맵 밖 지점(name None)은 그대로.
    캐시된 모델은 바꾸지 않고 사본을 돌려준다."""
    if not model or not m.get("btrStops"):
        return model
    now = {x.group(1) for b in m.get("btrStops") or [] if (x := re.search(r"/(p\d+)/Name$", str(b.get("name") or "")))}
    if now and any(isinstance(st, dict) and st.get("name") and pid not in now for pid, st in (model.get("stops") or {}).items()):
        return None  # 게임에서 정류장이 바뀐 맵 — 옛 노선으로 계산한 예상 위치는 틀리므로 내지 않는다
    by_en = {}
    for b in m.get("btrStops") or []:
        en, here = _loc(loc_en or {}, b.get("name")), _loc(loc_maps, b.get("name"))
        if en and here:
            by_en[en] = here
    if not by_en:
        return model
    stops = {pid: (dict(st, name=by_en.get(st.get("name"), st.get("name"))) if isinstance(st, dict) and st.get("name") else st)
             for pid, st in (model.get("stops") or {}).items()}
    return dict(model, stops=stops)


_STORY_LOC: Optional[dict] = None


def with_story_loc(loc_tasks: dict, lang: str) -> dict:
    """tarkov.dev 번역표(tasks_<lang>)에는 스토리 목표·챕터 이름이 없어 지도 스토리 목표가 영어로만 나온다.
    data/story_loc.json(같은 게임 문구, 가이드 사이트 스토리 스냅샷에서 뽑음)으로 번역표에 없는 키만 채운 새 dict. 영어는 그대로."""
    global _STORY_LOC
    if _STORY_LOC is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _STORY_LOC = json.loads((base / "data" / "story_loc.json").read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 스토리 번역 로드 실패: {e}")
            _STORY_LOC = {}
    extra = _STORY_LOC.get(lang) if isinstance(_STORY_LOC.get(lang), dict) else None
    if not extra:
        return loc_tasks
    return {**extra, **{k: v for k, v in (loc_tasks or {}).items() if isinstance(v, str) and v.strip()}}


def story_chapters(loc_tasks: dict) -> list[dict]:
    """지도 패널의 챕터 선택 목록 [{id, name}] — 순서는 스토리 순."""
    out = []
    for c in sorted(story_doc().get("chapters") or [], key=lambda c: c.get("order") or 0):
        out.append({"id": c["id"], "name": _loc(loc_tasks, f"{c.get('questId')} name", c.get("name") or c["id"])})
    return out


_AUTO_STALE: set = set()  # 마지막 story_auto_quests 계산에서 '앞 단계로 내려간' 챕터(story_progress.stale_chapters)


_STORY_SEGS: dict = {}  # 로그 폴더 이름 → (application 로그 크기, 모드 구간) — 끝난 세션은 다시 안 읽는다


def story_mode_keep(folders: list, game_mode: str, now: Optional[float] = None):
    """스토리 자동 추정에서 셀 묶음을 고르는 함수 (폴더 이름, 묶음 시각) → bool.
    스토리 진행은 게임 모드(PVP·PVE·시즌)마다 따로라, 다른 모드로 한 세션의 경고를 섞으면 지금 캐릭터의 단계를 잘못 고른다.
    시즌은 가장 새 시즌이 열린 뒤의 묶음만 센다(지난 시즌 캐릭터의 진행은 지워졌다). 모드를 알 수 없는 옛 폴더는 그대로 센다."""
    import quest_tracker as qt
    import story_progress
    want = qt._normalize_request_mode(game_mode)
    now = time.time() if now is None else now
    start = max((s for s in qt.SEASON_STARTS if s <= now), default=0) if want == "season" else 0
    by = {fo.name: fo for fo in folders}

    def segs(name: str):
        fo = by.get(name)
        cur = _STORY_SEGS.get(name)
        if fo is None:
            return cur[1] if cur else None
        if cur and qt._folder_age_sec(fo) > qt._FINISHED_FOLDER_SEC:
            return cur[1]
        try:
            size = sum(f.stat().st_size for f in fo.glob("*application_*.log"))
        except OSError:
            size = -1
        if not cur or cur[0] != size:
            cur = (size, qt._mode_segments(fo))
            _STORY_SEGS[name] = cur
        return cur[1]

    def keep(name: str, ts: str) -> bool:
        sec = story_progress._sec(ts)
        if start and sec < start:
            return False
        sg = segs(name)
        if not sg:
            return name not in by or want == "pvp"  # 신호 없는 세션은 예전부터 PVP 로 본다 · 지워진 폴더는 모름 → 그대로 셈
        return qt._mode_at(sg, int(sec)) == want

    return keep


def story_auto_quests(game_mode: str = "regular") -> dict[str, list[str]]:
    """'자동' 모드: 게임 출력 로그 경고로 추정한 (챕터 → 최근 받은 하위 퀘스트 id)(story_progress 참고). 로그를 못 읽으면 빈 dict.
    가장 최근 하위의 목표 자료가 없어 앞 단계로 내려간 챕터는 _AUTO_STALE 에 남긴다(지도가 흐리게 낸다)."""
    global _AUTO_STALE
    try:
        import quest_tracker as qt
        import story_progress
        tr = qt.get_tracker()
        inst = tr._effective_install_path()
        folders = qt._list_log_folders(inst) if inst else []
        if not folders:
            return {}
        ids = {c["questId"]: c["id"] for c in story_doc().get("chapters") or [] if c.get("questId")}
        prog = story_progress.get_progress(folders[-60:], ids, qt._state_dir() / "story_progress.json",
                                           keep=story_mode_keep(folders, game_mode))
        has_marks = {m.get("quest") for m in story_doc().get("marks") or [] if m.get("quest")}
        _AUTO_STALE = story_progress.stale_chapters(prog, has_marks)
        ch_marks: dict = {}
        for m in story_doc().get("marks") or []:
            if m.get("quest") and m.get("chapter"):
                ch_marks.setdefault(m["chapter"], set()).add(m["quest"])
        return story_progress.pick_auto(prog, has_marks=has_marks, chapter_marks=ch_marks)
    except Exception as e:  # noqa: BLE001
        log.warning(f"[radar] 스토리 자동 추정 실패: {e}")
        return {}


def story_targets(chapter: str, map_slug: str, pose: dict, loc_tasks: dict, auto: Optional[dict] = None,
                  done: Optional[set] = None, site_chapter: Optional[str] = None) -> list[dict]:
    """고른 챕터(또는 'all'·'auto')의 목표 위치 → 퀘스트 대상과 같은 모양(kind='quest', story=챕터 id).
    'auto' 는 auto={챕터: [하위 퀘스트 id…]} 에 든 하위 퀘스트의 목표만. 구역(area)은 윤곽 점들의 중심 하나로.
    높이는 모르므로 내 높이와 같다고 본다(dy 0).
    done = 가이드 사이트에서 체크한 목표 id(story_site.py) → 모든 모드에서 뺀다. site_chapter = 사이트가 최근(7일) 보낸
    진행 중 챕터 → '자동'일 때 그 챕터에 남은 목표가 있으면 로그 추정 대신 그 챕터의 남은 목표를 낸다(직접 체크가 더 정확)."""
    if not chapter:
        return []
    done = done or set()
    if chapter == "auto" and site_chapter and any(m.get("chapter") == site_chapter and m.get("id") not in done
                                                  for m in story_doc().get("marks") or []):
        chapter = site_chapter
    if chapter == "auto" and not auto:
        return []
    base = MAP_BASE.get(map_slug, map_slug)
    names = {c["id"]: c for c in story_doc().get("chapters") or []}
    px, py, pz = pose["x"], pose["y"], pose["z"]
    hd = pose.get("heading")
    out: list[dict] = []
    seen: dict[tuple, dict] = {}  # (챕터, 반올림 x, z) → 이미 낸 대상: 같은 자리 목표(예: 쇄빙선 엔진실 3개)는 한 점으로, 목표 문구는 ' / '
    for m in story_doc().get("marks") or []:
        if m.get("id") in done:
            continue
        if chapter == "auto":
            if m.get("quest") not in set((auto or {}).get(m.get("chapter") or "", [])):
                continue
        elif chapter != "all" and m.get("chapter") != chapter:
            continue
        ch = names.get(m.get("chapter") or "", {})
        cname = _loc(loc_tasks, f"{ch.get('questId')} name", ch.get("name") or m.get("chapter") or "")
        desc = _loc(loc_tasks, m["id"], None) or m.get("en") or ""
        for g in m.get("points") or []:
            if g.get("map") != base or not g.get("pts"):
                continue
            pts = g["pts"]
            tx = sum(p[0] for p in pts) / len(pts)
            tz = sum(p[1] for p in pts) / len(pts)
            key = (m.get("chapter"), round(tx), round(tz))
            if key in seen:
                prev = seen[key]
                if desc and desc not in prev["objective"]:
                    prev["objective"] = f"{prev['objective']} / {desc}" if prev["objective"] else desc
                continue
            dist, rel = relative(px, pz, hd, tx, tz)
            tgt = {"kind": "quest", "name": cname, "dist": round(dist, 1), "rel": None if rel is None else round(rel, 1),
                   "dy": 0.0, "x": round(tx, 1), "y": round(py, 1), "z": round(tz, 1),
                   "objective": desc, "optional": False, "task": m["id"], "slug": None, "keys": None,
                   "story": m.get("chapter")}
            if chapter == "auto" and m.get("chapter") in _AUTO_STALE:
                tgt["stale"] = True  # 지금 단계의 목표 자료가 없어 앞 단계 목표 — 지도가 흐리게·'이전 단계일 수 있음'
            seen[key] = tgt
            out.append(tgt)
    return out


# 퀘스트 열쇠·위치 보정(가이드 사이트와 같은 표) — 원본(tarkov.dev)이 옛 자료거나 열쇠가 빠져 있다.
# old 가 있으면 '빼기': old = 이제 필요 없는 열쇠. 원본에 이 열쇠가 남아 있을 때만 바꾼다.
# old 가 없으면 '더하기': 그 목표의 열쇠가 비어 있을 때만 넣는다. → 둘 다 원본이 고쳐지면 저절로 아무 일도 안 한다.
# keys = 그 목표의 올바른 열쇠 · maps = 그 목표의 올바른 맵(없으면 그대로)
TASK_KEY_FIX: dict = {
    "5979eee086f774311955e614": {  # 황금빛 스웩 — 일반 지포도 303호에 숨긴다(트레일러 열쇠는 필요 없음)
        "old": "5913611c86f77479e0084092",
        "obj": {"5979ef7986f77431307dc514": {"keys": [["593aa4be86f77457f56379f8"]]}}},
    "5b478eca86f7744642012254": {  # 비타민(BEAR) — 용기는 공장에만, 열쇠 없음(옛 해안선 112호 자료)
        "old": "5a0dc95c86f77452440fc675",
        "obj": {"5b478f6886f774464201225a": {"keys": [], "maps": ["55f2d3fd4bdc2d5f408b4567", "59fc81d786f774390775787e"]}}},
    # 아래 8건: 공식 영문 위키 준비물 표(10~11월 글)와 대조
    "5979f9ba86f7740f6c3fe9f2": {  # 화학 1부 — 220호 열쇠는 문이 아니라 건네는 물건(findItem·giveItem 목표는 그대로), 서류는 세관 서쪽 열차 안
        "old": "5780cfa52459777dfb276eb1",
        "obj": {"5979fc2686f77426d702a0f2": {"keys": []}}},
    "66058ccf06ef1d50a60c1f48": {  # 두 불 사이에서 [PVP ZONE] — 기숙사 오버시어 열쇠(PVE 판에만 있음)
        "obj": {"6658eb28849643547f210708": {"keys": [["664d4b0103ef2c61246afb56"]]},
                "664fd7aba8d870609d099fed": {"keys": [["664d4b0103ef2c61246afb56"]]}}},
    "639dbaf17c898a131e1cffff": {  # 채무자(BEAR) — 시작할 때 받는 체칸나야 15 아파트 열쇠
        "obj": {"6a5a9710671cbfe928bbfde2": {"keys": [["63a39fc0af870e651d58e6ae"]]}}},
    "639670029113f06a7c3b2377": {  # Following the Bread Crumbs — 연구소 매니저 사무실(나오는 자리에 따라 없어도 됨)
        "obj": {"639ae49a5e3c9b787264d675": {"keys": [["5c1e2a1e86f77431ea0ea84c"]]}}},
    "669fa3a3ad7f1eac2607ed48": {  # Health Care Privacy - Part 6 — 연구소 새니타 방
        "obj": {"6a6070549ba7daf0a3ca7ae9": {"keys": [["5efde6b4f5448336730dbd61"]]}}},
    "67a096577e86e067eb045733": {  # Hidden Layer
        "obj": {"67dbdd4d6a2e4b8e002b647d": {"keys": [["679b9716597ba2ed120c3d3f"]]}}},
    "67a0970744893b9f3f0d9b68": {  # Offensive Reconnaissance — 문 열쇠 + 미궁 입장 카드(둘 다)
        "obj": {"67dbe0f532ff08bfa13237a8": {"keys": [["679b9716597ba2ed120c3d3f"], ["679b9819a2f2dd4da9023512"]]}}},
    "657315e4a6af4ab4b50f3459": {  # Saving the Mole — 그라운드 제로 과학자 사무실
        "obj": {"6575a64d3fc09bdfb38b713d": {"keys": [["658199aa38c79576a2569e13"]]},
                "65817fbbb454159976c91917": {"keys": [["658199aa38c79576a2569e13"]]}}},
}


# 퀘스트 구역의 점 자리 보정 — 원본 자리가 걸을 수 있는 곳·지도 그림과 어긋난 것만.
# 원본은 구역 상자의 가운데라, 긴 띠·큰 상자면 문이 없는 복도 벽·바다 위·건물 사이에 찍히고 높이도 허공이 된다.
# old = 원본 가운데(x, z). 원본 자리가 바뀌면(1m 넘게) 저절로 아무 일도 안 한다. 같은 구역 id 가 여러 맵에 쓰여 목록으로 둔다.
ZONE_SPOT_FIX: dict = {
    # 리저브 '벙커'·'벙커 - 파트 2' 두 개의 출입문 중 하나 — 34~37m 띠의 양 끝이 실제 문. 1번 막사 북쪽 = '부가 목표 달성'이 뜨는 자리,
    # 나머지는 그 띠 안에서 사람들이 실제로 선 자리
    "prapor_025_area_2": [{"old": (-144.25, 6.19), "spots": [(-129.4, -9.98, 4.0), (-159.3, -9.98, 8.2)]}],  # 아카데미(블랙 비숍)
    "prapor_025_area_3": [{"old": (-149.41, 50.0), "spots": [(-147.0, -8.85, 67.3), (-153.9, -8.9, 33.7)]}],  # 1번 막사(블랙 폰)
    "prapor_025_area_4": [{"old": (-107.01, 77.49), "spots": [(-123.4, -9.39, 80.9), (-91.0, -9.39, 73.3)]}],  # 2번 막사(화이트 폰)
    # 등대 '정찰' 하수처리장 건물 지붕 아무 곳 — 원본은 세 건물 사이 물탱크 옆 허공. 걸은 좌표(높이 15.4m, 13명)가 모인 세 지붕
    "prapor_check_reconnaissance": [{"old": (-63.62, -673.22), "spots": [(-104.0, 15.4, -737.0), (-181.0, 15.4, -658.0), (38.9, 15.2, -648.8)]}],
    "Final_flare_btr": [{"old": (148.91, -154.7), "spots": [(130.6, 1.7, -147.2)]}],  # 등대 부두 신호탄 — 원본은 바다 위
    "place_peacemaker_010_2": [{"old": (235.56, 442.02), "spots": [(232.9, -62.8, 433.4)]}],  # 해안선 어부의 거처 — 원본은 집 밖 풀밭
    # 아래는 자리는 그대로, 높이만 실제로 서는 바닥으로(상자 가운데라 허공·땅속이었다 → '▲8m' 표시·층이 틀렸다)
    "shorl_exit_ne": [{"old": (462.9, -415.8), "spots": [(462.9, 19.7, -415.8)]}],
    "quest_ak-50_01_mech_place_01": [{"old": (45.47, -117.47), "spots": [(45.5, -3.6, -117.5)]}],
    "jaegar_collection_point_rezerve_base_flare": [{"old": (89.29, -124.45), "spots": [(89.3, -5.2, -124.5)]}],
    "event_labyrinth_02_mech_place_04": [{"old": (207.54, 360.17), "spots": [(207.5, 0.3, 360.2)]}],
    "jaegar_collection_point_rezerve_base": [{"old": (130.39, -139.45), "spots": [(130.4, -5.3, -139.4)]}],
    "event_labyrinth_02_mech_place_05": [{"old": (-625.82, 482.17), "spots": [(-625.8, -58.1, 482.2)]}],
    "quest_zone_last_flare": [{"old": (9.69, 217.15), "spots": [(9.7, 3.8, 217.2)]}],
    "quest_zone_c16_koll_2": [{"old": (62.18, 272.84), "spots": [(62.2, 4.1, 272.8)]}],
    "Killnewoil": [{"old": (417.35, 35.85), "spots": [(417.4, 2.5, 35.9)]}],
    "huntsman_020": [{"old": (194.58, 116.43), "spots": [(194.6, 0.7, 116.4)]}],
    "prapor_outposts": [{"old": (202.68, -126.77), "spots": [(202.7, 3.3, -126.8)]}, {"old": (-198.8, 222.0), "spots": [(-198.8, -0.4, 222.0)]}],
    "place_merch_022_1": [{"old": (-19.36, -239.9), "spots": [(-19.4, 28.5, -239.9)]}],
    "place_merch_022_2": [{"old": (-19.36, 129.34), "spots": [(-19.4, 28.5, 129.3)]}],
    "place_merch_022_3": [{"old": (-40.71, -54.56), "spots": [(-40.7, 28.5, -54.6)]}],
    "q14_10_kill_ice": [{"old": (438.79, 145.6), "spots": [(438.8, 28.5, 145.6)]}, {"old": (-591.8, -117.7), "spots": [(-591.8, -32.5, -117.7)]}],
    "jaegar_collection_point_lighthouse": [{"old": (-39.47, -863.11), "spots": [(-39.5, 13.4, -863.1)]}],
    "qlight_pr1_heli2_kill": [{"old": (-51.17, -573.21), "spots": [(-51.2, 3.1, -573.2)]}],
    "lijnik_storage_area_1": [{"old": (74.39, -107.05), "spots": [(74.4, -10.7, -107.1)]}],
    "quest_zone_kill_stilo": [{"old": (-97.2, -10.7), "spots": [(-97.2, 1.5, -10.7)]}],
    "Sandbox_2_Kord_exploration": [{"old": (56.6, 130.6), "spots": [(56.6, 32.5, 130.6)]}],  # 3층인데 2층으로 보였다(경계 32.3)
    "baraholshik_dejurniy_area_2": [{"old": (-164.96, 34.53), "spots": [(-165.0, 1.0, 34.5)]}],  # 1층인데 위층으로 보였다(경계 0.8)
}
# 퀘스트 아이템 자리의 높이 보정 — 바닥·서랍에 놓인 물건은 사람 눈높이보다 1~1.5m 낮아 한 층 아래로 보였다. 목표 id → [(x, z, 새 높이)]
ITEM_Y_FIX: dict = {
    "675c37d2da4b531ba8daaadd": [(50.0, -57.8, 5.9), (46.6, -57.8, 5.9), (46.8, -58.1, 5.9), (44.6, -58.4, 5.9)],  # 세관 Private Club 지갑(2층)
    "65817cabba2ba6ef71fc72ca": [(130.3, 23.7, 24.4), (119.7, 22.9, 24.4), (129.7, 25.2, 24.4), (128.2, 25.1, 24.4), (126.0, 26.2, 24.4)],  # 그라운드 제로 와인병
    "617bf2a6f8e6c97ec70878b7": [(139.2, -129.9, 4.7)],  # 등대 정보원의 서류가방
    "6091698a30bb620b3239874c": [(-59.0, -36.2, -2.6)],  # 리저브 의무 기록 #1
    "60ae12ffb809a474875907aa": [(-80.5, -30.8, -2.6)],  # 리저브 의무 기록 #2(같은 건물 같은 층)
    "638fd070202cd55bee01ca11": [(-177.1, 227.1, 5.5)],  # 시내 Audit 재무 기록(1층)
}
CAND_MERGE_M = 6.0  # 이 안에 모인 후보 자리는 한 곳으로 본다(같은 방의 책상 위 여러 자리)


def _outline_center(z: dict):
    """구역 윤곽(4각형 등)의 무게중심 (x, z). 윤곽이 없으면 None."""
    pts = [(float(q["x"]), float(q["z"])) for q in z.get("outline") or [] if isinstance(q, dict) and q.get("x") is not None and q.get("z") is not None]
    if len(pts) < 3:
        return None
    a = cx = cz = 0.0
    for (x0, z0), (x1, z1) in zip(pts, pts[1:] + pts[:1]):
        c = x0 * z1 - x1 * z0
        a, cx, cz = a + c, cx + (x0 + x1) * c, cz + (z0 + z1) * c
    return (cx / (3 * a), cz / (3 * a)) if abs(a) > 1e-6 else None


def _zone_spots(z: dict) -> list:
    """퀘스트 구역 하나 → 지도에 찍을 자리들(보통 가운데 하나)."""
    p = z.get("position")
    if not isinstance(p, dict) or p.get("x") is None or p.get("z") is None:
        return [p]
    px, pz = float(p["x"]), float(p["z"])
    for fx in ZONE_SPOT_FIX.get(z.get("id") or "") or []:
        if math.hypot(px - fx["old"][0], pz - fx["old"][1]) < 1.0:
            return [{"x": x, "y": y, "z": zz} for x, y, zz in fx["spots"]]
    # 자리값이 자기 윤곽의 가운데와 다르면 윤곽을 믿는다 — 그라운드 제로(21+) 네 구역은 자리값이 똑같이 43.9m 밀려 있다(윤곽은 저레벨
    # 그라운드 제로와 같다). 다른 구역은 3m 안. 윤곽이 깨진 구역(삼림 bunker1, 448m)은 건드리지 않는다.
    c = _outline_center(z)
    if c and 3.0 < math.hypot(c[0] - px, c[1] - pz) < 100.0:
        return [{**p, "x": c[0], "z": c[1]}]
    return [p]


def _item_spots(obj_id, cand: list, px: float, pz: float) -> list:
    """퀘스트 아이템의 후보 자리들 → 지도에 찍을 자리들(가까운 것부터). 붙어 있는 후보는 한 곳으로 모으고, 두 곳 이상이면 _cand = 몇 곳 중 하나인지,
    _alt = 가장 가까운 곳이 아님. 가장 가까운 한 곳만 찍으면 걸을 때마다 점이 옮겨 다니고 다른 후보는 알 수 없다."""
    ys = ITEM_Y_FIX.get(obj_id or "") or []
    fixed = []
    for p in cand:
        y = next((yy for x, zz, yy in ys if math.hypot(float(p["x"]) - x, float(p["z"]) - zz) < 0.6), None)
        fixed.append(p if y is None else {**p, "y": y})
    groups: list = []  # 원본 순서로 모은다 — 거리순으로 모으면 내가 움직일 때 대표 자리·곳 수가 바뀐다
    for p in fixed:
        for g in groups:
            if math.hypot(float(p["x"]) - float(g[0]["x"]), float(p["z"]) - float(g[0]["z"])) < CAND_MERGE_M                     and abs(float(p.get("y") or 0.0) - float(g[0].get("y") or 0.0)) < 2.5:
                g.append(p)
                break
        else:
            groups.append([p])
    # 대표 = 무리 안에서 나머지와의 거리 합이 가장 작은 실제 자리
    out = [min(g, key=lambda p: sum(math.hypot(float(p["x"]) - float(q["x"]), float(p["z"]) - float(q["z"])) for q in g)) for g in groups]
    if len(out) < 2:
        return out
    out.sort(key=lambda p: math.hypot(float(p["x"]) - px, float(p["z"]) - pz))
    return [{**p, "_cand": len(out), "_alt": i > 0} for i, p in enumerate(out)]


def _fix_task_keys(t: dict, fx: dict) -> dict:
    """옛 열쇠가 남았거나 열쇠가 빠진 퀘스트를 고친 사본으로(받아 둔 원본 문서는 건드리지 않는다)."""
    old = fx.get("old")

    def kid(k):
        return k.get("id") if isinstance(k, dict) else k

    t = dict(t)
    if old:
        needed = []
        for nk in t.get("neededKeys") or []:
            ks = [k for k in nk.get("keys") or [] if kid(k) != old]
            if ks:
                needed.append({**nk, "keys": ks})
        t["neededKeys"] = needed
    objs = []
    for o in t.get("objectives") or []:
        f = fx["obj"].get(o.get("id"))
        have = [kid(k) for g in o.get("requiredKeys") or [] for k in g]
        if f and (old in have if old else not have):
            o = {**o, "requiredKeys": [list(g) for g in f["keys"]]}
            if f.get("maps"):
                o["maps"] = [m for m in o.get("maps") or [] if kid(m) in f["maps"]]
                for fld in ("zones", "possibleLocations"):
                    o[fld] = [z for z in o.get(fld) or [] if kid(z.get("map")) in f["maps"]]
        objs.append(o)
    t["objectives"] = objs
    return t


def task_points(maps_doc: dict, task: dict) -> dict:
    """퀘스트 하나의 '지도에 찍을 수 있는 목표 자리' 수를 맵별로 센다 → {맵 slug: 개수}(가이드 사이트의 '앱 지도에 목표 표시'용).
    build_targets 와 같은 근거(구역 zones·후보 위치 possibleLocations·탈출 목표 exitName)를 쓰고, 변형 맵(밤 공장 등)은 본 맵으로 합친다."""
    maps = maps_doc or {}

    def slug_of(mid) -> Optional[str]:
        s = (maps.get(mid) or {}).get("normalizedName")
        if not s:
            return None
        s = EVENT_MAPS.get(s, s)
        return MAP_BASE.get(s, s)

    def ok(p) -> bool:
        return isinstance(p, dict) and p.get("x") is not None and p.get("z") is not None

    seen: set = set()
    for o in (task or {}).get("objectives") or []:
        for z in o.get("zones") or []:
            s = slug_of(z.get("map"))
            if s and ok(z.get("position")):
                seen.add((s, round(float(z["position"]["x"])), round(float(z["position"]["z"]))))
        for pl in o.get("possibleLocations") or []:
            s = slug_of(pl.get("map"))
            if s and any(ok(p) for p in pl.get("positions") or []):
                seen.add((s, "pl", o.get("id") or id(o)))  # 후보 여러 곳은 지도에 가장 가까운 한 곳만 찍는다
        exit_name = (o.get("exitName") or "").strip() if o.get("type") == "extract" else ""
        if exit_name:
            for mid, m in maps.items():
                if o.get("maps") and mid not in set(o.get("maps") or []):
                    continue
                s = slug_of(mid)
                for ex in m.get("extracts") or []:
                    if s and exit_name in _exit_keys(ex) and ok(ex.get("position")):
                        seen.add((s, round(float(ex["position"]["x"])), round(float(ex["position"]["z"]))))
    out: dict = {}
    for k in seen:
        out[k[0]] = out.get(k[0], 0) + 1
    return out


PARTY_Q_MAX = 60  # 파티에 보내는 진행 중 퀘스트 수 상한(파티 Worker 의 Q_MAX_IDS 와 같게)


def party_map_scores(maps_doc: dict, tasks: dict, lists: dict) -> list[dict]:
    """파티원별 진행 중 퀘스트(lists = {멤버 id: 퀘스트 id 집합}) → 맵별 '같이 할 퀘스트' 수.
    두 명 이상이 같이 진행 중이고 그 맵에 지도 목표가 있는 퀘스트만 센다.
    [{map, shared(2명 이상 공통 퀘스트 수), full(전원 공통 수), people(그 맵 공통 퀘스트를 가진 사람 수), tasks: [퀘스트 id](많이 겹치는 순)}]
    순서 = 겹치는 사람 수의 합(퀘스트마다 가진 사람 수를 더한 값 — 한 판에 여러 사람 퀘스트가 얼마나 진행되나)이 큰 순 → 전원 공통 → 공통 수.
    ('전원 공통'을 먼저 보면 한 명만 적게 겹쳐도 공통 퀘스트가 많은 맵이 뒤로 밀린다.) 멤버가 2명 미만이면 빈 목록."""
    members = [m for m, ids in (lists or {}).items() if ids is not None]
    if len(members) < 2:
        return []
    holders: dict = {}
    for m in members:
        for tid in set(lists[m] or ()):
            holders.setdefault(tid, set()).add(m)
    by_map: dict = {}
    for tid, hs in holders.items():
        if len(hs) < 2:
            continue
        for slug in task_points(maps_doc, (tasks or {}).get(tid) or {}):
            row = by_map.setdefault(slug, {"map": slug, "shared": 0, "full": 0, "weight": 0, "who": set(), "tasks": []})
            row["shared"] += 1
            row["weight"] += len(hs)
            row["full"] += 1 if len(hs) == len(members) else 0
            row["who"] |= hs
            row["tasks"].append((len(hs), tid))
    out = []
    for row in by_map.values():
        row["tasks"].sort(key=lambda x: (-x[0], x[1]))
        out.append({"map": row["map"], "shared": row["shared"], "full": row["full"], "weight": row["weight"], "people": len(row["who"]),
                    "tasks": [tid for _, tid in row["tasks"]]})
    out.sort(key=lambda r: (-r["weight"], -r["full"], -r["shared"], r["map"]))
    return out


def all_tasks(tasks_doc: dict) -> dict:
    """퀘스트 문서의 상인 퀘스트 + 메인(스토리) 퀘스트 → {id: 퀘스트}.
    tarkov.dev 는 스토리 챕터를 이미 같은 모양(챕터별 tasks = 상인 퀘스트와 같은 필드)으로 만들지만 운영 데이터에서는
    'not ready for prime time' 이라며 지운다(tarkov-data-manager update-quests.mjs). 그래서 지금은 지도에
    메인 퀘스트가 안 나온다. 공개되면 바로 뜨도록 'story' 목록이 생기면 함께 읽는다. 상인 퀘스트와 id 가
    겹치면 상인 퀘스트가 이긴다."""
    out = dict((tasks_doc or {}).get("tasks") or {})
    for ch in (tasks_doc or {}).get("story") or []:
        for t in (ch or {}).get("tasks") or []:
            if isinstance(t, dict) and t.get("id") and t["id"] not in out:
                out[t["id"]] = t
    # 받은 문서에서 빠진 퀘스트(data/missing_tasks.json)를 채운다 — 받은 문서에 그 id 가 있으면 받은 것
    import missing_tasks

    out = missing_tasks.merge_tasks(out)
    for tid, fx in TASK_KEY_FIX.items():
        if isinstance(out.get(tid), dict):
            out[tid] = _fix_task_keys(out[tid], fx)
    return out


def _merge_season_same(rows: list, base: str) -> None:
    """시즌에서 두 이름으로 실린 같은 탈출구를 게임 화면 이름 한 줄로(rows 를 그 자리에서 고친다).
    en 은 남는 줄 것 그대로 — 열린 탈출구·조건을 맞추는 열쇠다."""
    for shown, key in extract_current.season_same(base).items():
        exs = [e for e in rows if e.get("kind", "extract") == "extract"]
        dup = next((e for e in exs if extract_current.norm(e.get("en")) == shown), None)
        keep = next((e for e in exs if e is not dup and (extract_current.lookup(base, e.get("en"))[2] or extract_current.norm(e.get("en"))) == key), None)
        if dup and keep:
            keep["name"] = dup.get("name") or keep.get("name")
            rows[:] = [e for e in rows if e is not dup]


def _drop_season_names(rows: list, base: str) -> None:
    """일반·PVE 에서는 시즌 화면에서만 쓰는 이름의 겹친 줄을 뺀다(같은 자리에 원래 이름의 줄이 있을 때만)."""
    exs = [e for e in rows if e.get("kind", "extract") == "extract"]
    keys = {extract_current.lookup(base, e.get("en"))[2] or extract_current.norm(e.get("en")) for e in exs}
    gone = {shown for shown, key in extract_current.season_same(base).items() if key in keys}
    if gone:
        rows[:] = [e for e in rows if e.get("kind", "extract") != "extract" or extract_current.norm(e.get("en")) not in gone]


def build_targets(maps_doc: dict, map_slug: str, loc_maps: dict, tasks: dict, loc_tasks: dict,
                  active: set[str], pose: dict, loc_en: Optional[dict] = None,
                  key_names: Optional[dict] = None, lang: str = "", mode: str = "regular",
                  party: Optional[dict] = None) -> list[dict]:
    """맵의 탈출구·트랜짓·진행 중 퀘스트 목표 → 내 위치 기준 거리·상대 각도·높이 차.
    party = {퀘스트 id: 그 퀘스트를 하는 파티원 수} — 나는 진행 중이 아닌데 파티원이 하는 퀘스트. 같은 줄 모양에 party=n 을 붙여 낸다.
    lang = 받기만 한다(탈출구 이름은 게임 표기 그대로 — _disp_name).
    mode = 손으로 더한 탈출구(extract_current.extra_extracts)를 그 모드에서만 얹는 데 쓴다."""
    maps = maps_doc or {}
    by_slug = {m.get("normalizedName"): (mid, m) for mid, m in maps.items()}
    if map_slug not in by_slug:
        return []
    mid, m = by_slug[map_slug]
    # 퀘스트 구역은 대표 맵 id로 적혀 있는 경우가 있다(야간 공장·21+ 등) → 같은 계열 id를 함께 본다
    base = MAP_BASE.get(map_slug, map_slug)
    ids = {mid} | {i for i, mm in maps.items() if mm.get("normalizedName") in (base, map_slug)}
    px, py, pz = pose["x"], pose["y"], pose["z"]
    hd = pose.get("heading")
    out: list[dict] = []
    listed: list[dict] = []  # 자리를 모르는 이 맵 목표 — 점 없이 목록 줄로만

    def add(kind, name, pos, **extra):
        if not isinstance(pos, dict) or pos.get("x") is None or pos.get("z") is None:
            return
        dist, rel = relative(px, pz, hd, float(pos["x"]), float(pos["z"]))
        dy = float(pos.get("y") or py) - py
        out.append({"kind": kind, "name": name, "dist": round(dist, 1),
                    "rel": None if rel is None else round(rel, 1), "dy": round(dy, 1),
                    # 전체 지도(2단계)가 같은 점을 찍을 수 있게 게임 좌표도 준다
                    "x": round(float(pos["x"]), 1), "y": round(float(pos.get("y") or py), 1), "z": round(float(pos["z"]), 1),
                    **extra})

    seen_ex: dict[str, dict] = {}
    for ex in m.get("extracts") or []:
        # 1.0 개편 때 없어진 탈출구는 tarkov.dev 문서에 그대로 남아 있다 → 위키 현재 표(extract_current)로 걸러내고 진영도 표 값으로.
        # PMC·스캐브 두 줄로 든 같은 탈출구(위키는 'All' 하나)는 하나만
        keep, wfac, wkey = extract_current.lookup(map_slug, _loc(loc_en, ex.get("name"), None)) if loc_en else (True, None, "")
        if not keep:
            continue
        # 조건은 extract_conditions 의 사실 자료(우리 문장 틀) — 데이터의 switches 는 맵 전체 스위치가 모든 탈출구에 붙어 있어 쓰면 틀린다
        tags, _text, _give = extract_conditions.conditions(map_slug, ex)
        if mode == "pvp-season" and "sometimes" in tags and (extract_current.season_rule_for(map_slug, _loc(loc_en or {}, ex.get("name"), ex.get("name"))) or {}).get("late"):
            tags.discard("sometimes")  # 시즌에는 레이드 도중에 열리는 곳 — '열리는 판만'이 아니라 시간 조건
        if wkey and wkey in seen_ex:
            # 두 줄의 조건은 합친다 — 세관 옛 주유소는 스캐브 줄이 먼저라 합치지 않으면 PMC 줄에만 있는 조건이 빠진다
            prev = seen_ex[wkey]
            had_cond = bool(prev.get("cond"))
            prev["cond"] = sorted(set(prev.get("cond") or []) | set(tags))
            prev["switch"] = "lever" in prev["cond"]
            prev["paid"] = "paid" in prev["cond"]
            # 두 줄 이름이 다르면(세관 스캐브 'Old Gas Station Gate' · PMC 'Old Gas Station') 사이트와 같은 줄의 이름.
            # 영어판으로 돌리면 zh '老加油站'·ru 'Дорога на Таможню' 가 영어가 돼 사이트와 달라진다 →
            # 사이트 current_extracts(guide_static.py)와 같이 첫 줄을 쓰되, 첫 줄에 조건이 없고 이 줄에 있으면 이 줄 — 한국어 결과는 같음
            if not had_cond and tags:
                prev["name"] = _disp_name(loc_maps, loc_en, ex.get("name"), lang)
            continue
        fac = wfac or ex.get("faction") or "shared"
        n0 = len(out)
        add("extract", _disp_name(loc_maps, loc_en, ex.get("name"), lang), ex.get("position"),
            en=_loc(loc_en or {}, ex.get("name"), ex.get("name")), faction=fac, switch="lever" in tags, paid="paid" in tags, cond=sorted(tags))
        if wkey and len(out) > n0:  # 좌표가 없어 안 들어간 줄은 기억하지 않는다(다음 줄이 대신 들어가게)
            seen_ex[wkey] = out[-1]
    # tarkov.dev 에 없지만 게임에 있는 탈출구(우리 표에 근거와 좌표를 적어 더한 줄 — 등대 V-Ex 는 PvE 에서만)
    for ex in extract_current.extra_extracts(map_slug, mode):
        if extract_current.norm(ex["name"]) not in seen_ex and not _same_place([t for t in out if t["kind"] == "extract"], ex["position"], ex["faction"]):
            add("extract", ex["name"], ex["position"], en=ex["name"], faction=ex["faction"], switch=False, paid=False, cond=[])
    if (mode or "").lower() == "pvp-season":
        _merge_season_same(out, base)
    else:
        _drop_season_names(out, base)
    for tr in m.get("transits") or []:
        dest = tr.get("map")
        dest_id = dest.get("id") if isinstance(dest, dict) else dest
        dest_name = _loc(loc_maps, (maps.get(dest_id) or {}).get("name"), None)
        add("transit", _transit_name(loc_maps, tr, dest_name or "Transit"), tr.get("position"), dest=dest_name)

    party_only = {q: n for q, n in (party or {}).items() if q not in active}
    for tid in list(active) + sorted(party_only):
        t = tasks.get(tid)
        if not t:
            continue
        pmark = {"party": party_only[tid]} if tid in party_only else {}
        tname = _loc(loc_tasks, t.get("name"), t.get("name"))
        tname = re.sub(r"\s*\[(?:PVP|PVE) ZONE\]\s*$", "", tname or "")
        for o in t.get("objectives") or []:
            desc = _loc(loc_tasks, o.get("description"), None)
            if not desc or desc == o.get("description"):
                desc = ""
            keys: list[str] = []
            key_alts: list[dict] = []  # 목록의 열쇠를 눌러 나오는 곳을 지도에 고정하려면 id 가 필요
            for grp in o.get("requiredKeys") or []:
                pairs = [(i, (key_names or {}).get(i)) for i in grp if isinstance(i, str)]
                pairs = [(i, n) for i, n in pairs if n]
                if pairs:
                    keys.append(" / ".join(n for _, n in pairs))
                    key_alts.extend({"id": i, "name": n} for i, n in pairs if all(x["id"] != i for x in key_alts))
            # 같은 구역이 대표 맵·변형 맵(그라운드 제로↔21+, 공장↔야간 공장)에 0.3~1m 다른 좌표로 한 벌씩 적혀 있어
            # 둘 다 읽으면 점이 두 개씩 겹쳐 찍힌다 → 지금 맵 구역을 먼저 놓고 아래에서 3m 안 사본을 버린다
            # (대표 맵에만 있는 떨어진 위치는 남긴다 — 그라운드 제로 '미심쩍은 하청업체' 차량 등은 21+ 자료에 한 곳이 빠져 있다)
            zs = o.get("zones") or []
            pts = [p for z in zs if z.get("map") == mid for p in _zone_spots(z)] + \
                  [p for z in zs if z.get("map") in ids and z.get("map") != mid for p in _zone_spots(z)]
            # 탈출 목표('차량 탈출구 이용하기' 등)는 구역 좌표가 없다 → exitName(탈출구 내부 이름)이 이 맵 탈출구와 맞으면 그 자리에
            # (그라운드 제로 '불타는 바퀴' = Sandbox_VExit. 데이터에 앞 공백 섞인 이름도 있음)
            exit_name = (o.get("exitName") or "").strip() if o.get("type") == "extract" else ""
            if exit_name and (not o.get("maps") or ids & set(o.get("maps") or [])):
                pts += [ex.get("position") for ex in m.get("extracts") or [] if exit_name in _exit_keys(ex)]
                # '○○로 지역 이동하기'는 이름이 'WOO_TRANSIT_17' 꼴 — 탈출구가 아니라 이 맵의 지역 이동(트랜짓) 번호다
                tm = re.match(r"^[A-Z]+_TRANSIT_(\d+)$", exit_name)
                if tm:
                    pts += [tr.get("position") for tr in m.get("transits") or [] if str(tr.get("id")) == tm.group(1)]
            pls = o.get("possibleLocations") or []
            cand = [p for pl in pls if pl.get("map") in ids for p in pl.get("positions") or []
                    if isinstance(p, dict) and p.get("x") is not None and p.get("z") is not None]
            pts += _item_spots(o.get("id"), cand, px, pz)
            # 같은 목표의 점이 3m 안에 붙어 있으면 먼저 놓은 것 하나만(반올림 비교는 0.3m 차이도 경계에 걸리면 두 점으로 남겼다)
            # 높이가 2m 넘게 다르면 다른 층 목표로 보고 둘 다 둔다
            kept: list[tuple[float, float, float]] = []
            for p in pts:
                if not isinstance(p, dict) or p.get("x") is None or p.get("z") is None:
                    continue
                qx, qz, qy = float(p["x"]), float(p["z"]), float(p.get("y") or 0.0)
                if any(math.hypot(qx - a, qz - b) < 3.0 and abs(qy - c) < 2.0 for a, b, c in kept):
                    continue
                kept.append((qx, qz, qy))
                add("quest", tname, p, objective=desc, optional=bool(o.get("optional")), task=tid,
                    slug=t.get("normalizedName") or None,  # 가이드 상세(/guide/quest/<slug>/) 바로가기용
                    keys=keys or None,  # 목표에 필요한 열쇠 이름(대체 열쇠는 " / " 로)
                    key_alts=key_alts or None,  # [{id, name}] — 목록의 열쇠 누르기용
                    obj=o.get("id"), **pmark,
                    **({"cand": p["_cand"], "alt": bool(p.get("_alt"))} if p.get("_cand") else {}))  # 후보 n곳 중 하나 · alt = 가장 가까운 곳이 아님
            # 이 맵에서 하는 목표인데 자리 자료가 없으면(새로 나온 퀘스트·보충 퀘스트) 지도 목록에서 통째로 빠져
            # 퀘스트가 없는 것처럼 보인다 → 좌표 없이 목록 줄로만 낸다. 처치·탈출 목표는 자리가 없는 것이 정상이라 뺀다
            omaps = set(o.get("maps") or [])
            if (not kept and desc and omaps and omaps <= ids and o.get("type") not in ("shoot", "extract")
                    and not zs and not pls):
                listed.append({"kind": "quest", "name": tname, "dist": None, "rel": None, "dy": None,
                               "objective": desc, "optional": bool(o.get("optional")), "task": tid,
                               "slug": t.get("normalizedName") or None, "keys": keys or None,
                               "key_alts": key_alts or None, "obj": o.get("id"), "nospot": True, **pmark})
    out = _merge_same_task_spots(out)
    out.sort(key=lambda r: r["dist"])
    listed.sort(key=lambda r: bool(r.get("party")))  # 자리 모르는 줄도 내 퀘스트 먼저
    return out + listed  # 자리 모르는 목표는 거리순 뒤에


def _merge_same_task_spots(targets: list[dict]) -> list[dict]:
    """같은 퀘스트의 서로 다른 목표가 같은 자리(3m·높이 2m 안)에 있으면 점 하나로 — 목표 문구는 ' / ' 로 잇고 목표 id 는 objs 에.
    세관 '써스티 - 배달'(은닉 장소 찾기 + 프로판 탱크 숨기기, 0m)·'화학 - 파트 4'(차량 찾기 +
    마커 설치, 0m)처럼 따로 찍으면 이름표가 점 양옆에 하나씩 붙고 목록도 두 줄이 된다.
    스토리 목표(story_targets)도 같은 자리는 한 점으로 잇는다. 숨기기(✕)는 퀘스트(task) 단위라 합쳐도 그대로 된다."""
    out: list[dict] = []
    for t in targets:
        if t.get("kind") == "quest":
            same = next((u for u in out if u.get("kind") == "quest" and u.get("task") == t.get("task")
                         and math.hypot(u["x"] - t["x"], u["z"] - t["z"]) < 3.0 and abs(u["y"] - t["y"]) < 2.0), None)
            if same is not None:
                if t.get("objective") and t["objective"] not in (same.get("objective") or ""):
                    same["objective"] = f"{same['objective']} / {t['objective']}" if same.get("objective") else t["objective"]
                same["optional"] = bool(same.get("optional")) and bool(t.get("optional"))
                # 후보 자리끼리 합치면 하나라도 '가까운 곳'이면 가까운 곳, 후보가 아닌 목표와 합치면 후보 표시를 뗀다
                if same.get("cand") and t.get("cand"):
                    same["alt"] = bool(same.get("alt")) and bool(t.get("alt"))
                    same["cand"] = max(same["cand"], t["cand"])
                else:
                    same.pop("cand", None)
                    same.pop("alt", None)
                if t.get("keys"):
                    same["keys"] = list(dict.fromkeys((same.get("keys") or []) + t["keys"]))
                if t.get("key_alts"):  # 화면은 key_alts 가 있으면 그것으로 칩을 그린다 — keys 와 같이 합쳐야 열쇠가 빠지지 않는다
                    have = {a.get("id") for a in same.get("key_alts") or []}
                    same["key_alts"] = (same.get("key_alts") or []) + [a for a in t["key_alts"] if a.get("id") not in have]
                same.setdefault("objs", [same.get("obj")] if same.get("obj") else [])
                if t.get("obj") and t["obj"] not in same["objs"]:
                    same["objs"].append(t["obj"])
                continue
        out.append(t)
    return out


GOONS_ESCORTS: set = {"followerBigPipe", "followerBirdEye"}


def boss_name(m: dict, mob: str, loc_maps: dict, loc_en: Optional[dict] = None) -> str:
    """보스 표시 이름. Knight 가 Big Pipe·Birdeye 를 데리고 나오는 맵(세관·삼림·해안선·등대)에서는 세 명 무리의 통칭 'Goons' 로 낸다
    (게임 번역표엔 개별 이름만 있어 통칭은 여기서 붙이고, 언어별 이름은 BOSS_NAME_FALLBACK).
    호위가 다른 맵(쇄빙선 — 로그만 데리고 나옴)에서는 Knight 그대로."""
    if mob == "bossKnight":
        b = next((x for x in m.get("bosses") or [] if x.get("mob") == mob), None)
        esc = {(e.get("mob") if isinstance(e, dict) else e) for e in ((b or {}).get("escorts") or [])}
        if GOONS_ESCORTS <= esc:
            return "Goons"
    # 번역표가 아직 코드 그대로 돌려주는 새 보스는 게임 공지의 이름으로
    for name in (_loc(loc_maps, mob), _loc(loc_en, mob)):
        if name and name != mob:
            return name
    return MOB_NAME_FALLBACK.get(mob, mob)


def boss_zones(m: dict, loc_maps: dict, loc_en: Optional[dict] = None, cult: bool = False) -> list:
    """맵의 보스 스폰 구역(tarkov.dev bosses[].spawnLocations) → 구역별로 합친 목록.
    cult=True 면 광신도(CULT_MOBS)만, 아니면 광신도를 뺀 보스만(광신도는 보스와 따로 낸다).
    [{name: 구역 이름, pts: [[x, z]…], bosses: [{name, chance}]}]. PMC(pmcBEAR/pmcUSEC)는 보스가 아니라 뺀다.
    구역 좌표가 비어 있으면 spawns 에서 같은 zoneName 의 점들로 채운다(세관 기숙사·주유소). 그래도 없으면 그 구역은 생략."""
    def ok(p):
        return isinstance(p, dict) and p.get("x") is not None and p.get("z") is not None
    by_zone: dict = {}
    for s in m.get("spawns") or []:
        zn = s.get("zoneName")
        if zn and ok(s.get("position")):
            by_zone.setdefault(zn, []).append([round(float(s["position"]["x"]), 1), round(float(s["position"]["z"]), 1)])
    user = _user_boss_zones(m, loc_maps, loc_en, cult)
    if user is not None:  # 손으로 직접 찍은 구역이 있는 맵은 게임 자료 계산 대신 그것을 쓴다
        fresh = set() if cult else _new_boss_mobs(m)
        if not fresh:
            return user
        # 표를 만든 뒤 게임에 새로 생긴 보스(표 어느 맵에도 없는 코드)는 표에 자리가 없어 통째로 빠진다 → 그 보스만 게임 자료 계산으로 더한다
        m = dict(m, bosses=[b for b in m.get("bosses") or [] if b.get("mob") in fresh])
    zones: dict = {}
    spots = BOSS_SPOTS.get(m.get("normalizedName") or "", {})
    for b in m.get("bosses") or []:
        mob = b.get("mob") or ""
        if not mob or mob.startswith("pmc") or mob in NON_BOSS_MOBS or (mob in CULT_MOBS) != cult:
            continue
        bname = boss_name(m, mob, loc_maps, loc_en)
        chance = float(b.get("spawnChance") or 0)
        placed = False
        for sl in b.get("spawnLocations") or []:
            key = sl.get("spawnKey") or sl.get("name")
            if not key:
                continue
            pts = ([[round(float(p["x"]), 1), round(float(p["z"]), 1)] for p in sl.get("positions") or [] if ok(p)]
                   or by_zone.get(key) or [list(p) for p in BOSS_ANCHORS.get(m.get("normalizedName") or "", {}).get(key, [])])
            if key in spots:
                pts = _spot_pts(pts, spots[key])
            if not pts:
                continue
            en_name = _loc(loc_en, sl.get("name")) or sl.get("name") or ""
            # '아무 스캐브 스폰'(BotZone·ZoneSandbox): 맵의 스캐브 스폰 전부가 후보 → 상자로 그리면 지도 전체를 덮는다(그라운드 제로 64점, 공장).
            # 점은 중심 하나만 두고 anywhere 표시 → 프런트가 상자 대신 '맵 전역' 표식으로 그린다.
            anywhere = en_name.lower() == "any scav spawn" or key in ("BotZone", "ZoneSandbox")
            zname = _loc(loc_maps, sl.get("name")) or en_name or key
            if re.search(r"\d", zname) and " " not in zname:
                zname = ""  # '2BDPort28' 같은 내부 코드(터미널·쇄빙선)는 이름으로 안 보여 준다 → 보스 이름만
            z = zones.setdefault(key, {"name": zname, "pts": pts, "bosses": [], "anywhere": anywhere})
            placed = True
            if not any(x["name"] == bname for x in z["bosses"]):
                z["bosses"].append({"name": bname, "chance": round(chance * float(sl.get("chance") or 1), 2)})
        # 스폰 장소 목록 자체가 빈 보스(파르티잔 — 맵을 돌아다님) → '맵 전역' 표식 하나.
        # 장소는 있는데 좌표만 없는 보스(터미널 타길라·쇄빙선 일부)는 정해진 자리에 나오므로 맵 전역으로 그리지 않는다(그대로 생략)
        if not placed and not (b.get("spawnLocations") or []) and chance > 0 and not cult:
            allp = [p for ps in by_zone.values() for p in ps]
            if allp:
                cx = sum(p[0] for p in allp) / len(allp); cz = sum(p[1] for p in allp) / len(allp)
                z = zones.setdefault(f"roam:{mob}", {"name": "", "pts": [[round(cx, 1), round(cz, 1)]], "bosses": [], "anywhere": True})
                z["bosses"].append({"name": bname, "chance": round(chance, 2)})
    for map_slug, mob, en_name, keys in BOSS_EXTRA if not cult else ():
        if m.get("normalizedName") != map_slug:
            continue
        b = next((x for x in m.get("bosses") or [] if x.get("mob") == mob), None)
        pts = [p for k in keys for p in by_zone.get(k, [])]
        if not b or not pts:
            continue
        bname = boss_name(m, mob, loc_maps, loc_en)
        z = zones.setdefault(f"extra:{mob}:{en_name}", {"name": en_name, "pts": pts, "bosses": [], "anywhere": False})
        if not any(x["name"] == bname for x in z["bosses"]):
            z["bosses"].append({"name": bname, "chance": round(float(b.get("spawnChance") or 0), 2)})
    # 한 구역 이름 아래 점들이 지도 양 끝의 여러 무리로 갈라져 있는 경우가 있다(해안선 '온실' = 별장 4점 + 600m 떨어진 2점,
    # '기상 관측소' = 1km 떨어진 2무리, 삼림 제재소·폐허 마을, 리저브 K 건물). 지도는 구역을 점 전체를 감싸는 사각형으로
    # 그리므로 무리가 갈라지면 지도 절반을 덮는 상자가 된다. 어느 무리가 맞는지는 데이터로 가릴 수 없어
    # 점은 그대로 두고, BOSS_CLUSTER_M 안으로 이어지는 점끼리 묶어 무리마다 따로 낸다(이름·보스·확률은 같게).
    out = []
    for z in zones.values():
        z["bosses"].sort(key=lambda x: -x["chance"])
        if z.get("anywhere"):
            cx = sum(p[0] for p in z["pts"]) / len(z["pts"]); cz = sum(p[1] for p in z["pts"]) / len(z["pts"])
            out.append({**z, "pts": [[round(cx, 1), round(cz, 1)]], "main": True})
            continue
        # main = 지도가 배지·이름표(보스·확률)를 다는 무리(무리마다 같은 표시가 반복되지 않게).
        # 기준점이 있는 구역(BOSS_SPOTS)은 첫 기준점에 가장 가까운 무리 + 보탠 자리(add)가 든 무리, 없으면 점이 가장 많은 무리.
        # ('점이 가장 많은 무리'만 쓰면 삼림 슈트르만 배지가 USEC 캠프에, 해안선 군즈가 동쪽 마을 끝에 붙는다)
        groups = _village_groups(z["pts"])
        spot = next((sp for k2, sp in spots.items() if zones.get(k2) is z), None)
        if spot:
            ax, az = spot["at"][0]
            near = min(range(len(groups)), key=lambda k: min(math.hypot(p[0] - ax, p[1] - az) for p in groups[k]))
            add = [[float(a), float(b)] for a, b in spot.get("add") or []]
            mains = {near} | {k for k, g in enumerate(groups) if any(p in add for p in g)}
        else:
            mains = {max(range(len(groups)), key=lambda k: len(groups[k]))}
        for k, grp in enumerate(groups):
            out.append({**z, "pts": grp, "main": k in mains})
    return (user or []) + out


def _new_boss_mobs(m: dict) -> set:
    """이 맵 게임 자료의 보스 가운데 boss_user.json 어느 맵에도 없는 코드(= 표를 만든 뒤 생긴 보스).
    PMC·보스 아닌 무리·광신도는 뺀다. 표에 있는 보스를 이 맵에서 일부러 뺀 경우는 건드리지 않는다(표 전체 기준이라)."""
    known = {"bossKnight" if b.get("mob") == "Goons" else b.get("mob")
             for rows in (boss_user_doc().get("maps") or {}).values() if isinstance(rows, list)
             for z in rows if isinstance(z, dict) for b in z.get("mobs") or [] if isinstance(b, dict)}
    return {mob for b in m.get("bosses") or []
            if (mob := b.get("mob")) and not mob.startswith("pmc") and mob not in NON_BOSS_MOBS
            and mob not in CULT_MOBS and mob not in known}


_BOSS_USER: Optional[dict] = None


def boss_user_doc() -> dict:
    """지도 편집 화면에서 손으로 직접 찍은 보스·광신도 구역 — data/boss_user.json.
    {maps: {맵: [{kind: boss|cult, mobs: [{mob, chance}], zone: 게임 구역 이름(번역 키), label: 직접 쓴 이름(한국어),
    pts: [[x, z]…], shape: poly(찍은 점을 이은 모양)|round(같은 모양 + 모서리 둥글게, r = 반경 m)|hull(점 둘레를 감쌈)|any(맵 전역), main: 아이콘 여부, at: 아이콘 자리}]}}.
    이 파일에 든 맵은 게임 자료 계산(boss_zones 아래쪽) 대신 이것만 쓴다. 파일이 없으면 전부 게임 자료."""
    global _BOSS_USER
    if _BOSS_USER is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _BOSS_USER = json.loads((base / "data" / "boss_user.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            _BOSS_USER = {}
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 보스 구역(사용자) 로드 실패: {e}")
            _BOSS_USER = {}
    return _BOSS_USER


def _user_boss_zones(m: dict, loc_maps: dict, loc_en: Optional[dict], cult: bool) -> Optional[list]:
    """boss_user.json 에 이 맵이 있으면 그 구역 목록(boss_zones 와 같은 모양), 없으면 None. 점·보스가 빈 구역은 건너뛴다.
    poly = 찍은 점을 그대로 이은 다각형(3점부터), at = 아이콘 자리, label = 직접 쓴 이름(map_features 가 한국어일 때만 name 으로)."""
    rows = (boss_user_doc().get("maps") or {}).get(m.get("normalizedName") or "")
    if not isinstance(rows, list):
        return None
    # 저장된 확률은 찍을 때 본 한 모드 값이라 그대로 쓰면 PvE·PvP 가 같게 나온다.
    # 구역(zone)이 지금 모드 문서의 그 보스 spawnLocations 에 있으면 boss_zones 와 같은 식(spawnChance × 구역 chance)으로 다시 계산,
    # 없으면 저장값 그대로. 모양·이름·층은 사용자 것 그대로(파일은 안 고침).
    live: dict = {}
    locs: dict = {}  # 보스 → 이 모드의 스폰 장소 키 목록(빈 목록 = 돌아다니는 보스)
    for b in m.get("bosses") or []:
        mob = b.get("mob")
        if not mob:
            continue
        try:
            sc = float(b.get("spawnChance") or 0)
            locs[mob] = []
            live[(mob, "")] = round(sc, 2)  # 장소 없는 보스(파르티잔)용
            for sl in b.get("spawnLocations") or []:
                ks = [k for k in (sl.get("spawnKey"), sl.get("name")) if k]
                if ks:
                    locs[mob].append(ks[0])
                for k in ks:
                    live[(mob, k)] = round(sc * float(sl.get("chance") or 1), 2)
        except (TypeError, ValueError):
            continue
    ok_rows = [z for z in rows if isinstance(z, dict) and (z.get("kind") == "cult") == cult]
    # 손으로 찍은 파일의 'Goons'(묶음 이름) = tarkov.dev bossKnight
    alias = {"Goons": "bossKnight"}
    named = {alias.get(b.get("mob"), b.get("mob")) for z in ok_rows if z.get("zone") for b in z.get("mobs") or [] if isinstance(b, dict)}

    def eff(mob: str, zone: str):
        """다시 계산할 (보스, 구역) 키 — 없으면 None(저장값). zone 이 빈 줄은 그 보스를 이름 있는 구역으로 찍은 줄이 없을 때만:
        스폰 장소 0곳(돌아다님) → spawnChance, 1곳 → 그 장소 값."""
        mk = alias.get(mob, mob)
        if zone:
            return (mk, zone) if (mk, zone) in live else None
        if mk not in locs:
            return None
        if mk in named:  # 이름 있는 구역으로도 찍은 보스 — 나누지 않은 그 보스 확률
            return (mk, "") if len(locs[mk]) == 1 else None
        if not locs[mk]:
            return (mk, "")
        return (mk, locs[mk][0]) if len(locs[mk]) == 1 else None

    def absent(mob: str, zone: str) -> bool:
        """시즌에는 나오지 않는 보스이거나 쓰지 않는 구역인가(시즌은 보스 자리가 줄었다). 다른 모드·보스 목록을 못 받았을 때는 False."""
        mk = alias.get(mob, mob)
        if not m.get("_season") or not locs:
            return False
        return mk not in locs or bool(zone and locs[mk] and (mk, zone) not in live)

    # 같은 보스·같은 구역을 여러 모양으로 찍었으면(인터체인지 Center 두 곳) 구역 확률을 그 수로 나눠 두 번 세지 않는다
    dup: dict = {}
    for z in ok_rows:
        for b in z.get("mobs") or []:
            if isinstance(b, dict) and b.get("mob"):
                k = eff(b["mob"], z.get("zone") or "")
                if k and (k[1] or not locs[k[0]]):
                    dup[k] = dup.get(k, 0) + 1
    out = []
    for z in rows:
        if not isinstance(z, dict) or (z.get("kind") == "cult") != cult:
            continue
        try:
            pts = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in z.get("pts") or []]
            bosses = [{"name": boss_name(m, b["mob"], loc_maps, loc_en),
                       "chance": (round(live[k] / dup.get(k, 1), 2) if (k := eff(b["mob"], z.get("zone") or "")) else round(float(b.get("chance") or 0), 2))}
                      for b in z.get("mobs") or [] if b.get("mob") and not absent(b["mob"], z.get("zone") or "")]
            at = [round(float(z["at"][0]), 1), round(float(z["at"][1]), 1)] if z.get("at") else None
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        anywhere = z.get("shape") == "any"  # 맵 전역 = 지도 왼쪽 위에 따로 표시 → 점이 없어도 된다
        if not bosses or (not pts and not anywhere):
            continue
        bosses.sort(key=lambda x: -x["chance"])
        zk = z.get("zone") or ""
        name = (_loc(loc_maps, zk) or _loc(loc_en, zk) or zk) if zk else ""
        if re.search(r"\d", name) and " " not in name:
            name = ""
        if anywhere:
            pts = [[round(sum(p[0] for p in pts) / len(pts), 1), round(sum(p[1] for p in pts) / len(pts), 1)]] if pts else [[0.0, 0.0]]
        row = {"name": name, "pts": pts, "bosses": bosses, "anywhere": anywhere, "main": anywhere or z.get("main") is not False}
        if z.get("shape") in ("poly", "round") and len(pts) >= 3:
            row["poly"] = True
            if z.get("shape") == "round":  # 모서리를 둥글게(반경 m, border-radius 처럼)
                try:
                    row["round"] = round(min(80.0, max(1.0, float(z.get("r") or 12))), 1)
                except (TypeError, ValueError):
                    row["round"] = 12.0
        if at and not anywhere:
            row["at"] = at
        if z.get("label"):
            row["label"] = str(z["label"])[:40]
        if z.get("floor"):  # 리저브 글루하 하나는 벙커(지하)에 스폰 → 구역에 층(그림 층 id, "base" = 지상)
            row["floor"] = str(z["floor"])[:40]
        out.append(row)
    return out


def _spot_pts(pts: list, spot: dict) -> list:
    """기준점 표(BOSS_SPOTS)로 구역 점을 거른다: 반경 r 안의 점만 남기고(하나도 없으면 기준점 자체), add 자리를 보탠다. r 이 없으면 점은 그대로."""
    at = [[float(a), float(b)] for a, b in spot["at"]]
    r = spot.get("r")
    if r is not None:
        pts = [p for p in pts if any(math.hypot(p[0] - a[0], p[1] - a[1]) <= r for a in at)] or at
    for a, b in spot.get("add") or []:
        if [float(a), float(b)] not in pts:
            pts = pts + [[float(a), float(b)]]
    return pts


# 보스 구역 점 묶기(마을·구역 단위). 고정 반경으로 잘게 나누면 삼림에 배지가 15개나 생긴다.
# 그래서 BOSS_NEAR_M 로 이어지는 점을 한 마을로 묶고, 그 마을이 BOSS_WIDE_M
# 보다 넓을 때만(여러 마을이 이어진 것) BOSS_CLUSTER_M 로 다시 나눈다. 배지·이름표는 구역마다 main 무리 하나.
# 점 자체는 게임 스폰 좌표 그대로. 지명 자료(tarkov.dev 사이트 maps.json labels)는 쓸 수 있는지 확인 전이라 안 씀.
BOSS_NEAR_M = 100.0
BOSS_WIDE_M = 220.0
BOSS_CLUSTER_M = 60.0
# 광신도(사제·전사) — 보스 구역에서 빼고 따로 낸다(doc.cultists, 지도 '광신도' 층·두건 표식)
CULT_MOBS: set = {"sectantPriest", "sectantWarrior"}
# 언어 자료(maps_ko·ru)에 이름이 빠진 보스 — 영어 이름 → 그 언어 이름
BOSS_NAME_FALLBACK: dict = {"ko": {"Partisan": "파르티잔", "Goons": "군즈",
                                    # ko 자료가 영어 그대로인 보스. 카반·나이트·웨지는 게임 퀘스트 번역 표기
                                    "Kaban": "카반", "Knight": "나이트", "The Wedge": "웨지", "The Wedge (Labs)": "웨지 (연구소)",
                                    "Shadow of Tagilla": "타길라의 그림자", "Infected Tagilla": "감염된 타길라", "Kollontay": "콜론타이"},
                             "ru": {"Partisan": "Партизан", "Kollontay": "Коллонтай"}}
# tarkov.dev ko 자료가 영어 그대로인 지도 이름(보스·광신도 구역, BTR 정류장) → 한국어.
# 영어 표시 이름 기준(구역 코드 뜻이 아니라 게임이 보여 주는 이름). 게임 퀘스트 한국어 번역에 나오는 표기를 먼저 씀
# (기숙사·스캐브 요새·제재소·별장·부두·기상 관측소·서관·동관·막사·지휘 벙커·고샨·자동차 대리점·파인우드 호텔), 나머지는 뜻을 옮긴 우리 이름.
# OLI·IDEA 는 게임 한국어 번역도 영어 그대로라 넣지 않음. 한글이 이미 있는 이름·손으로 쓴 이름(label)은 건드리지 않는다.
PLACE_NAME_FALLBACK: dict = {"ko": {
    # 세관
    "Dorms": "기숙사", "New Gas Station": "새 주유소", "Stronghold": "스캐브 요새",
    # 삼림(보스·광신도 구역, BTR 정류장)
    "Lumber Mill": "제재소", "West of Lumber Mill": "제재소 서쪽", "Rundown Village": "폐허 마을",
    "USEC Checkpoint": "USEC 검문소", "Sawmill": "제재소", "Old Sawmill": "옛 제재소", "Scav Bunker": "스캐브 벙커",
    "Sunken village": "가라앉은 마을", "Train Depot": "기차 차량기지", "Junction": "철도 분기점", "EMERCOM Base": "EMERCOM 기지",
    # 해안선
    "Pier": "부두", "Greenhouses": "온실", "Weather Station": "기상 관측소", "West Wing": "서관", "East Wing": "동관",
    "Northeast of Sunken Village": "가라앉은 마을 북동쪽",
    # 등대
    "Island": "섬", "Chalet": "별장", "Rocks": "바위 지대", "Water Treatment Plant": "하수처리장",  # 게임 퀘스트 번역 표기(등대 하수처리장)
    # 리저브
    "K Buildings": "K 건물", "White Knight": "화이트 나이트", "Barracks": "막사", "Storage Bunker": "창고 벙커", "Command Bunker": "지휘 벙커",
    # 인터체인지
    "Center": "중앙", "Goshan": "고샨", "Tagilla": "타길라",
    # 시내(보스 구역, BTR 정류장)
    "Car Dealership": "자동차 대리점", "Rodina Cinema": "로디나 영화관", "Tram": "트램", "Pinewood Hotel": "파인우드 호텔",
    "Old Scav Checkpoint": "옛 스캐브 검문소", "Collapsed Crane": "무너진 크레인", "City Center": "도심",
    "Klimov Shopping Mall": "클리모프 쇼핑몰", "Ministry of the Interior Academy": "내무부 아카데미",
    # 공장·연구소·쇄빙선
    "Any scav spawn": "아무 스캐브 스폰 자리", "First Floor": "1층", "Second Floor": "2층", "Basement": "지하",
    "Parking Gate": "주차장 출입구", "Hangar Gate": "격납고 출입구", "Armory": "무기고", "GreenOffice": "초록 사무실",
    "Kitchen": "주방", "Front": "뱃머리", "Front2": "뱃머리", "Stern": "선미", "SternTop": "선미 위층", "EngineHide": "기관실",
    "RoomsFour": "선실(4층)", "RoomsThird": "선실(3층)", "RoomsThirdKitchen": "3층 주방",
}}


def _extent(g: list) -> float:
    return max((math.hypot(a[0] - b[0], a[1] - b[1]) for a in g for b in g), default=0.0)


def _village_groups(pts: list) -> list:
    """BOSS_NEAR_M 로 이어지는 점 = 한 마을. 마을 너비가 BOSS_WIDE_M 를 넘으면 BOSS_CLUSTER_M 로 다시 나눈다."""
    out = []
    for g in _cluster_pts(pts, BOSS_NEAR_M):
        out.extend(_cluster_pts(g, BOSS_CLUSTER_M) if _extent(g) > BOSS_WIDE_M else [g])
    return out

# tarkov.dev bosses[] 에 섞여 있지만 보스가 아닌 무리 — 보스 구역에 넣지 않는다.
# 'pmc' 로 시작하는 것(pmcBEAR·pmcUSEC·pmcBotBlackDiv)은 위에서 따로 뺀다.
#   레이더(PmcBot) · 센트리(Sentry, 해안선 정문 망루) · 터미널 세력(blackDivision·vsRF·vsRFSniper) · 감염자(infected*, 감염 타길라는 보스라 남김)
# 로그(ROGUE_MOBS)도 보스 구역에선 빼고, 대신 위험 구역 레이어에 저격수처럼 조준점 표식으로 낸다(rogue_spots).
ROGUE_MOBS: set = {"exUsec", "exUsecFree", "ExUsec"}
# 시즌 2 에서 지도 자료의 보스 목록에 같이 올라오는 것: UN 병사(untar*, PMC 에게 기본 중립) · 산타(gifter) · 새 보스의 호위(followerPovadyr*)
NON_BOSS_MOBS: set = {"PmcBot", "Sentry", "blackDivision", "vsRF", "vsRFSniper",
                      "infectedScreamer", "infectedAssault", "infectedPmc",
                      "untarPatrolman", "untarQRF", "untarSecurity", "untarSniper", "gifter",
                      "followerPovadyr", "followerPovadyrPhantom"} | ROGUE_MOBS
MOB_NAME_FALLBACK: dict = {"bossPovadyr": "Povodyr"}  # 번역표에 이름이 아직 없는 보스 코드 → 게임 공지의 이름
ROGUE_CLUSTER_M = 40.0  # 로그 스폰 점 묶기 — 무리마다 표식 하나(저격수 표식처럼 점 하나씩)


def rogue_spots(m: dict, loc_maps: dict, loc_en: Optional[dict] = None) -> list:
    """맵의 로그 스폰(bosses[] 의 exUsec 계열) → 위험 구역 레이어용 조준점 [{name, type:'rogue', p:[x,y,z], outline:[]}].
    좌표는 spawnLocations.positions, 없으면 같은 zoneName 의 스폰 점. 40m 안 점끼리 묶어 무리 중심 하나. 확률은 그 구역 최대값."""
    def ok(p):
        return isinstance(p, dict) and p.get("x") is not None and p.get("z") is not None
    by_zone: dict = {}
    for s in m.get("spawns") or []:
        if s.get("zoneName") and ok(s.get("position")):
            q = s["position"]
            by_zone.setdefault(s["zoneName"], []).append([float(q["x"]), float(q.get("y") or 0), float(q["z"])])
    zones: dict = {}
    for b in m.get("bosses") or []:
        if (b.get("mob") or "") not in ROGUE_MOBS:
            continue
        rname = _loc(loc_maps, b["mob"]) or _loc(loc_en, b["mob"]) or "Rogue"
        for sl in b.get("spawnLocations") or []:
            key = sl.get("spawnKey") or sl.get("name")
            if not key:
                continue
            pts = [[float(p["x"]), float(p.get("y") or 0), float(p["z"])] for p in sl.get("positions") or [] if ok(p)] or by_zone.get(key) or []
            if not pts:
                continue
            zname = _loc(loc_maps, sl.get("name")) or _loc(loc_en, sl.get("name")) or sl.get("name") or ""
            if re.search(r"\d", zname) and " " not in zname:
                zname = ""
            z = zones.setdefault(key, {"rname": rname, "zname": zname, "pts": pts, "chance": 0.0})
            z["chance"] = max(z["chance"], float(b.get("spawnChance") or 0) * float(sl.get("chance") or 1))
    out = []
    for z in zones.values():
        for grp in _cluster_pts([[p[0], p[2], p[1]] for p in z["pts"]], ROGUE_CLUSTER_M):
            cx = sum(p[0] for p in grp) / len(grp); cz = sum(p[1] for p in grp) / len(grp); cy = sum(p[2] for p in grp) / len(grp)
            name = " · ".join(x for x in (z["rname"], z["zname"]) if x) + f" {round(z['chance'] * 100)}%"
            out.append({"name": name, "type": "rogue", "p": [round(cx, 1), round(cy, 1), round(cz, 1)], "outline": []})
    return out

# 원본(tarkov.dev)에 좌표도, 같은 이름의 스폰 점도 없어 통째로 빠지는 보스 구역.
# 같은 맵의 열쇠 문·탈출구 위치로 '대략의 자리'만 잡는다 — 점 1~2개라 지도는 윤곽 없이 배지만 그린다(구역 넓이는 모름).
#   세관 ZoneDormitory = 기숙사 방 열쇠 문 22개의 건물별 중심(2층 기숙사 x225~234·z134~160 / 3층 기숙사 x173~195·z149~184)
#   세관 ZoneGasStation = 'Gas station office/storage room key' 문 2개(새 주유소)
#   해안선 ZonePort(산차르) = 'Pier Boat' 탈출구
# 기준점을 못 찾은 구역(해안선 ZoneGateTowerRight·ZoneForestSpawn, 터미널·쇄빙선 내부 코드)은 그대로 생략.
BOSS_ANCHORS: dict = {
    "customs": {"ZoneDormitory": [(229.8, 145.3), (180.6, 167.1)], "ZoneGasStation": [(415.6, 37.1)]},
    # 부두 = 'Pier Boat' 탈출구(배, 물 위) → 퀘스트 '강 부두의 의료 컨테이너 표시' 자리(뭍, 77m 안쪽). 산차르 무리의 의료 컨테이너가 있는 곳
    "shoreline": {"ZonePort": [(-305.4, 492.2)]},
}

# 구역 이름과 원본(tarkov.dev) 점이 어긋나는 구역 바로잡기.
# 원본은 구역 이름 하나에 다른 장소의 점까지 섞여 있다(삼림 '제재소' 12점 중 제재소는 1점 — 나머지는 USEC 캠프·산 밑 벙커,
# 해안선 '기상 관측소' 10점은 전부 관측소가 아님, 인터체인지 '중앙'은 몰 밖 주차장). 점 개수로는 진짜 자리를 고를 수 없어서
# 그 장소의 게임 자료 기준점(퀘스트 구역·열쇠 문·탈출구 좌표)을 두고 반경 r 안의 점만 쓴다. 안에 점이 없으면 기준점에 배지만.
#   at  = 기준점(첫 번째가 배지 자리 기준) · r = 그 구역으로 치는 반경(m, 없으면 점은 안 거르고 배지 자리만 정함) · add = 원본에 없어 보태는 자리
# 근거는 전부 게임 자료 좌표 — 위키 문장은 쓰지 않는다. 게임 안 확인 전인 것은 '?'.
BOSS_SPOTS: dict = {
    "customs": {
        # 스캐브 기지 = 퀘스트 '세관 스캐브 기지'(요새). 원본 5점은 그 서쪽 80~160m('레샬라 간이 숙소' 열쇠 문 둘레) → 요새까지 한 구역으로
        "ZoneScavBase": {"r": 170, "at": [(202.7, -126.8)], "add": [(202.7, -126.8)]},
    },
    "woods": {
        # 제재소 = 퀘스트 '제재소 가운데 오두막'. 원본 12점 중 여기만 제재소(USEC 임시 캠프 4 · 산 밑 벙커 4 · 저격 바위 쪽 3 은 뺌)
        "ZoneWoodCutter": {"r": 120, "at": [(-6.2, -75.5)]},
        # 폐허 마을 = 퀘스트 '두 번째 의식 장소'(북쪽 마을). 동쪽 창고 차고 17점은 그대로 두되(?) 배지는 마을에
        "ZoneBrokenVill": {"at": [(-88.7, -717.6)]},
    },
    "shoreline": {
        # 별장 = 퀘스트 '별장 옆 의료 컨테이너'. 600m 떨어진 2점(밀수꾼 기지 쪽)은 뺌
        "ZoneGreenHouses": {"r": 120, "at": [(98.1, 97.0)]},
        # 기상 관측소 = 퀘스트 '두 번째 신호 발신지'. 원본 10점(동쪽 마을 끝 8 · 서쪽 저지대 2)은 관측소에서 170m~1km → 전부 뺌
        "ZoneMeteoStation": {"r": 120, "at": [(-483.8, 248.8)]},
    },
    "reserve": {
        # 철도 창고 = 퀘스트 '기차 차고'·장갑 열차. 돔 2점·스캐브 랜드 탈출구 1점·북서쪽 1점은 뺌
        "ZoneRailStrorage": {"r": 130, "at": [(130.4, -139.4)]},
        # 막사: 원본 2점은 막사가 아님 — K 건물 쪽 1점(퀘스트 '글루하의 작업장' 25m)은 두고 동쪽 1점은 뺌.
        # 막사 자리는 퀘스트 '동쪽 막사(블랙 폰)'·'사관학교 건물(블랙 비숍)' 좌표로 보탬(?)
        "ZoneBarrack": {"r": 40, "at": [(45.5, -117.5)], "add": [(-167.4, 31.4), (-144.2, 6.2)]},
    },
    "interchange": {
        # 몰 중앙 = Kiba Arms 문. 원본 2점은 몰 밖 주차장(지면 높이 y21, 몰 1층은 y27)
        "ZoneCenterBot": {"r": 80, "at": [(-9.4, -33.7)]},
        # IDEA = 퀘스트 'IDEA 9번 계산대'. 원본 10점 중 몰 서쪽 바깥(y21) 9점은 뺌
        "ZoneIDEA": {"r": 100, "at": [(25.3, -242.5)]},
    },
}

# 원본 bosses[].spawnLocations 에 아예 없는 스폰 장소. 근거 = 게임 안 확인 — 위키 문장은 근거로 쓰지 않음.
#   등대 군즈(Knight): 북쪽 정수장에서도 나온다. tarkov.dev 는 별장(Zone_Chalet)만 갖고 있어
#   정수장 쪽 보스 범주 스폰 구역 셋(tarkov.dev spawns 의 zoneName)의 점으로 채운다(확률은 같은 보스의 맵 확률).
# (맵, 보스 mob, 표시 이름, 스폰 zoneName 들)
BOSS_EXTRA: list = [
    ("lighthouse", "bossKnight", "Water Treatment Plant", ["Zone_TreatmentBeach", "Zone_TreatmentContainers", "Zone_TreatmentRocks"]),
]


def _cluster_pts(pts: list, th: float) -> list:
    """점들을 '거리 th 이내로 이어지면 같은 무리'(단일 연결)로 나눈다. 무리 순서·무리 안 점 순서는 입력 순서를 따른다."""
    n = len(pts)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]) <= th:
                parent[find(j)] = find(i)
    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(pts[i])
    return sorted(groups.values(), key=lambda g: pts.index(g[0]))


# 루팅 상자 종류 → 묶음 한 글자(지도 '루팅 상자' 층의 묶음 필터).
#   w 무기·탄 · t 기술·공구 · m 의료 · v 금고·현금 · j 재킷 · s 캐리어 · f 서랍 · c 은닉처 · b 가방·상자 · d 시체. 모르는 종류는 b.
# 바닥 아이템(lootLoose)은 뿌리가 SPT 서버 자료라 지도에 내지 않는다.
LOOT_GROUPS: dict = {
    "weapon-box": "w", "grenade-box": "w", "wooden-ammo-box": "w",
    "toolbox": "t", "technical-supply-crate": "t", "pc-block": "t",
    "medbag": "m", "medcase": "m", "medical-supply-crate": "m",
    "safe": "v", "cash-register": "v", "bank-safe": "v", "bank-cash-register": "v",
    "jacket": "j", "plastic-suitcase": "s", "drawer": "f",
    "buried-barrel-cache": "c", "ground-cache": "c", "shturmans-stash": "c",
    "duffle-bag": "b", "wooden-crate": "b", "ration-supply-crate": "b",
    "dead-scav": "d", "pmc-body": "d", "civilian-body": "d", "scav-body": "d", "lab-technician-body": "d",
}


_CONTAINERS_FILL: Optional[dict] = None


def _containers_fill() -> dict:
    """{맵: [{p: [x, y, z], k: 상자 종류}]} — 받은 상자 자료에 빠진 상자. 파일이 없거나 깨졌으면 빈 표."""
    global _CONTAINERS_FILL
    if _CONTAINERS_FILL is None:
        try:
            doc = json.loads((Path(__file__).resolve().parent / "data" / "containers_fill.json").read_text(encoding="utf-8"))
            maps = doc.get("maps") if isinstance(doc, dict) else None
            _CONTAINERS_FILL = maps if isinstance(maps, dict) else {}
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 보충 상자 자료 로드 실패: {e}")
            _CONTAINERS_FILL = {}
    return _CONTAINERS_FILL


def loot_group(kind: Optional[str]) -> str:
    return LOOT_GROUPS.get(kind or "", "b")


SPAWN_GROUP_M = 60.0  # 플레이어 스폰 지점을 이 거리 안에서 이어지는 것끼리 한 무리로(루팅 계획을 붙이는 단위)


def spawn_groups(m: dict) -> list:
    """플레이어 스폰 지점(PMC·스캐브) → 무리 목록 [{id, c: [x, z], n, p, s}]. id = 무리 중심을 10m 로 반올림한 값(자료가 조금 바뀌어도 유지)."""
    pts, side = [], {}
    for s in m.get("spawns") or []:
        p = s.get("position")
        if "player" not in (s.get("categories") or []) or not isinstance(p, dict) or p.get("x") is None or p.get("z") is None:
            continue
        q = (round(float(p["x"]), 1), round(float(p["z"]), 1))
        sides = [str(x).lower() for x in (s.get("sides") or [])]
        side[q] = "s" if sides == ["scav"] else "p" if sides == ["pmc"] else "a"
        pts.append(q)
    # 무리 = '첫 점에서 SPAWN_GROUP_M 안'(대표점 방식). 이어지는 점끼리 묶으면(단일 연결) 세관은 46점·수백 m 짜리 한 덩어리가 됐다
    groups: list = []
    for q in sorted(set(pts)):
        g = next((g for g in groups if math.hypot(g[0][0] - q[0], g[0][1] - q[1]) <= SPAWN_GROUP_M), None)
        if g is None:
            groups.append([q])
        else:
            g.append(q)
    out = []
    for grp in groups:
        cx = sum(p[0] for p in grp) / len(grp)
        cz = sum(p[1] for p in grp) / len(grp)
        out.append({"id": f"{round(cx / 10) * 10}_{round(cz / 10) * 10}", "c": [round(cx, 1), round(cz, 1)], "n": len(grp),
                    "p": sum(side[p] in ("p", "a") for p in grp), "s": sum(side[p] in ("s", "a") for p in grp)})
    return out


_MONEY_CUR = {"₽": "RUB", "€": "EUR", "$": "USD"}


def _extract_give(e: dict, lang: str) -> Optional[dict]:
    """지도 자료에 적힌 '이 탈출구에서 내는 것' → {"pay": {cur, amount}} 또는 {"need": {name, n}}. 없으면 None.
    물건 이름을 못 찾으면 붙이지 않는다(번호만 보여 주지 않는다)."""
    ti = e.get("transferItem")
    iid = extract_conditions._item_id(ti)
    n = (ti or {}).get("count")
    if not iid or not isinstance(n, (int, float)) or n <= 0:
        return None
    money = extract_conditions.MONEY_IDS.get(iid)
    if money:
        return {"pay": {"cur": _MONEY_CUR[money], "amount": int(n)}}
    try:
        it = ((_doc("regular/items") or {}).get("items") or {}).get(iid) or {}
        loc = _doc(f"regular/items_{lang}") or {}
        loc_en = loc if lang == "en" else (_doc("regular/items_en") or {})
        name = _loc(loc, it.get("name")) or _loc(loc_en, it.get("name"))
    except Exception as ex:  # noqa: BLE001
        log.warning(f"[radar] 탈출구 필요 물건 이름 로드 실패: {ex}")
        name = None
    if not name or name == it.get("name"):
        return None
    return {"need": {"name": name, "n": int(n)}}


def compact_map_features(m: dict, loc_maps: dict, loc_en: Optional[dict] = None, lang: str = "") -> dict:
    """맵 문서 하나 → 전체 지도(2단계)가 그릴 좌표만 추린 작은 문서.
    SVG 지도(CC BY-NC-SA·치트 금지 조항)는 쓰지 않고 tarkov.dev API 좌표(데이터 라이선스 명시 없음)로만 그린다.
    점이 많은 것(상자·스폰)은 [x, y, z(, 종류)] 배열로 줄여 보낸다."""
    def pt(p):
        return [round(float(p["x"]), 1), round(float(p.get("y") or 0), 1), round(float(p["z"]), 1)]

    def ok(p):
        return isinstance(p, dict) and p.get("x") is not None and p.get("z") is not None

    def outline(o):
        return [[round(float(q["x"]), 1), round(float(q["z"]), 1)] for q in (o or []) if ok(q)]

    xs: list[float] = []
    zs: list[float] = []

    def note(p):
        xs.append(p[0]); zs.append(p[2]); return p

    sw_pos = {w.get("id"): note(pt(w["position"])) for w in m.get("switches") or [] if ok(w.get("position")) and w.get("id")}
    extracts = []
    slug = m.get("normalizedName") or ""
    seen_ex: dict[str, dict] = {}
    seen_cond: dict[str, bool] = {}
    for e in m.get("extracts") or []:
        if not ok(e.get("position")):
            continue
        keep, wfac, wkey = extract_current.lookup(slug, _loc(loc_en, e.get("name"), None)) if loc_en else (True, None, "")
        if not keep:
            continue  # 개편 때 없어진 탈출구
        if wkey and wkey in seen_ex:
            # PMC/스캐브 중복 — 이름은 사이트와 같은 줄(첫 줄, 첫 줄에 조건이 없고 이 줄에 있으면 이 줄 — map_features 와 같음)
            prev = seen_ex[wkey]
            if not prev.get("rules"):  # 요금·필요 물건은 어느 줄에 적혀 있든 붙인다
                give = _extract_give(e, lang)
                if give:
                    prev["rules"] = give
            if not seen_cond.get(wkey) and extract_conditions.conditions(slug, e)[0]:
                prev["name"] = _disp_name(loc_maps, loc_en, e.get("name"), lang)
                seen_cond[wkey] = True
            continue
        ex_item = {"name": _disp_name(loc_maps, loc_en, e.get("name"), lang), "en": _loc(loc_en or {}, e.get("name"), e.get("name")),
                   "p": note(pt(e["position"])),
                   "faction": wfac or e.get("faction") or "shared",
                   "switch": "lever" in extract_conditions.conditions(m.get("normalizedName") or "", e)[0],
                   "outline": outline(e.get("outline"))}
        # 레버·전원 탈출구: 눌러야 하는 스위치 좌표를 순서대로 붙인다(지도에서 탈출구를 누르면 강조)
        steps = [{"id": sid, "kind": kind, "p": sw_pos[sid]} for sid, kind in extract_conditions.switches_for(slug, e.get("name") or "") if sid in sw_pos]
        if steps:
            ex_item["sw"] = steps
        give = _extract_give(e, lang)
        if give:
            ex_item["rules"] = give
        extracts.append(ex_item)
        if wkey:
            seen_ex[wkey] = ex_item
            seen_cond[wkey] = bool(extract_conditions.conditions(slug, e)[0])
    transits = []
    for t in m.get("transits") or []:
        if not ok(t.get("position")):
            continue
        tr_item = {"name": _transit_name(loc_maps, t, "transit"), "p": note(pt(t["position"])),
                   "outline": outline(t.get("outline"))}
        # 게임 자료에 조건 키가 있는 환승(해안선 '터미널로'·'미궁?으로', 공장·시내 '연구소로', 등대 '쇄빙선으로')은
        # 늘 열린 게 아니다 — 조건 문구는 4개 언어 자료 모두에 없어 뜻을 모르므로 '조건 있음' 표시만(문구를 짓지 않는다)
        if t.get("conditions"):
            tr_item["cond"] = 1
        transits.append(tr_item)
    hazards = []
    _bslug = EVENT_MAPS.get(m.get("normalizedName"), m.get("normalizedName"))
    _bmaps = hazard_border_doc().get("maps") or {}
    # 변형 맵(그라운드 제로 21+)은 표에 따로 없으면 본 맵 표로 — 그라운드 제로는 21+ 자료를 쓰므로(HAZARDS_SAME_AS) 그러지 않으면
    # 맵 밖 저격 구역이 통째로 빠진다
    border_of = _bmaps.get(_bslug) or _bmaps.get(MAP_BASE.get(_bslug) or "") or {}
    moved = _user_moved_hazards(EVENT_MAPS.get(m.get("normalizedName"), m.get("normalizedName")))
    for h in m.get("hazards") or []:
        ol = outline(h.get("outline"))
        if not ol and not ok(h.get("position")):
            continue
        item = {"name": _loc(loc_maps, h.get("name"), h.get("hazardType") or "hazard"),
                "type": h.get("hazardType") or "", "p": note(pt(h["position"])) if ok(h.get("position")) else None,
                "outline": ol}
        # 맵 밖으로 나가면 저격을 맞는 곳(삼림 왼쪽·기찻길 등)은 위험 구역 표시로, 게임 안 저격수 스캐브 스폰은 저격수로 낸다.
        # tarkov.dev 의 sniper 구역은 이름이 다 Marksman 이라 data/hazard_border.json(사람들이 다닌 좌표로 가른 표)으로 맵 밖을 가린다.
        # 고침 기록 키는 원래 종류(sniper)로 계속 붙게 ktype 을 남긴다.
        if item["type"] == "sniper" and item["p"]:
            if (border_of.get(f"{round(item['p'][0])},{round(item['p'][2])}") or {}).get("border"):
                item.update({"type": "border", "ktype": "sniper"})  # 이름은 map_features 가 언어별로(BORDER_NAME)
            elif f"sniper:{round(item['p'][0])},{round(item['p'][2])}" not in moved:
                # 저격수 아이콘은 실제 스캐브가 있어 잡을 수 있는 자리에만 쓴다.
                # 맵 안 저격 구역은 아이콘도 영역도 없이 뺀다 — 저격수 아이콘은 아래 스폰 자료에서만.
                # 고침 기록에서 자리를 옮긴 것은 저격수 자리로 쓴 것이라 남긴다.
                continue
        hazards.append(item)
    # 게임 장면의 개별 지뢰(MineDirectional) 중 앱 지뢰 표시 밖인 것 — 손 자료
    for hh in HAND_HAZARDS.get(m.get("normalizedName") or "", ()):
        hazards.append({"name": _hazard_kind_name(hh["type"], lang, hazards), "type": hh["type"], "p": note(list(hh["p"])),
                        "outline": [list(q) for q in hh["outline"]]})
    # 저격 스캐브 자리: tarkov.dev 위험 구역(hazardType=sniper)은 맵 가장자리 저격 구역 위주라, 스폰 목록에만 있는
    # 저격 스캐브 자리(zoneName 에 'Snipe' — 해안선 요양원 북쪽 ZoneBunkeSniper 등, categories 에 sniper 가 빠진 경우가 많다)가
    # 지도에 아예 안 나온다. 같은 '저격수' 표시로 합친다.
    # 서로 25m 안의 점·기존 저격 구역에서 25m 안의 점은 하나로(같은 자리 겹침 방지).
    snipe_name = _loc(loc_maps, "ScavRole/Marksman") or _loc(loc_en, "ScavRole/Marksman") or "Sniper"
    snipe_pts: list = []  # 저격 구역(border)은 아이콘이 아니므로 스폰끼리만 25m 겹침을 합친다
    for s in m.get("spawns") or []:
        if not ok(s.get("position")):
            continue
        cats = [str(c).lower() for c in (s.get("categories") or [])]
        if "sniper" not in cats and "snipe" not in (s.get("zoneName") or "").lower():
            continue
        q = pt(s["position"])
        if any(math.hypot(q[0] - o[0], q[2] - o[2]) <= 25 for o in snipe_pts):
            continue
        snipe_pts.append(q)
        hazards.append({"name": snipe_name, "type": "sniper", "p": note(q), "outline": []})
    for h in rogue_spots(m, loc_maps, loc_en):  # 로그 = 저격수처럼 조준점(보스 구역에선 뺌)
        h["p"] = note(h["p"])
        hazards.append(h)
    locks = [{"p": note(pt(lk["position"])), "type": lk.get("lockType") or "door", "key": lk.get("key") or None}  # key = 여는 열쇠 아이템 id(시세 조회한 열쇠 강조용)
             for lk in m.get("locks") or [] if ok(lk.get("position"))]
    containers = [note(pt(c["position"])) for c in m.get("lootContainers") or [] if ok(c.get("position"))]
    ctn = (_doc("regular/maps") or {}).get("lootContainers") or {}  # 상자 id → 종류 이름
    loot = []  # [x, y, z, 묶음, 종류] — 종류는 지도 아이콘과 이름표에 쓴다
    for c in m.get("lootContainers") or []:
        if ok(c.get("position")):
            kind = (ctn.get(c.get("lootContainer")) or {}).get("normalizedName") or ""
            loot.append([*pt(c["position"]), loot_group(kind), kind])
    # 받은 상자 자료에 구역째 빠진 상자를 채운다(data/containers_fill.json). 받은 상자와 3m 안에 겹치면 받은 것을 쓴다
    got = list(loot)  # 겹침은 받은 상자하고만 본다(보충 표 안의 줄끼리는 서로 거르지 않는다)
    for c in _containers_fill().get(slug) or []:
        p = c.get("p") if isinstance(c, dict) else None
        if not (isinstance(p, list) and len(p) == 3):
            continue
        try:
            q = [round(float(v), 1) for v in p]
        except (TypeError, ValueError):
            continue
        if any(abs(o[1] - q[1]) <= 3 and math.hypot(o[0] - q[0], o[2] - q[2]) <= 3 for o in got):
            continue
        kind = str(c.get("k") or "")
        containers.append(note(q))
        loot.append([*q, loot_group(kind), kind])
    spawns = []
    for s in m.get("spawns") or []:
        if not ok(s.get("position")):
            continue
        cats = [str(c).lower() for c in (s.get("categories") or [])]
        sides = [str(c).lower() for c in (s.get("sides") or [])]
        code = "b" if "boss" in cats else "n" if "sniper" in cats else "p" if "pmc" in sides else "s" if "scav" in sides else "o"
        spawns.append(note(pt(s["position"])) + [code])
    weapons = [note(pt(w["position"])) for w in m.get("stationaryWeapons") or [] if ok(w.get("position"))]
    # 맵 전체 스위치를 '스위치' 층으로(미니맵도 같은 층 설정). 이름 = tarkov.dev 이름(한국어 자료도 영어 원문)
    # ex = 이 스위치로 여는 탈출구(extracts 안 번호, extract_conditions.SWITCHES 짝) — 누르면 그 탈출구 순서 강조를 같이 띄운다
    ex_of: dict[str, int] = {}
    for xi, x in enumerate(extracts):
        for w in x.get("sw") or []:
            ex_of.setdefault(w["id"], xi)
    sw_name = {w.get("id"): (_loc(loc_maps, w.get("name")) or _loc(loc_en or {}, w.get("name")) or "") for w in m.get("switches") or [] if w.get("id")}
    switches = []
    for i, p in sw_pos.items():
        row = {"id": i, "p": p, "name": sw_name.get(i) or ""}
        if i in ex_of:
            row["ex"] = ex_of[i]
        switches.append(row)
    # BTR 정류장(삼림·시내). 게임 자료(BTR 조종수 대화
    # Trading/Dialog/PlayerTaxi/…/pN/Name)는 ru·zh 가 그 언어('КПП USEC'·'USEC检查站')라 이름은 그 언어 자료 그대로 쓰고,
    # 예상 이름표(btr_model, 영어)도 같은 번역으로 바꿔(_btr_model_loc) 두 이름표가 한 언어로 맞게 한다.
    # 한국어 자료는 정류장이 영어 그대로라 한국어 화면은 영어.
    btr = [{"name": _loc(loc_maps, b.get("name")) or _loc(loc_en or {}, b.get("name")) or "BTR", "p": note(pt(b))} for b in m.get("btrStops") or [] if ok(b)]
    # 지도 그림(tarkov.dev SVG, CC BY-NC-SA 4.0) — 좌표 변환값은 data/td_maps.json(scripts/td_maps.py). bounds 는 좌표만의 경계(그림 경계는 img.bounds, '전체' 보기가 합친다)
    img = map_image_meta(slug)
    bounds = {"minx": min(xs), "maxx": max(xs), "minz": min(zs), "maxz": max(zs)} if xs else None
    return {"slug": m.get("normalizedName"), "name": _loc(loc_maps, m.get("name"), m.get("normalizedName")),
            "rot": m.get("coordinateToCardinalRotation"), "bounds": bounds, "img": img,
            "extracts": extracts, "transits": transits, "hazards": hazards, "locks": locks,
            "containers": containers, "loot": loot, "spawn_groups": spawn_groups(m), "raid_min": m.get("raidDuration"), "spawns": spawns, "weapons": weapons, "switches": switches, "btr": btr, "btr_model": _btr_model_loc(btr_model_for(slug), m, loc_maps, loc_en),
            "bosses": boss_zones(m, loc_maps, loc_en), "cultists": boss_zones(m, loc_maps, loc_en, cult=True)}


_TD_MAPS: Optional[dict] = None
_MAPIMG_TTL = 7 * 24 * 3600


def map_image_meta(slug: str) -> Optional[dict]:
    """맵의 지도 그림 메타 {url, rot, bounds, transform} — 그림 자체는 /radar/mapimg 가 사이드카 캐시로 준다."""
    global _TD_MAPS
    if _TD_MAPS is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _TD_MAPS = (json.loads((base / "data" / "td_maps.json").read_text(encoding="utf-8")).get("maps") or {})
        except Exception:  # noqa: BLE001
            _TD_MAPS = {}
    x = _TD_MAPS.get(_IMG_ALIAS.get(slug, slug))
    if not x:
        return None
    author = x.get("author") or "tarkov.dev"
    credit = "tarkov.dev (CC BY-NC-SA 4.0)" if author.lower() == "tarkov.dev" else f"{author} · tarkov.dev (CC BY-NC-SA 4.0)"
    # 그림을 까는 사각형: SVG 맵은 svgBounds 가 있으면 그것(tarkov.dev src/pages/map/index.jsx 와 같음).
    # 리저브는 svgBounds([[289,-274],[-303,272]])가 bounds 와 달라 bounds 로 깔면 그림이 남북으로 19~28m 밀린다.
    # 타일 맵은 bounds 그대로(_tile_plan 도 bounds 로 자른다).
    img_bounds = (x.get("svgBounds") if x.get("svg") else None) or x["bounds"]
    return {"url": f"/radar/mapimg?map={slug}&v={MAP_IMG_REV}", "rot": x.get("rot") or 0, "bounds": img_bounds, "transform": x["transform"],
            "credit": credit, "base": x.get("base"),
            "layers": [{k: v for k, v in l.items() if k != "tiles"} for l in x.get("layers") or []]}


# ── 타일 지도: SVG 가 없는 맵(연구소·미궁·쇄빙선)은 tarkov.dev 사이트가 Leaflet 타일 PNG 로 그린다.
# 좌표는 SVG 맵과 같은 식(CRS.Simple + transform, 확대 z 에서 화면 px = 투영 px × 2^z, 타일 하나 = tileSize px).
# 사이드카가 bounds 를 투영한 사각형만큼 타일을 받아 PNG 한 장으로 이어 붙여 캐시한다 → 프런트는 SVG 와 똑같이 그 사각형에 깐다.
_TILE_TARGET_PX = 2400  # 이어 붙인 그림의 긴 변 목표(px) — 이 근처가 되는 확대 단계를 고른다
_TILE_WORKERS = 6


def _tile_plan(x: dict) -> dict:
    """bounds 투영 사각형 → (확대 z, 타일 범위, 잘라낼 상자). 프런트 imageMatrix 와 같은 투영식."""
    t0, t1, t2, t3 = x["transform"]
    a = math.radians(x.get("rot") or 0)
    ca, sa = math.cos(a), math.sin(a)

    def proj(gx, gz):
        return t0 * (gx * ca - gz * sa) + t1, -t2 * (gx * sa + gz * ca) + t3
    (ax, ay), (bx, by) = proj(*x["bounds"][0]), proj(*x["bounds"][1])
    pxmin, pxmax, pymin, pymax = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    span = max(pxmax - pxmin, pymax - pymin)
    zmin, zmax = int(x.get("minZoom") or 0), int(x.get("maxZoom") or 5)
    z = max(zmin, min(zmax, round(math.log2(_TILE_TARGET_PX / span)) if span > 0 else zmax))  # 목표에 가장 가까운 단계(올림이면 3500px+로 무거워짐)
    s, ts = 2 ** z, int(x.get("tileSize") or 256)
    X0, X1 = math.floor(pxmin * s / ts), math.floor((pxmax * s - 1e-6) / ts)
    Y0, Y1 = math.floor(pymin * s / ts), math.floor((pymax * s - 1e-6) / ts)
    crop = (round(pxmin * s - X0 * ts), round(pymin * s - Y0 * ts), round(pxmax * s - X0 * ts), round(pymax * s - Y0 * ts))
    return {"z": z, "ts": ts, "X": (X0, X1), "Y": (Y0, Y1), "crop": crop}


def map_tile_png(slug: str, layer: Optional[str] = None) -> Optional[Path]:
    """타일 맵 그림 PNG(층마다 따로, 7일 캐시). layer = td_maps.json layers[].g(L0…) — 없으면 바탕 층. 타일 맵이 아니면 None."""
    map_image_meta(slug)  # _TD_MAPS 적재
    x = (_TD_MAPS or {}).get(_IMG_ALIAS.get(slug, slug))
    if not x or not x.get("tiles"):
        return None
    lay = next((l for l in x.get("layers") or [] if l.get("g") == layer and l.get("tiles")), None) if layer else None
    tpath = lay["tiles"] if lay else x["tiles"]
    from quest_tracker import _state_dir
    d = _state_dir() / "mapimg"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{_IMG_ALIAS.get(slug, slug)}{'-' + lay['g'] if lay else ''}.png"
    if f.exists() and f.stat().st_size > 1000 and time.time() - f.stat().st_mtime < _MAPIMG_TTL:
        return f
    try:
        import io
        from concurrent.futures import ThreadPoolExecutor

        import requests
        from PIL import Image
        p = _tile_plan(x)
        ts, z = p["ts"], p["z"]
        (X0, X1), (Y0, Y1) = p["X"], p["Y"]
        canvas = Image.new("RGBA", ((X1 - X0 + 1) * ts, (Y1 - Y0 + 1) * ts), (0, 0, 0, 0))
        sess = requests.Session()
        sess.headers["User-Agent"] = "tarkov-price-overlay radar"

        def fetch(xy):
            tx, ty = xy
            try:
                r = sess.get(tpath.replace("{z}", str(z)).replace("{x}", str(tx)).replace("{y}", str(ty)), timeout=30)
                if r.status_code != 200 or not r.content.startswith(b"\x89PNG"):
                    # 바깥 타일은 없다(404 — 투명으로 둔다). 서버 오류·너무 잦음은 '잠깐 실패'로 센다
                    return xy, None, r.status_code >= 500 or r.status_code == 429
                return xy, Image.open(io.BytesIO(r.content)).convert("RGBA"), False
            except Exception:  # noqa: BLE001
                return xy, None, True
        got = flaky = 0
        with ThreadPoolExecutor(_TILE_WORKERS) as ex:
            for (tx, ty), im, bad in ex.map(fetch, [(tx, ty) for tx in range(X0, X1 + 1) for ty in range(Y0, Y1 + 1)]):
                flaky += bad
                if im is not None:
                    canvas.paste(im.resize((ts, ts)) if im.size != (ts, ts) else im, ((tx - X0) * ts, (ty - Y0) * ts))
                    got += 1
        if not got:
            raise ValueError("no tiles")
        # ① 바로 f 에 쓰면 쓰는 중에 다른 요청이 잘린 PNG 를 받아 간다 → 옆 파일에 쓰고 바꿔치기
        # ② 잠깐 실패한 타일이 있으면 구멍 난 그림이 7일 굳는다 → 그때는 10분 뒤 다시 받게 파일 시각을 당겨 둔다
        tmp = f.with_name(f.name + ".part")
        canvas.crop(p["crop"]).save(tmp, "PNG", optimize=True)
        os.replace(tmp, f)
        if flaky:
            t = time.time() - _MAPIMG_TTL + 600
            os.utime(f, (t, t))
        log.info(f"[radar] 타일 지도 {f.name}: z{z} 타일 {got}개" + (f" · 잠깐 실패 {flaky}개(10분 뒤 다시)" if flaky else ""))
        return f
    except Exception as e:  # noqa: BLE001 — 옛 캐시라도 있으면 그걸로
        log.warning(f"[radar] 타일 지도 실패 {slug}/{layer}: {e}")
        return f if f.exists() and f.stat().st_size > 1000 else None


def map_image_bytes(slug: str, layer: Optional[str] = None) -> Optional[tuple]:
    """지도 그림 (바이트, MIME). SVG 맵은 층 처리한 SVG, 타일 맵은 이어 붙인 PNG."""
    meta = map_image_meta(slug)
    if meta is None:
        return None
    x = (_TD_MAPS or {}).get(_IMG_ALIAS.get(slug, slug)) or {}
    if x.get("tiles"):
        allowed = {l["g"] for l in meta["layers"]}
        f = map_tile_png(slug, layer if layer in allowed else None)
        return (f.read_bytes(), "image/png") if f else None
    data = map_image_svg(slug, layer)
    return (data, "image/svg+xml") if data else None


_SVG_G_RE = re.compile(r"<g\b[^>]*\bid=\"([^\"]+)\"")


# tarkov.dev 그림에는 지뢰·저격 구역이 class="danger" 로
# 따로 그려져 있어(삼림 Minefield·해안선 Mines·인터체인지 Danger·세관 Sniper …) 우리 위험 구역 표시와 이중으로 겹치고, 칩을 꺼도 남는다.
# 그림 쪽 표시는 숨기고 위험 구역은 우리 표시(합친 영역·가장자리 띠, 칩으로 켜고 끔) 하나로만 그린다.
SVG_HIDE_CSS = ".danger, .danger_small { display: none !important }"
MAP_IMG_REV = 2  # 그림 처리 방식이 바뀌면 올린다 — 앱 웹뷰가 하루 동안 옛 그림을 붙잡지 않게 주소에 붙임


def style_svg_layers(svg: bytes, base: Optional[str], layer: Optional[str]) -> bytes:
    """SVG 에 <style> 을 넣어 층 그룹을 켜고 끈다(tarkov.dev 사이트와 같은 규칙).
    layer 없음: 바탕(base)과 data-keep-with-group=base 그룹만 · layer 있음: 바탕은 흐리게(0.35) + 그 층 그룹.
    base 를 모르면(그룹 id 없음) 원본 그대로."""
    if b"<svg" not in svg[:4000]:
        return svg
    if not base:
        i = svg.find(b">", svg.find(b"<svg"))
        return svg if i < 0 else svg[: i + 1] + f"<style>{SVG_HIDE_CSS}</style>".encode("utf-8") + svg[i + 1:]
    css = SVG_HIDE_CSS + f' svg > g {{ display: none }} svg > g#{base}, svg > g[data-keep-with-group="{base}"] {{ display: inline }}'
    if layer and layer != base:
        css += f' svg > g#{base}, svg > g[data-keep-with-group="{base}"] {{ opacity: 0.35 }} svg > g#{layer} {{ display: inline; opacity: 1 }}'
    i = svg.find(b">", svg.find(b"<svg"))
    if i < 0:
        return svg
    return svg[: i + 1] + f"<style>{css}</style>".encode("utf-8") + svg[i + 1:]


def map_image_svg(slug: str, layer: Optional[str] = None) -> Optional[bytes]:
    """층 처리를 끝낸 SVG 바이트. layer 는 maps.json 의 svgLayer(그룹 id)만 받는다(아무 문자열이나 CSS 에 넣지 않게)."""
    f = map_image_file(slug)
    meta = map_image_meta(slug)
    if f is None or meta is None:
        return None
    allowed = {l["g"] for l in meta["layers"]}
    lay = layer if layer in allowed else None
    return style_svg_layers(f.read_bytes(), meta.get("base"), lay)


# 같은 그림을 쓰는 맵 변형(tarkov.dev 사이트는 대표 slug 하나만 가진다)
_IMG_ALIAS = MAP_BASE


def map_image_file(slug: str) -> Optional[Path]:
    """지도 그림 SVG 파일(7일 캐시, %LOCALAPPDATA%\\TarkovPriceOverlay\\mapimg). 못 받으면 None."""
    meta = map_image_meta(slug)
    if not meta:
        return None
    from quest_tracker import _state_dir
    d = _state_dir() / "mapimg"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{slug}.svg"
    if f.exists() and f.stat().st_size > 1000 and time.time() - f.stat().st_mtime < _MAPIMG_TTL:
        return f
    try:
        import requests
        r = requests.get(_TD_MAPS[_IMG_ALIAS.get(slug, slug)]["svg"], timeout=60, headers={"User-Agent": "tarkov-price-overlay radar"})
        r.raise_for_status()
        if b"<svg" not in r.content[:4000]:
            raise ValueError("not svg")
        atomic_write_bytes(f, r.content)
        return f
    except Exception:  # noqa: BLE001 — 옛 캐시라도 있으면 그걸로
        return f if f.exists() and f.stat().st_size > 1000 else None


_map_cache: dict = {}


LOCK_ROOM_M = 10.0  # 잠긴 문에서 이 거리 안(같은 층 ±3m)의 상자를 '문 근처 상자'로 센다 — 방 모양 자료가 없어 어림이다
LOCK_ROOM_DY = 3.0


def annotate_locks(doc: dict, lang: str) -> None:
    """잠긴 문에 열쇠 이름(kn)과 문 근처 상자 수(loot: {묶음: 개수})를 붙인다(열쇠 ↔ 문 ↔ 상자).
    이름 문서를 못 받으면 이름만 빠진다."""
    locks = doc.get("locks") or []
    ids = {lk.get("key") for lk in locks if lk.get("key")}
    names: dict = {}
    if ids:
        try:
            items = (_doc("regular/items") or {}).get("items") or {}
            loc = _doc(f"regular/items_{lang}") or {}
            loc_en = loc if lang == "en" else (_doc("regular/items_en") or {})
            for i in ids:
                it = items.get(i) or {}
                nm = _loc(loc, it.get("name")) or _loc(loc_en, it.get("name")) or _loc(loc, it.get("shortName")) or _loc(loc_en, it.get("shortName"))
                if nm:
                    names[i] = nm
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 열쇠 이름 문서 로드 실패: {e}")
    loot = doc.get("loot") or []
    for lk in locks:
        if lk.get("key") in names:
            lk["kn"] = names[lk["key"]]
        x, y, z = lk["p"]
        cnt: dict = {}
        for c in loot:
            if abs(c[1] - y) <= LOCK_ROOM_DY and math.hypot(c[0] - x, c[2] - z) <= LOCK_ROOM_M:
                cnt[c[3]] = cnt.get(c[3], 0) + 1
        if cnt:
            lk["loot"] = cnt


def annotate_loot(doc: dict, loc: dict, loc_en: dict) -> None:
    """이 맵에 나오는 상자 종류의 이름표(loot_names: {종류: 이름})를 붙인다. 이름을 못 찾은 종류는 화면이 묶음 이름을 쓴다."""
    kinds = {c[4] for c in doc.get("loot") or [] if c[4]}
    names: dict = {}
    for c in ((_doc("regular/maps") or {}).get("lootContainers") or {}).values():
        kind = c.get("normalizedName")
        if kind in kinds and kind not in names:
            name = _loc(loc, c.get("name")) or _loc(loc_en, c.get("name"))
            if name:
                names[kind] = name
    doc["loot_names"] = names


_MAP_USER: Optional[dict] = None
MAP_USER_LAYERS = ("extracts", "transits", "hazards")
# 지도 고침 기록(data/map_user.json)을 읽을지. 기본 켜짐. 끄기 = TPO_MAP_USER=0.
# 빌드 묶음 해시가 data/ 도 보므로 고친 자료가 커밋되면 다음 빌드에 그대로 실린다 — 릴리즈 전 data/ 가 커밋 상태인지 볼 것.
MAP_USER_ON = os.environ.get("TPO_MAP_USER", "1") != "0"


_MOVED_HZ: dict = {}
# 그라운드 제로와 21+ 는 위험 구역이 같아야 한다(차이는 광신도뿐) — 21+ 기준. 게임 자료(tarkov.dev)는 두 맵의
# 위험 구역 목록이 조금 다르고(일반엔 맵 밖 저격 구역 4·작은 지뢰 2 가 더 있음), 그림 경계 맞춤 자료도 일반 맵에만 있어 그대로 두면 서로 다르게 그려진다.
# 여기 적은 맵은 위험 구역을 기준 맵의 자료·규칙으로 만든다(저격수 스폰·로그 포함 — 두 맵에서 같다).
HAZARDS_SAME_AS = {"ground-zero": "ground-zero-21"}
# 게임 장면의 개별 지뢰(MineDirectional) 중 앱 지뢰 표시 밖인 그라운드 제로 — 반지름 4m 팔각형 손 자료.
# (60,171) 은 1.7m 구역이 합치기 뒤 점 하나로 줄던 자리 · (92,-40) 은 자료에 없음. 장면엔 (-45,32) 도 있으나 그 자리(테라그룹)는
# 일부러 뺀 곳이라 더하지 않는다(test_hazards_same). 두 맵 위험 구역은 같아야 하므로 두 맵에 똑같이.
_GZ_MINES = (
    {"type": "minefield", "p": (60.4, 23.6, 170.8), "outline": ((64.4, 170.8), (63.2, 173.6), (60.4, 174.8), (57.6, 173.6), (56.4, 170.8), (57.6, 168.0), (60.4, 166.8), (63.2, 168.0))},
    {"type": "minefield", "p": (91.9, 22.9, -39.5), "outline": ((95.9, -39.5), (94.7, -36.7), (91.9, -35.5), (89.1, -36.7), (87.9, -39.5), (89.1, -42.3), (91.9, -43.5), (94.7, -42.3))},
)
HAND_HAZARDS = {"ground-zero": _GZ_MINES, "ground-zero-21": _GZ_MINES}
# 공장은 야간에만 광신도가 나온다(맵은 같다).
# 여기 적은 맵은 자기 자료에 광신도가 없으면 밤 맵의 광신도를 note="night" 로 가져온다(프런트가 '야간에만 리스폰'을 덧붙임).
CULTISTS_FROM_NIGHT = {"factory": "night-factory"}
# 그라운드 제로도 21+ 와 같은 지도라 그라운드 제로만 남기고 광신도에 '21+ 이상 스폰' 꼬리말을 붙인다.
# 변형 맵의 광신도를 본 맵 지도에 꼬리말(note)과 함께 가져온다: night = 야간에만, lv21 = 21레벨 이상 레이드에서만.
CULTISTS_FROM = {"factory": ("night-factory", "night"), "ground-zero": ("ground-zero-21", "lv21")}
QA_RAW_HAZARDS = False  # 지도 편집 화면만 켠다


def _user_moved_hazards(slug: str) -> set:
    """고침 기록(data/map_user.json)에서 자리를 옮긴 위험 구역 키 — 맵 안 저격 구역을 뺄 때 이것만 남긴다.
    지도 편집 화면은 고침 없는 문서(_MAP_USER = {})를 받으므로 그 덮어쓰기와 상관없이 파일을 직접 읽는다(스위치가 꺼져 있으면 없음)."""
    if not MAP_USER_ON:
        return set()
    base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    f = base / "data" / "map_user.json"
    try:
        mt = f.stat().st_mtime
    except OSError:
        return set()
    if _MOVED_HZ.get("mt") != mt:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            d = {}
        _MOVED_HZ.clear()
        _MOVED_HZ.update({"mt": mt, "maps": {s: {k for k, pa in ((u.get("hazards") or {}).get("patch") or {}).items() if isinstance(pa, dict) and pa.get("p")}
                                               for s, u in (d.get("maps") or {}).items()}})
    return _MOVED_HZ["maps"].get(slug, set())


def map_user_doc() -> dict:
    """지도 편집 화면에서 손으로 고친 탈출구·환승·위험 구역(지뢰·저격수·로그) — data/map_user.json.
    {maps: {맵: {extracts|transits|hazards: {patch: {키: {p: [x, z], outline: [[x, z]…], hide, kind, label}}, add: [{id, kind, label, p, y, outline}]}}}}.
    보스 구역(boss_user.json)과 달리 항목별 고침 기록이다 — 손대지 않은 항목은 게임 자료 그대로(자료가 갱신되면 따라간다)."""
    global _MAP_USER
    if _MAP_USER is None and not MAP_USER_ON:
        _MAP_USER = {}  # 스위치 꺼짐(위 MAP_USER_ON) — 게임 자료 그대로
    if _MAP_USER is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _MAP_USER = json.loads((base / "data" / "map_user.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            _MAP_USER = {}
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 지도 고침 기록(사용자) 로드 실패: {e}")
            _MAP_USER = {}
    return _MAP_USER


_HAZARD_BORDER: Optional[dict] = None
# 맵 밖 저격 구역(tarkov.dev sniper 중 사람들이 다닌 자리 바깥) 이름 — 게임 자료엔 없는 우리 말
BORDER_NAME = {"ko": "맵 밖 저격 구역", "en": "Out-of-bounds sniper zone", "ru": "Снайпер за границей карты", "zh": "地图边界外狙击区"}
SNIPER_NAME = {"ko": "저격수", "en": "Sniper", "ru": "Снайпер", "zh": "狙击手"}


def _hazard_kind_name(kind: str, lang: str, others: list, it: Optional[dict] = None) -> str:
    """고침 기록으로 종류를 바꾸거나 새로 넣은 위험 구역의 이름(자기 자신의 옛 이름·영어 종류 이름이 그대로 뜨던 것).
    저격수·맵 밖 저격 구역은 우리 말 이름, 빨간 박스는 이름 없음, 그 밖은 같은 종류 다른 항목의 이름(없으면 종류)."""
    if kind == "zone":
        return ""
    if kind == "sniper":
        return SNIPER_NAME.get(lang, SNIPER_NAME["en"])
    if kind == "border":
        return BORDER_NAME.get(lang, BORDER_NAME["en"])
    same = next((x for x in others if x is not it and x.get("type") == kind and x.get("name")), None)
    return same["name"] if same else kind


def hazard_border_doc() -> dict:
    """data/hazard_border.json — tarkov.dev hazardType=sniper 를 '맵 밖 저격 구역'(border)과 '맵 안 저격수'로 가른 표.
    {maps: {맵: {'x,z': {border, sectors, dmin}}}} (지도 제작 폴더 code/hazard_border.py 가 사람들이 다닌 좌표로 만듦). 없으면 전부 저격수 그대로."""
    global _HAZARD_BORDER
    if _HAZARD_BORDER is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _HAZARD_BORDER = json.loads((base / "data" / "hazard_border.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            _HAZARD_BORDER = {}
        except Exception as e:  # noqa: BLE001
            log.warning(f"[radar] 맵 밖 저격 구역 표 로드 실패: {e}")
            _HAZARD_BORDER = {}
    return _HAZARD_BORDER


def _user_item_xz(it: dict) -> Optional[list]:
    """항목의 자리 [x, z] — p 가 없으면(윤곽만 있는 위험 구역) 윤곽 가운데."""
    p = it.get("p")
    if p:
        return [float(p[0]), float(p[2])]
    ol = it.get("outline") or []
    return [sum(q[0] for q in ol) / len(ol), sum(q[1] for q in ol) / len(ol)] if ol else None


def _user_key(layer: str, it: dict, seen: dict) -> str:
    """고침 기록을 붙일 키(언어와 무관): 탈출구 = 영어 이름, 그 밖 = 종류 + 원래 자리(m 단위 반올림). 같은 키가 또 나오면 #n."""
    if layer == "extracts":
        base = "ex:" + str(it.get("en") or it.get("name") or "")
    else:
        xz = _user_item_xz(it) or [0.0, 0.0]
        # ktype = 원래 종류(맵 밖 저격 구역은 type 이 border 로 바뀌어도 키는 sniper 그대로 — 예전 고침 기록이 계속 붙게)
        base = f"{'tr' if layer == 'transits' else (it.get('ktype') or it.get('type') or 'hz')}:{round(xz[0])},{round(xz[1])}"
    n = seen.get(base, 0)
    seen[base] = n + 1
    return base if n == 0 else f"{base}#{n}"


def apply_map_user(doc: dict, slug: str, lang: str) -> dict:
    """지도 문서의 탈출구·환승·위험 구역에 키(k)를 붙이고 사용자 고침 기록을 덧씌운다: 옮김(p — 윤곽도 같이 옮김)·윤곽 다시 찍기·숨김·종류·이름(한국어 화면만)·새 항목."""
    u = (map_user_doc().get("maps") or {}).get(slug) or {}
    for layer in MAP_USER_LAYERS:
        lu = u.get(layer) or {}
        pa_all = lu.get("patch") or {}
        seen: dict = {}
        out = []
        for it in doc.get(layer) or []:
            it["k"] = _user_key(layer, it, seen)
            pa = pa_all.get(it["k"])
            if isinstance(pa, dict):
                try:
                    if pa.get("hide"):
                        continue
                    old = _user_item_xz(it)
                    if pa.get("p") and old:
                        nx, nz = float(pa["p"][0]), float(pa["p"][1])
                        if pa.get("outline") is None and it.get("outline"):
                            it["outline"] = [[round(q[0] + nx - old[0], 1), round(q[1] + nz - old[1], 1)] for q in it["outline"]]
                        it["p"] = [round(nx, 1), (it.get("p") or [0, 0.0, 0])[1], round(nz, 1)]
                    if pa.get("outline") is not None:
                        it["outline"] = [[round(float(q[0]), 1), round(float(q[1]), 1)] for q in pa["outline"]]
                    drew = len(pa.get("outline") or []) >= 3
                    # 옮기면서 영역까지 그린 것(리저브 동쪽 띠)은 저격수 자리가 아니라 맵 밖 저격 구역 그대로(빨간 영역)
                    if layer == "hazards" and it.get("type") == "border" and pa.get("p") and not pa.get("kind") and not drew:
                        # 자리만 옮긴 맵 밖 저격 구역 = 저격수 자리로 쓴 것(세관 남쪽 가장자리 구역) → 저격수 표시로
                        it["type"] = "sniper"
                        it["outline"] = []
                        it["name"] = SNIPER_NAME.get(lang, SNIPER_NAME["en"])
                    if pa.get("kind"):
                        it["faction" if layer == "extracts" else "type"] = str(pa["kind"])
                        if layer == "hazards":  # 종류를 바꾸면 이름도 그 종류의 것으로
                            it["name"] = _hazard_kind_name(str(pa["kind"]), lang, doc.get(layer) or [], it)
                    if pa.get("label") and lang == "ko":
                        it["name"] = str(pa["label"])[:60]
                except (TypeError, ValueError, IndexError, KeyError):
                    pass
            out.append(it)
        for a in lu.get("add") or []:
            try:
                kind = str(a.get("kind") or "")
                p = [round(float(a["p"][0]), 1), round(float(a.get("y") or 0), 1), round(float(a["p"][1]), 1)]
                ol = [[round(float(q[0]), 1), round(float(q[1]), 1)] for q in a.get("outline") or []]
                name = str(a.get("label") or "")[:60]
                # 한국어로 적은 이름('로그')이 en·ru·zh 지도에 그대로 뜨지 않게 — patch 이름처럼 한국어 화면에서만
                if name and layer == "hazards" and lang != "ko" and _HANGUL.search(name):
                    # 같은 종류 다른 구역 이름('Rogue · Chalet 100%')의 자리·확률은 이 자리 것이 아니다 → 종류 이름만(한국어 '로그'와 같은 결).
                    # 탈출구는 대신 쓸 이름이 없어 적은 이름 그대로
                    name = _hazard_kind_name(kind or "minefield", lang, out).split(" · ")[0]
                name = name or (_hazard_kind_name(kind or "minefield", lang, out) if layer == "hazards" else kind or layer)
                it = {"name": name, "p": p, "outline": ol, "k": "add:" + str(a.get("id") or len(out))}
                if layer == "extracts":
                    it.update({"en": name, "faction": kind if kind in ("pmc", "scav", "shared") else "shared", "switch": False})
                elif layer == "hazards":
                    it["type"] = kind or "minefield"
                out.append(it)
            except (TypeError, ValueError, IndexError, KeyError):
                continue
        doc[layer] = out
    return doc


HZ_MERGE_TYPES = ("border", "minefield")
HZ_MERGE_RES = 1.0   # 합칠 때 그리는 칸(m)
# 이 안으로 붙은 같은 종류 구역은 한 영역 — 맵 밖 저격 구역은 같은 가장자리 띠를 하나로(삼림 왼쪽 띠가 3 m 로는 9조각이었음),
# 지뢰는 너무 넓게 이으면 지뢰 없는 땅까지 덮으므로 조금만
HZ_MERGE_GAP = {"border": 25.0, "minefield": 8.0}


def merge_hazards(doc: dict, slug: str, lang: str) -> dict:
    """위험 구역이 여러 개 겹쳐 이름표가 잔뜩 붙지 않게 하나로 합친다.
    같은 종류(맵 밖 저격 구역끼리 25 m·지뢰끼리 8 m) 윤곽이 겹치거나 그 안이면 한 영역으로 합친다(윤곽 = 합친 모양, 표시·이름표 하나 —
    자리는 영역 안 가장 깊은 곳). 손으로 그린 빨간 박스(zone)와 20% 넘게 겹치는 맵 밖 구역은 뺀다(손으로 그린 것이 우선).
    하나뿐인 구역은 그대로(고침 기록 키 유지). 합친 영역 키 = 'mz:종류:가장 작은 구성원 키' — 그 키로 숨김·윤곽·이름 고침 가능."""
    hz = doc.get("hazards") or []
    if not any(h.get("type") in HZ_MERGE_TYPES and len(h.get("outline") or []) >= 3 for h in hz):
        return doc
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001 — 없으면 합치지 않고 그대로
        return doc
    R = HZ_MERGE_RES
    zones = [h for h in hz if h.get("type") == "zone" and len(h.get("outline") or []) >= 3]
    pa_all = ((((map_user_doc().get("maps") or {}).get(slug) or {}).get("hazards") or {}).get("patch") or {})
    out = [h for h in hz if not (h.get("type") in HZ_MERGE_TYPES and len(h.get("outline") or []) >= 3)]
    hand_ol = {tuple(map(tuple, hh["outline"])) for hh in HAND_HAZARDS.get(slug, ())}
    for t in HZ_MERGE_TYPES:
        items = [h for h in hz if h.get("type") == t and len(h.get("outline") or []) >= 3]
        if not items:
            continue
        allp = np.array([q for h in items for q in h["outline"]] + [q for z in zones for q in z["outline"]], float)
        # 격자 시작점은 손 자료(HAND_HAZARDS)를 뺀 점으로 정하고, 손 자료가 그 밖이면
        # 정수 칸만큼만 넓힌다 — 손 지뢰가 최솟값을 바꾸면 격자가 소수점만큼 밀려 기존 합친 윤곽·이름표가 몇 m 움직인다
        # (그라운드 제로 엠파이어 지뢰). 시작점을 칸 배수로 고정하면 모든 맵 구역이 한 번에 움직이고 합친
        # 구역 키(고침 기록 키)가 바뀐다.
        base = [q for h in items if tuple(map(tuple, h["outline"])) not in hand_ol for q in h["outline"]] + [q for z in zones for q in z["outline"]]
        x0, z0 = (np.array(base, float).min(0) if base else allp.min(0)) - 10
        lo_x, lo_z = allp.min(0) - 10
        x0 -= np.ceil(max(0.0, x0 - lo_x) / R) * R
        z0 -= np.ceil(max(0.0, z0 - lo_z) / R) * R
        x1, z1 = allp.max(0) + 10
        W, H = int((x1 - x0) / R) + 2, int((z1 - z0) / R) + 2
        to_px = lambda ol: np.array([[(q[0] - x0) / R, (q[1] - z0) / R] for q in ol], np.int32)
        m = np.zeros((H, W), np.uint8)
        for h in items:
            cv2.fillPoly(m, [to_px(h["outline"])], 1)
        zm = np.zeros_like(m)
        for z in zones:
            cv2.fillPoly(zm, [to_px(z["outline"])], 1)
        kk = int(HZ_MERGE_GAP[t] / R) | 1
        mc = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
        n, lab = cv2.connectedComponents(mc, connectivity=8)
        groups: dict = {}
        for h in items:
            u, v = to_px(h["outline"][:1])[0]
            groups.setdefault(int(lab[min(max(v, 0), H - 1), min(max(u, 0), W - 1)]), []).append(h)
        for gi, mem in groups.items():
            comp = (lab == gi).astype(np.uint8) if gi else None
            if comp is not None and t == "border" and zones and int((comp & zm).sum()) >= 0.2 * int(comp.sum()):
                continue  # 사용자가 그린 빨간 박스 자리
            if comp is None or len(mem) == 1:
                out.extend(mem)
                continue
            cs, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            c = cv2.approxPolyDP(max(cs, key=cv2.contourArea), 1.5 / R, True)
            outline = [[round(x0 + float(q[0][0]) * R, 1), round(z0 + float(q[0][1]) * R, 1)] for q in c]
            dt = cv2.distanceTransform(comp, cv2.DIST_L2, 5)
            vy, vx = np.unravel_index(int(dt.argmax()), dt.shape)
            ys = [float(h["p"][1]) for h in mem if h.get("p")]
            key = f"mz:{t}:{min(str(h.get('k') or '') for h in mem)}"
            it = {"name": mem[0].get("name") or "", "type": t, "outline": outline, "k": key, "parts": len(mem),
                  "p": [round(x0 + vx * R, 1), round(sorted(ys)[len(ys) // 2], 1) if ys else 0.0, round(z0 + vy * R, 1)]}
            pa = pa_all.get(key)
            if isinstance(pa, dict):
                if pa.get("hide"):
                    continue
                if pa.get("outline") is not None:
                    it["outline"] = [[round(float(q[0]), 1), round(float(q[1]), 1)] for q in pa["outline"]]
                if pa.get("label") and lang == "ko":
                    it["name"] = str(pa["label"])[:60]
            out.append(it)
    doc["hazards"] = out
    return doc


HZ_UNIFY_TYPES = ("border", "minefield", "zone")
# 위험 구역을 붓으로 칠하듯 고친 자료(data/hazard_paint.json).
# 칠한 것은 기존 계산·편집(map_user.json)을 대신하지 않고
# 그 결과 위에 얹는다: 덧칠한 곳(add)은 더하고 지운 곳(erase)은 뺀다. 기존 편집을 고치면 그대로 반영되고 칠한 차이는 그 위에 남는다.
# {maps: {맵: {saved, add: [{outline: [[x, z]…], holes: […]}], erase: [같은 모양]}}}
_PAINT: dict = {}
PAINT_MARK_MIN_M2 = 300.0  # 이보다 작은 조각은 영역만(지뢰 아이콘·이름표 없음)


def hazard_paint_doc() -> dict:
    base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    f = base / "data" / "hazard_paint.json"
    try:
        mt = f.stat().st_mtime
    except OSError:
        return {}
    if _PAINT.get("mt") != mt:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            _PAINT.update({"mt": mt, "maps": d.get("maps") if isinstance(d.get("maps"), dict) else {}})
        except Exception as e:  # noqa: BLE001 — 깨진 파일이면 칠한 것 없이
            log.warning(f"[radar] hazard_paint.json 읽기 실패: {e}")
            _PAINT.update({"mt": mt, "maps": {}})
    return _PAINT.get("maps") or {}


PAINT_OFF = False  # 지도 편집 도구가 '칠하기 전(기존 편집까지만 반영한) 모양'을 얻을 때만 잠깐 켠다


def _rings_mask(areas: list, x0: float, z0: float, W: int, H: int):
    """영역들(바깥 윤곽 + 구멍)을 1 m 칸 판에 칠한 것(0/1)."""
    import cv2
    import numpy as np
    m = np.zeros((H, W), np.uint8)
    for a in areas:
        pts = [np.round(np.array(r, float) - [x0, z0]).astype(np.int32) for r in [a.get("outline") or []] + list(a.get("holes") or []) if len(r) >= 3]
        if pts:
            one = np.zeros((H, W), np.uint8)
            cv2.fillPoly(one, pts, 1)  # 한 번에 넣으면 구멍은 비워진다(짝홀 규칙)
            m |= one
    return m


def mask_to_areas(m, x0: float, z0: float, min_px: int = 12) -> list:
    """1 m 칸 판(0/1) → 영역 목록 [{outline, holes, at(가장 깊은 곳), area(㎡)}], 넓은 것부터."""
    import cv2
    import numpy as np
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    ring = lambda c: [[round(float(x0) + float(q[0][0]), 1), round(float(z0) + float(q[0][1]), 1)] for q in cv2.approxPolyDP(c, 0.7, True)]
    out = []
    for i, c in enumerate(cs):
        if hier[0][i][3] >= 0 or cv2.contourArea(c) < min_px:
            continue
        ol = ring(c)
        if len(ol) < 3:
            continue
        holes = []
        j = hier[0][i][2]
        while j >= 0:
            if cv2.contourArea(cs[j]) >= min_px and len(ring(cs[j])) >= 3:
                holes.append(ring(cs[j]))
            j = hier[0][j][0]
        piece = np.zeros_like(m)
        cv2.drawContours(piece, cs, i, 1, -1)
        piece &= m
        dt = cv2.distanceTransform(piece, cv2.DIST_L2, 5)
        vy, vx = np.unravel_index(int(dt.argmax()), dt.shape)
        out.append({"outline": ol, "holes": holes, "at": [round(float(x0) + float(vx), 1), round(float(z0) + float(vy), 1)], "area": int(piece.sum())})
    out.sort(key=lambda a: -a["area"])
    return out


def paint_deltas(doc: dict, mask, x0: float, z0: float) -> dict:
    """칠한 판(최종으로 보이길 바라는 모양)과 칠하기 전 문서(doc)의 차이 → {add: 덧칠한 곳, erase: 지운 곳}. 지도 편집 도구가 저장할 때 쓴다."""
    import cv2
    import numpy as np
    H, W = mask.shape
    comp = _rings_mask([h for h in doc.get("hazards") or [] if h.get("type") in HZ_UNIFY_TYPES and len(h.get("outline") or []) >= 3], x0, z0, W, H)
    k = np.ones((2, 2), np.uint8)  # 윤곽을 칸으로 옮길 때 생기는 한 칸짜리 테두리 차이는 버린다
    add = cv2.morphologyEx(((mask > 0) & (comp == 0)).astype(np.uint8), cv2.MORPH_OPEN, k)
    er = cv2.morphologyEx(((mask == 0) & (comp > 0)).astype(np.uint8), cv2.MORPH_OPEN, k)
    strip = lambda L: [{"outline": a["outline"], "holes": a["holes"]} for a in L]
    return {"add": strip(mask_to_areas(add, x0, z0, 4)), "erase": strip(mask_to_areas(er, x0, z0, 4))}


def apply_hazard_paint(doc: dict, slug: str) -> dict:
    """붓으로 덧칠한 곳(add)·지운 곳(erase)을 계산·편집한 위험 영역 위에 얹는다. 덧칠·지우개가 닿은 영역만 다시 만들고(칠한 표시 paint),
    닿지 않은 영역은 종류·표시까지 그대로 둔다. 저격수·로그 같은 점 표시는 건드리지 않는다."""
    if PAINT_OFF:
        return doc
    ent = hazard_paint_doc().get(slug)
    if not isinstance(ent, dict):
        return doc
    add = [a for a in ent.get("add") or [] if isinstance(a, dict) and len(a.get("outline") or []) >= 3]
    er = [a for a in ent.get("erase") or [] if isinstance(a, dict) and len(a.get("outline") or []) >= 3]
    if not add and not er:
        return doc
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001 — 없으면 그대로
        return doc
    hz = doc.get("hazards") or []
    areas = [h for h in hz if h.get("type") in HZ_UNIFY_TYPES and len(h.get("outline") or []) >= 3]
    allp = np.array([q for a in areas + add + er for q in a["outline"]], float)
    x0, z0 = np.floor(allp.min(0)) - 5
    x1, z1 = np.ceil(allp.max(0)) + 5
    W, H = int(x1 - x0) + 1, int(z1 - z0) + 1
    am, em = _rings_mask(add, x0, z0, W, H), _rings_mask(er, x0, z0, W, H)
    touch = cv2.dilate(am, np.ones((3, 3), np.uint8)) | em
    comp = am.copy()
    hit = []
    for h in areas:
        m = _rings_mask([h], x0, z0, W, H)
        if (m & touch).any():
            comp |= m
            hit.append(h)
    comp &= 1 - em
    src = hit or areas
    name = next((h.get("name") for h in src if h.get("type") == "minefield" and h.get("name")), "") or next((h.get("name") for h in src if h.get("name")), "")
    ys = sorted(float(h["p"][1]) for h in src if h.get("p") and len(h["p"]) >= 3)
    y = ys[len(ys) // 2] if ys else 0.0
    kind = "minefield" if not hit or any(h.get("type") == "minefield" or "minefield" in (h.get("kinds") or []) for h in hit) else str(hit[0].get("type"))
    new = []
    for i, a in enumerate(mask_to_areas(comp, x0, z0)):
        it = {"name": name, "type": kind, "outline": a["outline"], "holes": a["holes"], "k": f"paint:{i}", "paint": True, "p": [a["at"][0], y, a["at"][1]]}
        if a["area"] < PAINT_MARK_MIN_M2:
            it["nomark"] = True
        new.append(it)
    ids = {id(h) for h in hit}
    doc["hazards"] = [h for h in hz if id(h) not in ids] + new
    return doc


HZ_UNIFY_GAP = 3.0  # 이만큼(m) 안으로 붙어 있으면 한 영역으로 본다


def unify_hazards(doc: dict) -> dict:
    """위험 구역은 겹치지 않게 하나로 그린다. merge_hazards 는 같은 종류끼리만 합쳐서
    맵 밖 저격 구역·지뢰·빨간 박스가 같은 자리에 겹쳐 그려진다(삼림 왼쪽 띠). 종류와 상관없이 겹치거나 맞닿은(HZ_UNIFY_GAP) 위험 영역은
    한 영역으로 합친다 — 윤곽 = 합친 모양, 표시 하나(영역 안 가장 깊은 곳), 종류 = 지뢰가 섞였으면 지뢰·아니면 맵 밖(kinds 에 원래 종류들). 혼자 떨어진 영역은 그대로.
    지도 그림 경계 맞춤(fit_hazards_to_map) 뒤에 부른다. 편집용 문서(QA_RAW_HAZARDS)는 부르지 않는다."""
    hz = doc.get("hazards") or []
    areas = [h for h in hz if h.get("type") in HZ_UNIFY_TYPES and len(h.get("outline") or []) >= 3]
    if len(areas) < 2:
        return doc
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001 — 없으면 그대로
        return doc
    R = HZ_MERGE_RES
    allp = np.array([q for h in areas for q in h["outline"]], float)
    x0, z0 = allp.min(0) - 10
    x1, z1 = allp.max(0) + 10
    W, H = int((x1 - x0) / R) + 2, int((z1 - z0) / R) + 2
    to_px = lambda ol: np.array([[(q[0] - x0) / R, (q[1] - z0) / R] for q in ol], np.int32)
    masks = []
    union = np.zeros((H, W), np.uint8)
    for h in areas:
        m = np.zeros((H, W), np.uint8)
        cv2.fillPoly(m, [to_px(h["outline"])], 1)
        masks.append(m)
        union |= m
    kk = int(HZ_UNIFY_GAP / R) | 1
    joined = cv2.dilate(union, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk + 2, kk + 2)))
    _n, lab = cv2.connectedComponents(joined, connectivity=8)
    groups: dict = {}
    for h, m in zip(areas, masks):
        ids = lab[m > 0]
        if ids.size == 0:
            continue
        groups.setdefault(int(np.bincount(ids).argmax()), []).append((h, m))
    drop = set()
    add = []
    for mem in groups.values():
        if len(mem) < 2:
            continue
        comp = np.zeros((H, W), np.uint8)
        for _h, m in mem:
            comp |= m
        comp = cv2.morphologyEx(comp, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk + 2, kk + 2)))
        cs, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cs:
            continue
        c = cv2.approxPolyDP(max(cs, key=cv2.contourArea), 1.5 / R, True)
        if len(c) < 3:
            continue
        big = max(mem, key=lambda hm: int(hm[1].sum()))[0]
        dt = cv2.distanceTransform(comp, cv2.DIST_L2, 5)
        vy, vx = np.unravel_index(int(dt.argmax()), dt.shape)
        ys = [float(h["p"][1]) for h, _m in mem if h.get("p") and len(h["p"]) >= 3]
        kinds = sorted({str(h.get("type")) for h, _m in mem} | {k for h, _m in mem for k in (h.get("kinds") or [])})
        kind = "minefield" if "minefield" in kinds else "border" if "border" in kinds else "zone"  # 지뢰가 섞였으면 지뢰로(표시·개수 유지)
        name = next((h.get("name") for h, _m in sorted(mem, key=lambda hm: -int(hm[1].sum())) if h.get("type") == kind and h.get("name")), "") or ""
        add.append({"name": name, "type": kind, "k": "mu:" + min(str(h.get("k") or "") for h, _m in mem), "parts": sum(int(h.get("parts") or 1) for h, _m in mem),
                    "kinds": kinds,
                    "outline": [[round(x0 + float(q[0][0]) * R, 1), round(z0 + float(q[0][1]) * R, 1)] for q in c],
                    "p": [round(x0 + vx * R, 1), round(sorted(ys)[len(ys) // 2], 1) if ys else 0.0, round(z0 + vy * R, 1)]})
        drop.update(id(h) for h, _m in mem)
    if add:
        doc["hazards"] = [h for h in hz if id(h) not in drop] + add
    return doc


HZ_FIT_TYPES = ("border", "minefield")
# 맵 밖 위험 구역은 지도 그림에 맞춘다 — 그림 밖으로 튀어나간 부분은 잘라 내고 모자란 곳은 채운다.
# 구역과 지도 그림 끝 사이 틈이 이보다 좁으면(m) 끝까지 채운다. 지뢰는 좁게(지뢰 없는 땅을 덮지 않게).
HZ_FIT_GAP = {"border": 40.0, "minefield": 30.0}
HZ_FIT_MIN_M2 = 25.0  # 그림 안에 남는 게 이보다 작으면(거의 다 그림 밖) 뺀다
HZ_FIT_MIN_HALF = 5.0  # 잘라 낸 뒤 이보다 얇으면(반폭, m) 그림 안쪽으로 넓혀 최소 10 m 띠로 — 가장자리 실선처럼 안 보이게
_MAP_LIMIT: dict = {}


def _map_limit(slug: str):
    """지도 그림 경계(hazard_border.json limits — 그림에서 어둡지 않은 땅 자리, 게임 좌표 다각형) → (1 m 칸 마스크, x0, z0). 없으면 None."""
    if slug in _MAP_LIMIT:
        return _MAP_LIMIT[slug]
    res = None
    polys = [p for p in ((hazard_border_doc().get("limits") or {}).get(slug) or []) if len(p) >= 3]
    if polys:
        try:
            import cv2
            import numpy as np
            a = np.array([q for p in polys for q in p], float)
            x0, z0 = a.min(0) - 10
            x1, z1 = a.max(0) + 10
            m = np.zeros((int(z1 - z0) + 1, int(x1 - x0) + 1), np.uint8)
            cv2.fillPoly(m, [np.round(np.array(p, float) - [x0, z0]).astype(np.int32) for p in polys], 1)
            res = (m, float(x0), float(z0))
        except Exception as e:  # noqa: BLE001 — 없으면 맞추지 않고 그대로
            log.warning(f"[radar] 지도 그림 경계 읽기 실패({slug}): {e}")
    _MAP_LIMIT[slug] = res
    return res


def fit_hazards_to_map(doc: dict, slug: str) -> dict:
    """맵 밖 저격 구역·지뢰 구역을 지도 그림에 맞춘다 — 그림 밖(어두운 곳)으로 튀어나간 부분은 잘라 내고,
    구역과 그림 끝 사이 틈이 HZ_FIT_GAP 보다 좁으면 그림 끝까지 채운다(맵 밖은 끝까지 다 위험). 잘라 내고 실선처럼 얇게 남거나
    통째로 그림 밖(끝에서 HZ_FIT_GAP 안)인 구역은 그 자리 그림 가장자리에 10 m 띠로 들여놓고, 더 먼 것은 뺀다.
    표시 자리(p)는 맞춘 영역 안 가장 깊은 곳. 1 m 칸으로 그려 계산. 그림 경계(limits)가 없는 맵·손으로 그린 빨간 박스는 그대로."""
    hz = doc.get("hazards") or []
    if not any(h.get("type") in HZ_FIT_TYPES and len(h.get("outline") or []) >= 3 for h in hz):
        return doc
    lim = _map_limit(slug)
    if lim is None:
        return doc
    import cv2
    import numpy as np
    L, x0, z0 = lim
    H, W = L.shape
    out = []
    for h in hz:
        t = h.get("type")
        ol = h.get("outline") or []
        if t not in HZ_FIT_TYPES or len(ol) < 3:
            out.append(h)
            continue
        gap = HZ_FIT_GAP[t]
        pts = np.array([[float(q[0]) - x0, float(q[1]) - z0] for q in ol])
        pad = int(gap) + 4
        u0, v0 = (np.floor(pts.min(0)) - pad).astype(int)
        u1, v1 = (np.ceil(pts.max(0)) + pad).astype(int)
        win = np.zeros((v1 - v0 + 1, u1 - u0 + 1), np.uint8)  # 그림 땅 자리(창이 경계 마스크 밖이면 그림 밖)
        a0, b0, a1, b1 = max(u0, 0), max(v0, 0), min(u1 + 1, W), min(v1 + 1, H)
        if a0 < a1 and b0 < b1:
            win[b0 - v0:b1 - v0, a0 - u0:a1 - u0] = L[b0:b1, a0:a1]
        zm = np.zeros_like(win)
        cv2.fillPoly(zm, [np.round(pts - [u0, v0]).astype(np.int32)], 1)
        core = zm & win
        ell = lambda d: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(d) | 1, int(d) | 1))
        near = cv2.dilate(zm, ell(2 * gap))  # 구역에서 gap 안
        if not (near & (1 - win)).any():
            out.append(h)  # 그림 끝에서 먼 구역(맵 안쪽 지뢰 줄 등)은 손대지 않음
            continue
        clipped = int(core.sum()) < 0.95 * int(zm.sum())
        if int(core.sum()) >= HZ_FIT_MIN_M2:
            # 그림 밖과 구역 사이 좁은 틈 메움 — 구역에서 gap 안에서만(도시 맵 가장자리 홈을 따라 길게 번지지 않게)
            cl = cv2.morphologyEx(zm | (1 - win), cv2.MORPH_CLOSE, ell(gap)) & win & near
            _, lab = cv2.connectedComponents(cl, connectivity=8)
            keep = np.unique(lab[core > 0])
            reg = np.isin(lab, keep[keep > 0]).astype(np.uint8)
        else:  # 통째로 그림 밖 — 그림 끝에서 gap 안이면 그 자리 가장자리 띠로 들여놓고, 더 멀면 뺀다
            edge = (cv2.distanceTransform(win, cv2.DIST_L2, 5) <= 2 * HZ_FIT_MIN_HALF).astype(np.uint8)
            dz = cv2.distanceTransform(1 - zm, cv2.DIST_L2, 5)  # 구역에서 떨어진 거리 — 그림까지 닿는 만큼 + 띠 두께만 넓힘(가장자리를 따라 길게 늘지 않게)
            reach = float(dz[win > 0].min()) + 2 * HZ_FIT_MIN_HALF if (win > 0).any() else 0.0
            reg = (dz <= reach).astype(np.uint8) & win & edge
            if int(reg.sum()) < HZ_FIT_MIN_M2:
                continue
        cs, _ = cv2.findContours(reg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(cs, key=cv2.contourArea) if cs else None
        hw = cv2.contourArea(c) / max(cv2.arcLength(c, True), 1.0) if c is not None else 0.0  # 평균 반폭(띠면 넓이/둘레 ≈ 폭/2)
        if c is not None and clipped and hw < HZ_FIT_MIN_HALF:  # 거의 다 그림 밖이라 가장자리에 실선처럼만 남음 → 그림 안쪽으로 넓혀 최소 두께로
            reg = cv2.dilate(reg, ell(2 * (2 * (HZ_FIT_MIN_HALF - hw)) + 1)) & win
            cs, _ = cv2.findContours(reg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            c = max(cs, key=cv2.contourArea) if cs else None
        c = cv2.approxPolyDP(c, 1.0, True) if c is not None else None
        if c is None or len(c) < 3:
            out.append(h)
            continue
        fill = np.zeros_like(reg)
        cv2.drawContours(fill, [c], -1, 1, -1)
        dt = cv2.distanceTransform(fill, cv2.DIST_L2, 5)
        vy, vx = np.unravel_index(int(dt.argmax()), dt.shape)
        it = dict(h)
        it["outline"] = [[round(x0 + u0 + float(q[0][0]), 1), round(z0 + v0 + float(q[0][1]), 1)] for q in c]
        it["p"] = [round(x0 + u0 + float(vx), 1), (h.get("p") or [0, 0.0, 0])[1], round(z0 + v0 + float(vy), 1)]
        out.append(it)
    doc["hazards"] = _rejoin_fitted(out, L, x0, z0)
    return doc


def _rejoin_fitted(hz: list, L, x0: float, z0: float) -> list:
    """그림 끝까지 채우면서 넓어진 같은 종류 구역이 다시 겹치거나 HZ_MERGE_GAP 안으로 붙으면 한 영역으로
    (합칠 땐 8 m 넘게 떨어져 있던 해안선 지뢰 두 개가 둘 다 그림 끝으로 채워지며 겹친다).
    키는 merge_hazards 와 같은 식('mz:종류:가장 작은 구성원 키'), 표시 자리는 합친 영역 안 가장 깊은 곳. 영역은 그림 안으로 자름."""
    import cv2
    import numpy as np
    H, W = L.shape
    for t in HZ_FIT_TYPES:
        items = [h for h in hz if h.get("type") == t and len(h.get("outline") or []) >= 3]
        if len(items) < 2:
            continue
        masks = []
        for h in items:
            m = np.zeros((H, W), np.uint8)
            cv2.fillPoly(m, [np.round(np.array([[float(q[0]) - x0, float(q[1]) - z0] for q in h["outline"]])).astype(np.int32)], 1)
            masks.append(m)
        uni = np.zeros((H, W), np.uint8)
        for m in masks:
            uni |= m
        kk = int(HZ_MERGE_GAP[t] / HZ_MERGE_RES) | 1
        mc = cv2.morphologyEx(uni, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk))) & (uni | L)
        _, lab = cv2.connectedComponents(mc, connectivity=8)
        groups: dict = {}
        for h, m in zip(items, masks):
            ids = lab[m > 0]
            ids = ids[ids > 0]
            g = int(np.bincount(ids).argmax()) if ids.size else 0
            groups.setdefault(g, []).append(h)
        if all(g == 0 or len(mem) == 1 for g, mem in groups.items()):
            continue
        drop = set()
        new = []
        for g, mem in groups.items():
            if g == 0 or len(mem) < 2:
                continue
            comp = (lab == g).astype(np.uint8)
            cs, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            c = cv2.approxPolyDP(max(cs, key=cv2.contourArea), 1.0, True)
            if len(c) < 3:
                continue
            fill = np.zeros_like(comp)
            cv2.drawContours(fill, [c], -1, 1, -1)
            vy, vx = np.unravel_index(int(cv2.distanceTransform(fill, cv2.DIST_L2, 5).argmax()), fill.shape)
            pre = f"mz:{t}:"
            base = [str(h.get("k") or "") for h in mem]
            base = [k[len(pre):] if k.startswith(pre) else k for k in base]
            ys = sorted(float(h["p"][1]) for h in mem if h.get("p"))
            new.append({"name": mem[0].get("name") or "", "type": t, "k": f"{pre}{min(base)}",
                        "parts": sum(int(h.get("parts") or 1) for h in mem),
                        "outline": [[round(x0 + float(q[0][0]), 1), round(z0 + float(q[0][1]), 1)] for q in c],
                        "p": [round(x0 + float(vx), 1), round(ys[len(ys) // 2], 1) if ys else 0.0, round(z0 + float(vy), 1)]})
            drop.update(id(h) for h in mem)
        hz = [h for h in hz if id(h) not in drop] + new
    return hz


def fallback_names(doc: dict, lang: str) -> dict:
    """언어 자료에 번역이 없어 영어로 남은 보스 이름(BOSS_NAME_FALLBACK)·구역 이름(PLACE_NAME_FALLBACK)을 그 언어로. BTR 정류장은 게임 표기(영어) 그대로.
    손으로 쓴 구역 이름(label)은 한국어일 때 그것이 우선."""
    fix = BOSS_NAME_FALLBACK.get(lang) or {}
    place = PLACE_NAME_FALLBACK.get(lang) or {}
    for z in (doc.get("bosses") or []) + (doc.get("cultists") or []):
        for x in z["bosses"]:
            x["name"] = fix.get(x["name"], x["name"])
        z["name"] = place.get(z.get("name") or "", z.get("name") or "")
        label = z.pop("label", None)  # 손으로 쓴 구역 이름(한국어) — 다른 언어에선 게임 자료 이름 그대로
        if label and lang == "ko":
            z["name"] = label
    # 게임 한국어판 BTR 조종수 목록이 영어(Pinewood Hotel·Tram 등)라
    # 정류장 이름은 번역하지 않는다(탈출구 이름과 같은 원칙). 보스·광신도 구역 이름은 그대로 한국어.
    return doc


# 구역 전체를 빨갛게 칠하면 들어갈 수 없는 곳처럼 보인다 → 가장자리 띠로.
# 게임 자료의 캠프 둘레 위험 상자는 50~100 m 짜리라 합치면 걸어 다니는 캠프 안까지 덮는다. 여기 적은 구역(게임 좌표 x0,z0,x1,z1) 안에서는
# 위험 영역을 지도 그림 가장자리에서 HZ_RIM_M 안쪽까지만 남긴다(가장자리 띠). 구역 밖은 그대로. 다른 곳도 필요하면 여기에 보탠다.
HZ_RIM_M = 10.0
HZ_RIM_BOXES = {"woods": [(-775.0, 15.0, -585.0, 235.0)]}  # USEC 캠프(기차 차량 기지) 본체만 — 본토와 잇는 입구 목(x -585~-537)은 전부 지뢰라 그대로 둔다


def rim_hazards(doc: dict, slug: str) -> dict:
    """HZ_RIM_BOXES 구역 안의 위험 영역을 가장자리 띠로 줄인다. 띠가 고리가 되면(안에 구멍) 좁은 틈을 내 한 윤곽으로 그릴 수 있게 한다.
    줄인 뒤 여러 조각이 되면 조각마다 영역 하나(표시는 가장 큰 조각에만). 그림 경계 자료가 없으면 그대로."""
    boxes = HZ_RIM_BOXES.get(slug)
    lim = _map_limit(slug) if boxes else None
    if not boxes or lim is None:
        return doc
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        return doc
    L, x0, z0 = lim
    H, W = L.shape
    # 바깥 테두리만 본다 — 그림 경계 자료는 '어둡지 않은 땅'이라 캠프 안 어두운 바닥(건물 자리)이 구멍으로 나 있어,
    # 그대로 쓰면 구멍 둘레까지 가장자리로 쳐 캠프 안이 다시 다 칠해진다
    solid = np.zeros_like(L)
    cv2.fillPoly(solid, [c for c in cv2.findContours(L, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]], 1)
    inner = cv2.distanceTransform(solid, cv2.DIST_L2, 5)  # 그림 안쪽 칸마다 바깥 가장자리까지 거리(m)
    rim = ((solid > 0) & (inner <= HZ_RIM_M)).astype(np.uint8)
    near = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(HZ_RIM_M) + 1, 2 * int(HZ_RIM_M) + 1))
    out = []
    for h in doc.get("hazards") or []:
        ol = h.get("outline") or []
        if h.get("type") not in HZ_FIT_TYPES or len(ol) < 3:
            out.append(h)
            continue
        m = np.zeros((H, W), np.uint8)
        cv2.fillPoly(m, [np.round(np.array(ol, float) - [x0, z0]).astype(np.int32)], 1)
        new = m.copy()
        hit = False
        for bx0, bz0, bx1, bz1 in boxes:
            u0, u1 = max(0, int(bx0 - x0)), min(W, int(bx1 - x0) + 1)
            v0, v1 = max(0, int(bz0 - z0)), min(H, int(bz1 - z0) + 1)
            if u1 <= u0 or v1 <= v0 or not m[v0:v1, u0:u1].any():
                continue
            hit = True
            # 위험 영역 근처의 바깥 테두리 띠(영역이 어두운 바닥에서 끊겨 있어도 띠는 이어지게 영역을 조금 넓혀서 겹침)
            new[v0:v1, u0:u1] = cv2.dilate(m, near)[v0:v1, u0:u1] & rim[v0:v1, u0:u1]
        if not hit:
            out.append(h)
            continue
        new = cv2.morphologyEx(new, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        cs, hier = cv2.findContours(new, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hier is not None:  # 고리(구멍)는 구멍에서 바깥으로 2 칸 틈을 내 한 윤곽으로
            for i, c in enumerate(cs):
                if hier[0][i][3] < 0:
                    continue
                mo = cv2.moments(c)
                if not mo["m00"]:
                    continue
                cx, cy = int(mo["m10"] / mo["m00"]), int(mo["m01"] / mo["m00"])
                u = cx
                while u < W and not new[cy, u]:
                    u += 1
                while u < W and new[cy, u]:
                    new[max(0, cy - 1):cy + 1, u] = 0
                    u += 1
            cs, _ = cv2.findContours(new, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cs = sorted([c for c in cs if cv2.contourArea(c) >= HZ_FIT_MIN_M2], key=cv2.contourArea, reverse=True)
        for n, c in enumerate(cs):
            a = cv2.approxPolyDP(c, 1.0, True)
            if len(a) < 3:
                continue
            piece = np.zeros((H, W), np.uint8)
            cv2.fillPoly(piece, [c], 1)
            piece &= new
            dt = cv2.distanceTransform(piece, cv2.DIST_L2, 5)
            vy, vx = np.unravel_index(int(dt.argmax()), dt.shape)
            it = dict(h)
            it.update({"outline": [[round(x0 + float(q[0][0]), 1), round(z0 + float(q[0][1]), 1)] for q in a],
                       "p": [round(x0 + float(vx), 1), (h.get("p") or [0, 0.0, 0])[1], round(z0 + float(vy), 1)],
                       "k": str(h.get("k") or "") + (f"#r{n}" if n else "")})
            if n:
                it["nomark"] = True  # 표시(아이콘·이름표)는 가장 큰 조각에만
            out.append(it)
    doc["hazards"] = out
    return doc


def _fit_then_unify(doc: dict, slug: str) -> dict:
    fit_hazards_to_map(doc, slug)
    return rim_hazards(unify_hazards(doc), slug)


def _with_mode_extracts(m: dict, m_mode: dict) -> tuple[dict, int]:
    """일반 맵 자료에 그 모드 문서에만 있는 탈출구를 더한 사본과 더한 개수. 같은 탈출구 = 이름 키·진영이 같은 줄.
    같은 자리에 이름만 다른 줄(차량 탈출구 'Dorms V-Ex' ↔ 'UN Dorms V-Ex')은 그 모드의 줄로 바꾸고 옛 이름은 altNames 에 남긴다.
    나머지 일반 자료 줄은 그대로 둔다(좌표·조건을 손본 기록이 그 줄에 붙어 있다)."""
    rows = list(m.get("extracts") or [])
    have = {(e.get("name"), e.get("faction")) for e in rows}
    m_have = {(e.get("name"), e.get("faction")) for e in m_mode.get("extracts") or [] if isinstance(e, dict)}
    only = [e for e in m_mode.get("extracts") or [] if isinstance(e, dict) and (e.get("name"), e.get("faction")) not in have]
    for e in only:
        p = e.get("position") or {}
        twin = next((i for i, o in enumerate(rows) if o.get("faction") == e.get("faction") and (o.get("name"), o.get("faction")) not in m_have
                     and p.get("x") is not None and (o.get("position") or {}).get("x") is not None
                     and math.hypot(o["position"]["x"] - p["x"], o["position"].get("z", 0.0) - p.get("z", 0.0)) <= _EXTRACT_SAME_M), None)
        if twin is None:
            rows.append(e)
        else:
            rows[twin] = dict(e, altNames=list(e.get("altNames") or []) + list(rows[twin].get("altNames") or []) + [rows[twin].get("name")])
    return (dict(m, extracts=rows), len(only)) if only else (m, 0)


_SEASON_MAPS: list = []  # [일반 문서, 시즌 문서, 합친 맵들]


def _mode_maps(mode: str) -> dict:
    """그 모드의 맵 표({맵 id: 맵}). 시즌은 일반 맵 자료에 시즌에만 있는 탈출구를 얹은 것 — 전체 지도·탈출구 목록·화면 읽기가 같은 줄을 쓴다."""
    base = _doc("regular/maps") or {}
    maps = base.get("maps") or {}
    if mode != "pvp-season":
        return maps
    sdoc = _doc_soft("pvp-season/maps") or {}
    if not sdoc.get("maps"):
        return maps
    if not (_SEASON_MAPS and _SEASON_MAPS[0] is base and _SEASON_MAPS[1] is sdoc):
        by = {x.get("normalizedName"): x for x in sdoc["maps"].values() if isinstance(x, dict)}
        got = {k: _with_mode_extracts(m, by[m.get("normalizedName")])[0] if m.get("normalizedName") in by else m for k, m in maps.items()}
        _SEASON_MAPS[:] = [base, sdoc, got]
    return _SEASON_MAPS[2]


def _mode_loc(mode: str, lang: str) -> dict:
    """맵 이름 번역표. 시즌은 일반 번역에 없는 이름만 시즌 번역으로 채운다."""
    loc = _doc(f"regular/maps_{lang}") or _doc("regular/maps_en") or {}
    return {**(_doc_soft(f"pvp-season/maps_{lang}") or _doc_soft("pvp-season/maps_en") or {}), **loc} if mode == "pvp-season" else loc


def _same_place(rows: list, pos: dict, faction: str) -> Optional[dict]:
    """우리 표에 손으로 더한 차량 탈출구 자리(대략)에 지도 자료의 차량 탈출구가 이미 있으면 그 줄."""
    for e in rows:
        p = e.get("p") or [e.get("x"), 0, e.get("z")]
        if "V-Ex" in (e.get("en") or "") and e.get("faction") == faction and p[0] is not None and math.hypot(p[0] - pos["x"], p[2] - pos["z"]) <= 30.0:
            return e
    return None


def map_features(slug: str, lang: str = "ko", mode: str = "regular") -> Optional[dict]:
    """전체 지도용 정적 좌표 문서(맵·언어·모드별 캐시). 없는 맵이면 None.
    mode="pve" 면 보스·광신도만 PVE 자료로 바꾼다(PVE 자료에만 있는 보스·다른 확률:
    시내 콜론타이 75%·카반 75% vs PVP 카반 60%). 좌표·탈출구 등은 모드와 상관없이 같아 일반 자료 그대로."""
    slug = EVENT_MAPS.get(slug, slug)
    pve = mode == "pve"
    season = mode == "pvp-season"
    key = (slug, lang, mode if (pve or season) else "")
    with _data_lock:
        hit = _map_cache.get(key)
        if hit and time.time() - hit[0] < _DATA_TTL:
            return hit[1]
    missed0 = _missed_mark()
    maps = (_doc("regular/maps") or {}).get("maps") or {}
    m = next((x for x in maps.values() if x.get("normalizedName") == slug), None)
    # PVE·시즌 문서의 같은 맵 — 보스 목록·확률은 그쪽 것, 시즌은 그 모드에만 있는 탈출구도 더한다
    mode_doc = _doc_soft if season else _doc  # 시즌 문서는 시즌 사이에 내려갈 수 있다 — 못 받아도 일반 자료로 지도를 그린다
    m_mode = (next((x for x in ((mode_doc(f"{mode}/maps") or {}).get("maps") or {}).values() if x.get("normalizedName") == slug), None)
              if (pve or season) else None)
    if not m and season:
        m = m_mode  # 시즌 문서에만 있는 맵
    if not m:
        return None
    loc_maps = _doc(f"regular/maps_{lang}") or _doc("regular/maps_en") or {}
    loc_en = _doc("regular/maps_en") or {}
    if season and m_mode:
        m, only = _with_mode_extracts(m, m_mode)
        if only or m is m_mode:
            loc_maps, loc_en = _mode_loc(mode, lang), _mode_loc(mode, "en")
    doc = compact_map_features(m, loc_maps, loc_en, lang)  # 탈출구 이름은 게임 표기 그대로 · 손으로 고친 이름은 그 뒤 apply_map_user 가 덮음
    # tarkov.dev 에 없지만 게임에 있는 탈출구(우리 표에 근거·좌표를 적어 더한 줄, 확인한 모드에서만 — 등대 V-Ex = PvE)
    have = {extract_current.norm(e.get("en")) for e in doc.get("extracts") or []}
    for ex in extract_current.extra_extracts(slug, mode):
        if extract_current.norm(ex["name"]) not in have and not _same_place(doc.get("extracts") or [], ex["position"], ex["faction"]):
            p_ = ex["position"]
            doc.setdefault("extracts", []).append({"name": ex["name"], "en": ex["name"], "p": [p_["x"], p_["y"], p_["z"]],
                                                   "faction": ex["faction"], "switch": False, "outline": []})
    if m_mode and m_mode is not m:
        # 요금·필요 물건은 모드마다 다르다(같은 차량 탈출구가 일반은 루블, 시즌은 유로) → 그 모드 문서에 적힌 값으로 바꾼다
        base = MAP_BASE.get(slug, slug)

        def _ekey(en):
            return extract_current.lookup(base, en)[2] or extract_current.norm(en)

        gives: dict = {}
        for e in m_mode.get("extracts") or []:
            if isinstance(e, dict):  # 같은 탈출구가 두 줄이면 값이 적힌 줄을 쓴다
                k_ = _ekey(_loc(loc_en or {}, e.get("name"), e.get("name")))
                gives[k_] = gives.get(k_) or _extract_give(e, lang)
        for ex in doc.get("extracts") or []:
            k_ = _ekey(ex.get("en"))
            if k_ in gives:
                rest = {a_: b_ for a_, b_ in (ex.get("rules") or {}).items() if a_ not in ("pay", "need")}
                rest.update(gives[k_] or {})
                if rest:
                    ex["rules"] = rest
                else:
                    ex.pop("rules", None)
    if not season:
        _drop_season_names(doc.get("extracts") or [], MAP_BASE.get(slug, slug))
    if season:  # 시즌에만 걸리는 탈출구 조건(자료에 적힌 것만)
        s_base = MAP_BASE.get(slug, slug)
        _merge_season_same(doc.get("extracts") or [], s_base)
        for ex in doc.get("extracts") or []:
            # 자료의 영어 이름이 바뀐 탈출구는 표의 이름으로도 찾는다
            r = extract_current.season_rule_for(MAP_BASE.get(slug, slug), ex.get("en"))
            if r:
                ex["rules"] = {**(ex.get("rules") or {}), **r}
    if m_mode and m_mode is not m and m_mode.get("bosses"):
        src = dict(m, bosses=m_mode["bosses"], _season=season)  # 구역 좌표·이름표는 일반 자료(같은 맵), 보스 목록·확률만 그 모드 것
        doc["bosses"] = boss_zones(src, loc_maps, loc_en)
        doc["cultists"] = boss_zones(src, loc_maps, loc_en, cult=True)
    li = {"ko": 0, "ru": 2}.get(lang, 1)
    for z in (doc.get("bosses") or []) + (doc.get("cultists") or []):  # 언어 자료에 없는 구역은 이름이 내부 코드로 남는다(ZoneClimova) → 우리 구역 이름표로.
        if z.get("name") in map_labels.ZONE_NAMES:  # 손으로 저장한 구역(boss_user.json)은 PVP 에서도 나오므로 모드와 상관없이
            z["name"] = map_labels.ZONE_NAMES[z["name"]][li]
    c_ref, c_note = CULTISTS_FROM.get(slug) or (None, None)
    if c_ref and not doc.get("cultists"):
        m_c = next((x for x in maps.values() if x.get("normalizedName") == c_ref), None)
        if m_c and (pve or season):  # 확률은 모드별 자료로(구역 좌표는 일반 자료)
            m_cp = next((x for x in ((mode_doc(f"{mode}/maps") or {}).get("maps") or {}).values() if x.get("normalizedName") == c_ref), None)
            if m_cp and m_cp.get("bosses"):
                m_c = dict(m_c, bosses=m_cp["bosses"])
        if m_c:
            doc["cultists"] = [dict(z, note=c_note) for z in boss_zones(m_c, loc_maps, _doc("regular/maps_en") or {}, cult=True)]
    hz_ref = HAZARDS_SAME_AS.get(slug)
    if hz_ref:
        m_ref = next((x for x in maps.values() if x.get("normalizedName") == hz_ref), None)
        if m_ref:
            doc["hazards"] = compact_map_features(m_ref, loc_maps, _doc("regular/maps_en") or {}, lang)["hazards"]
        else:
            hz_ref = None
    annotate_locks(doc, lang)
    annotate_loot(doc, loc_maps, _doc("regular/maps_en") or {})
    doc["zones"] = map_labels.zone_labels(m, lang)  # 구역 이름표(스폰 구역 코드에 붙인 우리 이름)
    for h in doc.get("hazards") or []:  # 맵 밖 저격 구역 이름(게임 자료엔 없는 우리 말) — 고침 기록에 label 이 있으면 아래에서 덮음
        if h.get("type") == "border":
            h["name"] = BORDER_NAME.get(lang, BORDER_NAME["en"])
    # 언어 자료에 이름이 없는 보스(파르티잔 — ko·ru 자료에 없어 영어로 나옴)
    apply_map_user(doc, slug, lang)  # 손으로 고친 탈출구·환승·위험 구역(data/map_user.json)
    if not QA_RAW_HAZARDS:  # 지도 편집 화면은 항목별로 고쳐야 하므로 합치기·잘라 맞추기 전 그대로(합친 키로는 고침 기록이 안 붙는다)
        merge_hazards(doc, slug, lang)  # 겹치는 같은 종류 위험 구역은 한 영역·이름표 하나로
        _fit_then_unify(doc, hz_ref or slug)  # 맵 밖·지뢰 구역은 지도 그림 경계로 자르고 그림 끝까지 채움
        apply_hazard_paint(doc, hz_ref or slug)  # 붓으로 덧칠·지운 곳을 그 위에 얹는다(data/hazard_paint.json)
    fallback_names(doc, lang)
    if _missed_since(missed0):  # 뒤로 미룬 문서가 있으면 이번 결과는 캐시하지 않는다(6시간 동안 빈 채로 굳지 않게)
        return doc
    with _data_lock:
        _map_cache[key] = (time.time(), doc)
    return doc
# ── 열쇠 '나오는 곳' ── 맵 문서 lootLoose = 바닥 루팅이 나올 수 있는 자리와 그 자리에 나오는 아이템 id 들.
# regular·pve 문서의 lootLoose 가 모든 맵에서 같아 이미 받는 regular 문서만 쓴다.
# 변형 맵(밤 공장·어두운 연구소 등)은 같은 지형이라 본 맵(MAP_BASE)으로 합치고, 같은 자리(0.5m 안)는 하나로 센다.
_spawn_cache: dict = {}
# '열쇠 무더기' 지점: 한 자리에 후보 열쇠가 이만큼 이상이면 그 열쇠들의 전용 스폰 자리로 치지 않는다 — 안 그러면
# 기숙사 114호 열쇠가 시내의 '열쇠 63~81종' 자리로 찍힌다. 열쇠 지점은 1~4종·5~15종
# ·45종 이상으로 경계가 뚜렷하다. 가이드 사이트와 같은 값.
KEY_PILE_MIN = 20


def key_ids_of(items_doc: dict) -> set[str]:
    """tarkov.dev items 문서에서 열쇠(types 에 'keys') id 들."""
    out = set()
    for iid, it in (items_doc or {}).items():
        types = it.get("types") or []
        if "keys" in (types if isinstance(types, list) else str(types)):
            out.add(iid)
    return out


def build_spawn_index(maps_doc: dict, key_ids: Optional[set] = None, piles: Optional[dict] = None) -> dict[str, dict[str, list[list[float]]]]:
    """아이템 id → {본 맵 slug: [[x, y, z], …]}. key_ids 를 주면 열쇠 무더기 지점(KEY_PILE_MIN 종 이상)의 열쇠는 뺀다.
    piles 를 주면 뺀 것(열쇠 id → 무더기 지점들)을 거기에 모은다 — 전용 자리가 하나도 없는 열쇠에 대신 보여 줄 자리."""
    out: dict[str, dict[str, list[list[float]]]] = {}
    seen: set[tuple] = set()
    for m in maps_doc.values():
        slug = m.get("normalizedName") or ""
        base = EVENT_MAPS.get(slug) or MAP_BASE.get(slug, slug)
        for spot in m.get("lootLoose") or []:
            pos = spot.get("position") or {}
            try:
                p = [round(float(pos["x"]), 2), round(float(pos["y"]), 2), round(float(pos["z"]), 2)]
            except (KeyError, TypeError, ValueError):
                continue
            ids = [i for i in spot.get("items") or [] if isinstance(i, str)]
            pile = key_ids is not None and sum(1 for i in set(ids) if i in key_ids) >= KEY_PILE_MIN
            for iid in ids:
                dest = out
                if pile and iid in key_ids:
                    if piles is None:
                        continue  # 열쇠 무더기 — 열쇠가 아닌 아이템은 그대로 둔다
                    dest = piles
                k = (dest is out, iid, base, round(p[0] * 2), round(p[1] * 2), round(p[2] * 2))
                if k in seen:
                    continue
                seen.add(k)
                dest.setdefault(iid, {}).setdefault(base, []).append(p)
    return out


def spawn_piles() -> dict[str, dict[str, list[list[float]]]]:
    """열쇠 id → 열쇠 무더기 지점들. spawn_index 와 같이 만들어 둔다."""
    spawn_index()
    with _data_lock:
        hit = _spawn_cache.get("piles")
    return hit or {}


def spawn_index() -> dict[str, dict[str, list[list[float]]]]:
    maps = (_doc("regular/maps") or {}).get("maps") or {}
    with _data_lock:
        hit = _spawn_cache.get("idx")
        if hit and hit[0] is maps:
            return hit[1]
    piles: dict = {}
    idx = build_spawn_index(maps, key_ids_of((_doc("regular/items") or {}).get("items") or {}), piles)
    with _data_lock:
        _spawn_cache["idx"] = (maps, idx)
        _spawn_cache["piles"] = piles
    return idx


def is_key_item(item_id: str) -> Optional[bool]:
    """tarkov.dev items 문서의 types 에 'keys' 가 있으면 열쇠(열쇠 카드 포함). 문서를 못 받으면 None."""
    items = (_doc("regular/items") or {}).get("items") or {}
    it = items.get(item_id)
    if it is None:
        return None if not items else False
    types = it.get("types") or []
    return "keys" in (types if isinstance(types, list) else str(types))


# 직접 확인한 바닥 루팅 자리의 층(맵 층 범위로는 틀리게 나오는 곳) — 맵 → [(x, z, 반경 m, 아래 높이, 위 높이, 그림 층 id)].
# 시내 파인우드 호텔: 2층 바닥이 높이 약 5 m 인데 지도 '2층' 범위가 7.5~10 m 부터라 지상으로 판정된다.
# 215호 열쇠 자리(2층 엘리베이터 로비 안마 의자 옆).
SPAWN_FLOOR_FIX: dict = {
    "streets-of-tarkov": [(-40.8, 42.0, 3.0, 3.5, 8.0, "Second_Floor")],
}


def spawn_floor(map_slug: Optional[str], p: list) -> Optional[str]:
    """바닥 루팅 자리 하나의 확인된 층(그림 층 id). 보정표에 없으면 None — 화면이 지도 층 범위로 판정한다."""
    for x, z, r, y0, y1, g in SPAWN_FLOOR_FIX.get(map_slug or "") or []:
        if math.hypot(float(p[0]) - x, float(p[2]) - z) <= r and y0 <= float(p[1]) <= y1:
            return g
    return None


def spawn_rows(pts: list[list[float]], shot: Optional[dict], map_slug: Optional[str] = None) -> list[dict]:
    rows = []
    for p in pts:
        row = {"p": p, "dist": None, "rel": None, "dy": None, "floor": spawn_floor(map_slug, p)}
        if shot:
            dist, rel = relative(shot["x"], shot["z"], shot.get("heading"), p[0], p[2])
            row.update({"dist": round(dist, 1), "rel": None if rel is None else round(rel, 1), "dy": round(p[1] - shot["y"], 1)})
        rows.append(row)
    rows.sort(key=lambda r: (r["dist"] is None, r["dist"] or 0))
    return rows


def _recycle(paths: list[str]) -> int:
    """파일들을 Windows 휴지통으로(SHFileOperationW, FOF_ALLOWUNDO). 성공한 개수 반환. 비윈도우/실패 = 0."""
    if not paths or os.name != "nt":
        return 0
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort),
                        ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wintypes.LPCWSTR)]

        FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = "\0".join(os.path.abspath(p) for p in paths) + "\0\0"   # 이중 NUL 종료 목록
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if rc != 0 or op.fAnyOperationsAborted:
            log.warning(f"[radar] 휴지통 보내기 실패 rc={rc}")
            return 0
        return sum(1 for p in paths if not os.path.exists(p))
    except Exception as e:
        log.warning(f"[radar] 휴지통 보내기 예외: {e}")
        return 0


def _settings_path() -> Path:
    """사용자가 직접 고른 스크린샷 폴더 등 레이더 설정. 퀘스트 트래커와 같은 %LOCALAPPDATA%\\TarkovPriceOverlay."""
    from quest_tracker import _state_dir  # 순환 import 방지(quest_tracker는 radar를 모른다)
    return _state_dir() / "radar.json"


class RadarService:
    def __init__(self) -> None:
        self._shots = _ShotWatcher()
        self._logs = _LogMaps()
        self._clock = _RaidClock()  # 레이드 시계(output 로그)
        self._lock = threading.Lock()
        self._folder_override: Optional[Path] = None
        self._prune_keep: Optional[int] = None   # None=자동 정리 끔
        self._last_pruned_for: Optional[str] = None
        # 내 탈출구 — OCR 은 백그라운드 스레드(한 장 1.5~2초)라 상태 응답을 막지 않는다
        self._exfil_lock = threading.Lock()
        self._exfil_seen: set[str] = set()
        self._exfil_busy = False
        self._exfil_queue: list[tuple] = []  # 읽는 중에 들어온 스크린샷 — 건너뛰지 않고 차례로
        self._my_exits: Optional[dict] = None  # {"slug", "raid", "names": set[str]}
        self._load_settings()

    def _start_exfil_check(self, path: Path, slug: str, raid: Optional[float], lang: str = "en", hinted: bool = False) -> None:
        """hinted = 게임에서 O(탈출구 목록)를 누른 직후 찍은 사진 → 띠 판정 없이 바로 목록으로 읽는다.
        한 장 읽는 데 1.5~2초라, 읽는 중에 찍은 사진을 건너뛰면 레이드 시작에 연달아 찍을 때 목록 사진을 놓친다
        → 줄을 세워 차례로 읽는다(최대 20장)."""
        with self._exfil_lock:
            if path.name in self._exfil_seen:
                return
            self._exfil_seen.add(path.name)
            if len(self._exfil_queue) < 20:
                self._exfil_queue.append((path, slug, raid, lang, hinted))
            if self._exfil_busy:
                return
            self._exfil_busy = True

        def run() -> None:
            while True:
                with self._exfil_lock:
                    if not self._exfil_queue:
                        self._exfil_busy = False
                        return
                    # 가장 새 사진부터 — O 를 한 번만 누른 첫 장(탈출구 하나)을 먼저 읽으면 목록이 다 나온 다음 장이 늦는다
                    path_, slug_, raid_, lang_, hinted_ = self._exfil_queue.pop()
                try:
                    if not hinted_ and not exfil_banner(path_):
                        continue
                    mode_ = _mode_doc((getattr(self, "_qmode", None) or ("", "regular"))[1])
                    got = match_exfils(read_exfil_lines(path_, lang_), exfil_names(slug_, mode_), exfil_aliases(slug_, lang_, mode_))
                    log.info(f"[radar] 탈출구 목록 사진 {path_.name}{' (O 키 뒤)' if hinted_ else ''}: {slug_} 맞춤 {sorted(got)}")
                    if len(got) < 2:
                        continue  # 탈출구 안 '머무르십시오' 띠(하나만 보임) 등 — 목록으로 안 봄
                    with self._exfil_lock:
                        cur = self._my_exits
                        if cur and cur["slug"] == slug_ and cur["raid"] == raid_:
                            cur["names"] |= got
                        else:
                            self._my_exits = {"slug": slug_, "raid": raid_, "names": set(got)}
                except Exception as e:  # noqa: BLE001 — 사진·OCR 문제는 지도 전체를 막지 않는다
                    log.warning(f"[radar] 탈출구 목록 읽기 실패: {e!r}")
                    # 게임이 아직 PNG 를 쓰는 중(잘린 파일)일 수 있다 — 본 목록에서 빼 다음 확인 때 다시 읽는다(앱이 0.4초마다 묻는다)
                    with self._exfil_lock:
                        self._exfil_seen.discard(path_.name)

        threading.Thread(target=run, daemon=True, name="exfil-ocr").start()

    def my_exits(self, slug: Optional[str], raid: Optional[float]) -> Optional[list[str]]:
        with self._exfil_lock:
            me = self._my_exits
            if not me or not slug or me["slug"] != slug or (raid is not None and me["raid"] != raid):
                return None
            return sorted(me["names"])

    # ── 설정(스크린샷 폴더 직접 지정) ──
    def _load_settings(self) -> None:
        try:
            import json
            d = json.loads(_settings_path().read_text(encoding="utf-8-sig"))
            f = d.get("folder")
            if f and Path(f).is_dir():
                self._folder_override = Path(f)
            elif f:
                log.warning(f"[radar] 저장된 스크린샷 폴더가 없어져 자동 탐색으로 돌아감: {f}")
            pk = d.get("prune_keep")
            self._prune_keep = int(pk) if isinstance(pk, int) and pk > 0 else None
        except FileNotFoundError:
            pass
        except Exception as e:
            log.warning(f"[radar] 설정 읽기 실패(무시): {e}")

    def _save_settings(self) -> None:
        try:
            import json
            atomic_write_text(_settings_path(),
                json.dumps({"folder": str(self._folder_override) if self._folder_override else None,
                            "prune_keep": self._prune_keep}, ensure_ascii=False))
        except Exception as e:
            log.warning(f"[radar] 설정 저장 실패: {e}")

    # ── 자동 정리: 좌표 스크린샷은 장당 5~7MB라 레이더용으로 F2를 누르다 보면 하루 1GB를 넘긴다 ──
    # 좌표 패턴 파일만, 최신 N장을 남기고, **휴지통으로**(영구 삭제 안 함 — 되돌릴 수 있게).
    def set_prune(self, keep: Optional[int]) -> dict:
        """keep=None/0 → 끔. 양수면 좌표 스크린샷을 최신 keep장만 남긴다."""
        k = int(keep) if keep else 0
        if k < 0:
            raise ValueError("keep은 0 이상")
        with self._lock:
            self._prune_keep = k or None
            self._save_settings()
        return {"prune_keep": self._prune_keep}

    def _prune(self, folder: Path) -> int:
        """최신 N장 밖의 좌표 스크린샷을 휴지통으로. 지운 개수 반환. 실패하면 0(절대 영구 삭제로 폴백하지 않음)."""
        keep = self._prune_keep
        if not keep:
            return 0
        try:
            shots = []
            with os.scandir(folder) as it:
                for ent in it:
                    n = ent.name
                    if n.lower().endswith(SHOT_EXT) and "]_" in n and parse_shot_name(n):
                        try:
                            shots.append((ent.stat().st_mtime, ent.path))
                        except OSError:
                            pass
        except OSError:
            return 0
        if len(shots) <= keep:
            return 0
        shots.sort()
        victims = [p for _, p in shots[:-keep]]
        done = _recycle(victims)
        if done:
            log.info(f"[radar] 좌표 스크린샷 {done}장 휴지통으로(최신 {keep}장 유지)")
        return done

    def folder_info(self) -> dict:
        """현재 쓰는 폴더와 출처. auto = 자동 탐색 결과(없으면 None)."""
        auto = screenshots_dir()
        cur = self._folder_override or auto
        return {"folder": str(cur) if cur else None,
                "source": "manual" if self._folder_override else "auto",
                "auto": str(auto) if auto else None,
                "ok": bool(cur and cur.is_dir()),
                "prune_keep": self._prune_keep}

    def set_folder(self, path: str) -> dict:
        """빈 문자열이면 자동 탐색으로 되돌린다. 없는 폴더면 ValueError."""
        p = Path(path.strip().strip('"')).expanduser() if path and path.strip() else None
        if p is not None and not p.is_dir():
            raise ValueError(str(p))  # 문장은 화면(radarFolderInvalid, 4개 언어)이 붙인다
        with self._lock:
            self._folder_override = p
            self._shots = _ShotWatcher()  # 폴더가 바뀌었으니 '마지막 샷' 캐시를 버린다
            self._save_settings()
        return self.folder_info()

    # 스크린샷이 이보다 오래됐으면(그리고 사용자가 레이더를 직접 연 게 아니면) 지도 데이터를 받지 않는다.
    # 앱이 1초마다 부르는데, 레이더를 안 쓰는 사용자까지 9MB 지도 문서를 받게 할 이유가 없다.
    FRESH_SEC = 15 * 60

    def key_locks(self, item_id: str, lang: str = "ko", game_mode: str = "regular") -> dict:
        """시세로 조회한 아이템이 열쇠면, 지금 맵에서 그 열쇠로 여는 잠긴 문·트렁크(가까운 순, 내 위치 기준 거리·방향).
        열쇠가 아니거나 맵을 모르면 locks 가 빈 목록. 카드 한 줄 + 지도 강조에 쓴다."""
        st = self.state(lang, game_mode)
        mp, shot = st.get("map"), st.get("shot")
        if not mp or not item_id:
            return {"map": mp, "locks": []}
        doc = map_features(mp["id"], lang) or {}
        out = []
        for lk in doc.get("locks") or []:
            if lk.get("key") != item_id:
                continue
            p = lk["p"]
            row = {"p": p, "type": lk.get("type") or "door", "dist": None, "rel": None, "dy": None}
            if shot:
                dist, rel = relative(shot["x"], shot["z"], shot.get("heading"), p[0], p[2])
                row.update({"dist": round(dist, 1), "rel": None if rel is None else round(rel, 1), "dy": round(p[1] - shot["y"], 1)})
            out.append(row)
        out.sort(key=lambda r: (r["dist"] is None, r["dist"] or 0))
        return {"map": mp, "locks": out}

    def key_spawns(self, item_id: str, lang: str = "ko", game_mode: str = "regular", map_slug: Optional[str] = None) -> dict:
        """열쇠가 바닥에 나올 수 있는 자리(매번 나오진 않음). 지금 맵(또는 map_slug)의 자리는 가까운 순 + 다른 맵별 개수.
        열쇠가 아니면 reason='not_key', 열쇠인데 좌표가 없으면 reason='no_coords'(상자·재킷 안에서만 나오는 열쇠 등).
        pile=True 면 그 자리들은 전용 자리가 아니라 여러 열쇠가 섞여 나오는 지점이다."""
        res: dict = {"item_id": item_id, "map": None, "spawns": [], "others": [], "total": 0, "reason": None}
        if not item_id:
            res["reason"] = "no_item"
            return res
        try:
            key = is_key_item(item_id)
            idx = spawn_index()
        except Exception as e:  # noqa: BLE001
            res["reason"] = "no_data"
            res["error"] = str(e)[:200]
            return res
        if key is False:
            res["reason"] = "not_key"
            return res
        try:  # 지도 점 옆에 적을 짧은 이름 — 게임 아이콘에 찍힌 글자와 같은 영문 shortName('Dorm 220')
            it = ((_doc("regular/items") or {}).get("items") or {}).get(item_id) or {}
            res["short"] = _loc(_doc("regular/items_en") or {}, it.get("shortName")) or None
        except Exception:  # noqa: BLE001
            res["short"] = None
        per_map = idx.get(item_id) or {}
        if not per_map and key:
            # 전용 자리가 하나도 없는 열쇠 — 여러 열쇠 중 하나가 나오는 무더기 지점이라도 알려 준다(화면은 그렇게 적는다)
            per_map = spawn_piles().get(item_id) or {}
            res["pile"] = bool(per_map)
        res["total"] = sum(len(v) for v in per_map.values())
        if not per_map:
            res["reason"] = "no_coords" if key else "no_data"
            return res
        st = self.state(lang, game_mode)
        shot = st.get("shot")
        mp = st.get("map")
        if map_slug:
            base_of = lambda s: EVENT_MAPS.get(s) or MAP_BASE.get(s, s)  # noqa: E731
            if not (mp and mp.get("id") and base_of(mp["id"]) == base_of(map_slug)):
                shot = None  # 다른 맵을 보는 중 — 내 위치와 무관
            mp = {"id": map_slug, "name": map_slug}
        cur = None
        if mp and mp.get("id"):
            cur = EVENT_MAPS.get(mp["id"]) or MAP_BASE.get(mp["id"], mp["id"])
            res["map"] = mp
            res["spawns"] = spawn_rows(per_map.get(cur) or [], shot, cur)
        loc_maps = _doc(f"regular/maps_{lang}") or _doc("regular/maps_en") or {}
        loc_en = _doc("regular/maps_en") or {}
        names = {m.get("normalizedName"): _disp_name(loc_maps, loc_en, m.get("name"))
                 for m in ((_doc("regular/maps") or {}).get("maps") or {}).values()}
        if res["map"] and res["map"].get("name") == res["map"].get("id"):
            res["map"]["name"] = names.get(res["map"]["id"]) or res["map"]["id"]
        res["others"] = sorted(({"id": s, "name": names.get(s) or s, "n": len(v)} for s, v in per_map.items() if s != cur),
                               key=lambda r: -r["n"])
        return res

    def _quest_mode(self, game_mode: str) -> str:
        """지도 밖 퀘스트 계산(파티 같이 할 맵 추천)도 지도와 같은 '지금 하는 게임의 모드'로 —
        지도 상태(state)가 마지막으로 정한 모드를 쓴다(로그를 다시 읽지 않음). 화면이 보낸 설정 모드가 그때와 다르면 설정 그대로."""
        q = getattr(self, "_qmode", None)
        return q[1] if q and q[0] == game_mode else game_mode

    # ── 파티원 진행 퀘스트로 '같이 할 맵' 추천 ──
    def my_map_quests(self, game_mode: str = "regular") -> dict:
        """내 진행 중 퀘스트 중 지도 목표가 있는 것만(파티에 보낼 목록 — 맵 추천에 쓸 수 없는 퀘스트는 안 보낸다). {m, s}."""
        game_mode = self._quest_mode(game_mode)  # 지도와 같은 모드
        jmode = _mode_doc(game_mode)
        # 파티 Worker·앱(partyQuests.cleanList)은 모드를 regular·pve 만 받는다 — 시즌(pvp-season)을 그대로 보내면
        # 목록이 버려져 '같이 할 맵'이 시즌에선 늘 빈 칸이 된다. 시즌은 PvP 라 regular 로 보낸다(시즌·일반은 같은 파티로 못 들어간다고 봄 — 추정)
        pm = "pve" if jmode == "pve" else "regular"
        try:
            import quest_tracker as qt
            st = qt.get_tracker().all_status(game_mode)
            active = sorted({qid for qid, s in st.items() if s == "started"} | manual_live(game_mode, st))  # 손 표시도
            maps_doc = (_doc("regular/maps") or {}).get("maps") or {}
            tasks = all_tasks(_jdoc(jmode, "tasks") or {})
        except Exception:  # noqa: BLE001
            return {"m": pm, "s": []}
        ids = [tid for tid in active if tid in tasks and task_points(maps_doc, tasks[tid])]
        return {"m": pm, "s": ids[:PARTY_Q_MAX]}

    def party_quests(self, members: list, lang: str = "ko", game_mode: str = "regular", top: int = 3) -> dict:
        """members = [{mid, s: [퀘스트 id]}](같은 모드 파티원만 — 앱이 거른다) + 나 → 맵 추천 상위 top 개.
        {maps: [{id, name, shared, full, people, quests: [이름 ≤3]}], members: 비교한 사람 수(나 포함)}"""
        game_mode = self._quest_mode(game_mode)  # 지도와 같은 모드
        jmode = _mode_doc(game_mode)
        mine = self.my_map_quests(game_mode)["s"]
        lists: dict = {"me": set(mine)}
        for m in (members or [])[:5]:
            mid = str((m or {}).get("mid") or "")[:40]
            if mid and mid != "me":
                lists[mid] = {x for x in ((m or {}).get("s") or [])[:PARTY_Q_MAX] if isinstance(x, str)}
        try:
            maps_doc = (_doc("regular/maps") or {}).get("maps") or {}
            tasks = all_tasks(_jdoc(jmode, "tasks") or {})
            loc_maps = _doc(f"regular/maps_{lang}") or _doc("regular/maps_en") or {}
            loc_tasks = _jdoc(jmode, f"tasks_{lang}") or {}
            if lang == "ko":
                loc_tasks = quest_ko.overlay(loc_tasks)
        except Exception:  # noqa: BLE001
            return {"maps": [], "members": len(lists)}
        by_slug = {m.get("normalizedName"): m for m in maps_doc.values()}
        rows = []
        for r in party_map_scores(maps_doc, tasks, lists)[:max(1, top)]:
            names = [re.sub(r"\s*\[(?:PVP|PVE) ZONE\]\s*$", "", _loc(loc_tasks, (tasks.get(t) or {}).get("name"), (tasks.get(t) or {}).get("name")) or "")
                     for t in r["tasks"][:3]]
            rows.append({"id": r["map"], "name": _loc(loc_maps, (by_slug.get(r["map"]) or {}).get("name"), r["map"]),
                         "shared": r["shared"], "full": r["full"], "people": r["people"], "quests": [n for n in names if n]})
        return {"maps": rows, "members": len(lists)}

    # ── 파티원만 하는 퀘스트를 내 지도에도 ──
    def set_party_show(self, pm: str, members: list, sig: str = "") -> dict:
        """지도에 같이 그릴 파티원 퀘스트를 기억한다(앱이 파티 목록이 바뀔 때 보낸다, 빈 목록 = 지움). 파일에 남기지 않는다.
        members = [{mid, s: [퀘스트 id]}] — 같은 모드 파티원만(앱이 거른다). pm = 'regular' | 'pve'."""
        count: dict[str, int] = {}
        for m in (members or [])[:5]:
            if not isinstance(m, dict) or not isinstance(m.get("s"), list):
                continue
            for q in {x for x in m["s"][:PARTY_Q_MAX] if isinstance(x, str)}:
                count[q] = count.get(q, 0) + 1
        self._party_show = {"pm": "pve" if pm == "pve" else "regular", "ids": count, "sig": str(sig or "")[:80]} if count else None
        return {"ok": True, "n": len(count), "sig": self.party_show_sig()}

    def party_show_sig(self) -> str:
        p = getattr(self, "_party_show", None)
        return p["sig"] if p else ""

    def _party_show_ids(self, jmode: str) -> dict:
        """지금 지도 모드와 같은 모드로 받은 파티원 퀘스트 {id: 사람 수}."""
        p = getattr(self, "_party_show", None)
        return dict(p["ids"]) if p and p["pm"] == ("pve" if jmode == "pve" else "regular") else {}

    def state(self, lang: str = "ko", game_mode: str = "regular", map_override: Optional[str] = None,
              full: bool = False, story: Optional[str] = None, game_lang: Optional[str] = None,
              o_at: Optional[float] = None) -> dict:
        """lang = 앱 UI 언어(이름·문구), game_lang = 게임 클라이언트 언어(탈출구 목록 사진 OCR 에 — 없으면 lang)."""
        _tl.defer = True  # 잠금 안에서는 지도 문서를 기다리지 않는다(_doc 이 뒤에서 받음)
        try:
            return self._state_locked(lang, game_mode, map_override, full, story, game_lang, o_at)
        finally:
            _tl.defer = False

    def _state_locked(self, lang: str, game_mode: str, map_override: Optional[str], full: bool, story: Optional[str],
                      game_lang: Optional[str], o_at: Optional[float]) -> dict:
        with self._lock:
            folder = self._folder_override or screenshots_dir()
            res: dict = {"folder": str(folder) if folder else None,
                         "folder_source": "manual" if self._folder_override else "auto",
                         "shot": None, "map": None,
                         "map_source": None, "preset": None, "targets": [], "maps": []}
            shot = self._shots.latest(folder) if folder else None
            # 새 스크린샷이 들어올 때만 한 번 정리(1초 폴링마다 폴더를 다시 훑지 않게)
            if shot and self._prune_keep and shot["name"] != self._last_pruned_for:
                self._last_pruned_for = shot["name"]
                self._prune(folder)
            if shot:
                shot = dict(shot)
                shot["heading"] = heading_deg(shot["qx"], shot["qy"], shot["qz"], shot["qw"])
                res["shot"] = {"id": shot["name"], "ts": shot["ts"], "age": round(time.time() - shot["ts"], 1),
                               "x": shot["x"], "y": shot["y"], "z": shot["z"], "heading": shot["heading"]}
            # 맵: 수동 선택 > 로그
            slug = map_override or None
            source = "manual" if slug else None
            raid_ts: Optional[float] = None  # 이번 레이드 로딩 시각(로그) — 내 탈출구 기억 열쇠
            pex_raw: list[str] = []  # 이번 판에 PMC 에게 열린 스캐브 탈출구(내부 이름)
            pre_raid = False  # 새 레이드 로딩 중·첫 스크린샷 전 — 맵만 알고 내 위치는 아직 모른다
            folders: list = []
            try:
                import quest_tracker as qt
                tr = qt.get_tracker()
                inst = tr._effective_install_path()
                folders = qt._list_log_folders(inst)[-3:] if inst else []
                evs = self._logs.events(folders)  # 파일 크기가 그대로면 다시 안 읽는다(0.4초 폴링도 가볍다)
                rs = _game_alive.apply(self._logs.raid_state(folders))  # 레이드 중/끝 — 가벼운 응답에도(앱이 레이드 끝에 미니맵을 숨긴다)
                if rs:
                    res["raid"] = rs
                rc = raid_clock_for(self._clock.latest(Path(folders[-1]) if folders else None), rs, time.time())
                pex_raw = pmc_scav_exits_for(self._clock.pex, rs)
                if rc:
                    res["raid_clock"] = rc  # 레이드 시계 — 가벼운 응답에도(앱이 1초마다 줄이며 그린다)
                now = time.time()
                nxt = loading_after(evs, shot["ts"] if shot else None, now)
                if nxt:
                    # 가벼운 응답에도 싣는다 — 앱이 이 시각이 바뀌면 지도를 조용히 미리 받아 둔다
                    res["loading"] = {"map": EVENT_MAPS.get(nxt[2], nxt[2]), "ts": nxt[0]}
                if not slug and nxt:
                    # 마지막 스크린샷은 지난 레이드 것 → 빼고(내 위치·파티 위치 전송이 지난 맵 좌표를 쓰지 않게) 맵만
                    pre_raid = True
                    shot = None
                    res["shot"] = None
                    res["pre_raid"] = True
                    slug, raid_ts = nxt[2], nxt[0]
                    res["raid_ts"] = raid_ts
                    res["preset"] = nxt[1]
                    source = "log"
                    side = raid_side_at(self._logs.sides(folders), now, since=raid_ts)  # 레이드 진영 줄은 로딩 뒷부분에 찍힌다
                    if side:
                        res["raid_side"] = side
                elif not slug and shot:
                    ev = map_event_at(evs, shot["ts"])
                    slug, preset = ((ev[2] or None), ev[1]) if ev else (None, None)
                    raid_ts = ev[0] if ev else None
                    side = raid_side_at(self._logs.sides(folders), shot["ts"], since=raid_ts)
                    if side:
                        res["raid_side"] = side  # 이번 레이드 PMC/스캐브 — 앱이 탈출구 칩을 자동으로 맞춘다
                    if raid_ts is not None:
                        res["raid_ts"] = raid_ts
                    res["preset"] = preset
                    source = "log" if slug else None
            except Exception as e:  # 로그를 못 읽어도 레이더는 수동 선택으로 쓸 수 있다
                log.warning(f"[radar] 로그 맵 판정 실패: {e}")
            if not slug and res.get("preset") and map_from_preset(res["preset"]) is None:
                res["unknown_preset"] = res["preset"]  # 처음 보는 맵 이름 — 앱이 '새 맵일 수 있음'으로 안내하고 통계에 이름을 남긴다
            if slug in EVENT_MAPS:  # 이벤트 변형은 데이터가 비어 있어 일반 맵으로(이름·대상·지도 전부)
                slug = EVENT_MAPS[slug]
            if map_override and slug and not pre_raid and browse_only(
                    slug, shot, (lambda: map_event_at(evs, shot["ts"])) if shot else None, time.time()):
                # 맵을 직접 골랐는데 쓸 스크린샷이 없다 — 내 위치 없이 그 맵만 보여 준다(레이드 로딩 때와 같은 모양)
                pre_raid = True
                shot = None
                res["shot"] = None
                res["pre_raid"] = True
                res["browse"] = True
            if shot and slug and folder:
                # O(탈출구 목록)를 누르고 15초 안에 찍은 사진은 띠 판정 없이 목록으로
                hinted = bool(o_at) and -1.0 <= shot["ts"] - float(o_at) <= 15.0
                self._start_exfil_check(Path(folder) / shot["name"], slug, raid_ts, game_lang or lang, hinted)  # 탈출구 목록 사진이면 백그라운드 OCR
            # 지도 퀘스트는 '지금 하는 게임의 모드'를 따른다(앱 설정 모드가 실제로 하는 모드와 다르면 진행 중 퀘스트를 못 찾는다,
            # 시즌 포함). 가장 새 로그 폴더가 지금 켜진 게임이면 그 폴더의 마지막 모드 구간,
            # 아니면 앱 설정. 시세 등 다른 것은 그대로 설정 모드.
            mine = self.my_exits(slug, raid_ts)
            if mine:
                res["my_exits"] = mine  # 가벼운 응답에도 — 앱이 읽기가 끝난 순간을 알고 지도를 다시 받는다
            if pex_raw and slug:
                names = pmc_scav_exit_names(slug, pex_raw)
                if names:
                    res["pmc_scav_exits"] = names  # 이번 판에 PMC 도 쓸 수 있는 스캐브 탈출구(영어 원문 이름)
            qmode, qsrc = game_mode, "setting"
            try:
                import quest_tracker as qt
                if folders:
                    m = _live_log_mode(qt, Path(folders[-1]))
                    if m in ("pvp", "pve", "season"):
                        qmode, qsrc = {"pvp": "regular", "pve": "pve", "season": "pvp-season"}[m], "log"
            except Exception:  # noqa: BLE001 — 못 읽으면 설정 모드
                pass
            res["setting_mode"] = game_mode  # 앱이 보낸 설정 모드(지도 퀘스트 모드와 비교해 안내)
            res["quest_mode"] = qmode
            res["quest_mode_source"] = qsrc
            game_mode = qmode  # 아래 퀘스트 계산(진행 중·스토리·열쇠)은 이 모드로
            self._qmode = (res["setting_mode"], qmode)  # 파티 같이 할 맵 추천도 같은 모드로(_quest_mode)
            jmode = _mode_doc(game_mode)
            fresh = bool(shot) and (time.time() - shot["ts"]) < self.FRESH_SEC  # 레이드 시작 전(pre_raid)은 앱이 full 로 받는다
            if not (full or fresh or map_override):
                res["light"] = True  # 가벼운 응답 — 새 스크린샷 감지용
                return res
            try:
                maps_doc = (_doc("regular/maps") or {}).get("maps") or {}
                loc_maps = _doc(f"regular/maps_{lang}") or _doc("regular/maps_en") or {}
            except Exception as e:
                res["error"] = f"지도 데이터를 받지 못했습니다: {e}"
                return res
            res["maps"] = sorted(
                ({"id": mm.get("normalizedName"), "name": _loc(loc_maps, mm.get("name"), NEW_MAP_NAMES.get(mm.get("normalizedName"), mm.get("normalizedName")))}
                 for mm in maps_doc.values()
                 if mm.get("normalizedName") != "ground-zero-tutorial" and mm.get("normalizedName") not in EVENT_MAPS and mm.get("normalizedName") not in MAP_LIST_HIDE),
                key=lambda x: x["name"] or "")
            try:
                loc_story = _jdoc(jmode, f"tasks_{lang}") or {}
                if lang == "ko":
                    loc_story = quest_ko.overlay(loc_story)
                loc_story = with_story_loc(loc_story, lang)
            except Exception:
                loc_story = {}
            res["story_chapters"] = story_chapters(loc_story)
            if slug:
                mm = next((x for x in maps_doc.values() if x.get("normalizedName") == slug), None)
                # rot = tarkov.dev 지도 그림 기준 기본 회전(coordinateRotation) — 지도 탭·고정 레이더가 그 지도와 같은 방향으로 보이게
                res["map"] = {"id": slug, "name": _loc(loc_maps, (mm or {}).get("name"), NEW_MAP_NAMES.get(slug, slug)),
                              "rot": (map_image_meta(slug) or {}).get("rot", 0)}
                res["map_source"] = source
                mine = self.my_exits(slug, raid_ts)
                if mine:
                    res["my_exits"] = mine  # 이번 레이드 내 탈출구(영어 원문 이름) — 앱이 지도에서 이것만 보인다
                    if "raid_side" not in res:
                        side = side_from_exits(slug, mine)  # 로그에 진영 줄이 없으면(PVE 대부분) 내 탈출구로
                        if side:
                            res["raid_side"] = side
                            res["raid_side_source"] = "exits"
            if slug and (shot or pre_raid):
                # 레이드 시작 전엔 내 위치가 없다 — 원점 기준으로 계산하고 거리·방향·높이 차는 뺀다(지도는 좌표 x·z 로 찍는다)
                pose = shot or {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None}
                active: set[str] = set()
                st: dict = {}
                tracker_ok = False
                try:
                    import quest_tracker as qt
                    st = qt.get_tracker().all_status(game_mode)  # 'regular'·'pve'·'pvp-season' 그대로 받는다
                    active = {qid for qid, s in st.items() if s == "started"}
                    tracker_ok = True
                except Exception:
                    pass
                # 손으로 '진행 중' 표시한 퀘스트(manual_quests.py)를 더한다. 로그에 완료·실패가 온 것은 빼고 앱에 알려 지우게 한다
                try:
                    import manual_quests
                    import quest_tracker as qt

                    mk = qt._normalize_request_mode(game_mode)
                    man = manual_quests.get(mk)
                    resolved = {q for q in man if st.get(q) in ("completed", "failed")}
                    live = man - resolved
                    if resolved:
                        res["manual_resolved"] = {mk: sorted(resolved)}
                    if live:
                        res["manual_started"] = sorted(live)
                    active |= live
                except Exception:  # noqa: BLE001
                    pass
                try:
                    tasks_doc = _jdoc(jmode, "tasks") or {}
                    loc_tasks = _jdoc(jmode, f"tasks_{lang}") or {}
                    if lang == "ko":
                        loc_tasks = quest_ko.overlay(loc_tasks)  # 영어로 남은 퀘스트 이름·목표를 한국어 보정 표로
                    loc_tasks = with_story_loc(loc_tasks, lang)  # 스토리 목표·챕터 이름(번역표에 없음)
                except Exception:
                    tasks_doc, loc_tasks = {}, {}
                try:
                    key_names = quest_key_names(jmode, lang, all_tasks(tasks_doc)) if active or self._party_show_ids(jmode) else {}
                except Exception:
                    key_names = {}
                try:
                    # 추적기가 실패했거나 퀘스트 자료를 못 읽은 응답은 싣지 않는다 — 빈 목록을 보내면 화면이
                    # '진행 중 퀘스트 없음'으로 받아 자동 열쇠와 손으로 끈 기록을 지운다(싣지 않으면 화면은 지난 목록 유지)
                    if tracker_ok and all_tasks(tasks_doc):
                        res["quest_keys"] = quest_key_ids(all_tasks(tasks_doc), active)  # 진행 중 퀘스트에 필요한 열쇠 → 앱 '내 열쇠' 자동
                        res["quest_keys_optional"] = quest_key_optional(active, lang, all_tasks(tasks_doc))  # 자동에서 뺀 '필수 아님' 열쇠와 이유
                except Exception:  # noqa: BLE001
                    pass
                tasks = all_tasks(tasks_doc)
                res["targets"] = build_targets(_mode_maps(jmode), slug, _mode_loc(jmode, lang), tasks, loc_tasks,
                                               active, pose, loc_en=_mode_loc(jmode, "en"), key_names=key_names, lang=lang,
                                               mode=jmode, party=self._party_show_ids(jmode))
                if any(r.get("task") for r in res["targets"]):
                    mode = "pve" if jmode == "pve" else "regular"
                    names = _doc_soft(f"{mode}/traders_{lang}") or {}
                    if not names and lang != "en":
                        names = _doc_soft(f"{mode}/traders_en") or {}
                    for target in res["targets"]:
                        trader = (tasks.get(target.get("task")) or {}).get("trader")
                        if trader and isinstance(names, dict):
                            target["trader_name"] = names.get(f"{trader} Nickname") or ""
                res["party_quests"] = len({r.get("task") for r in res["targets"] if r.get("party")})  # 이 맵에 얹은 파티원 퀘스트 수
                if story:
                    auto = story_auto_quests(game_mode) if story == "auto" else None
                    try:
                        import story_site
                        # 사이트 체크 반영(story_sync)이 꺼진 판에서는 저장된 체크·챕터도 쓰지 않는다
                        s_done, s_ch = (story_site.done_set(), story_site.recent_chapter()) if story_site.sync_on() else (set(), None)
                    except Exception:  # noqa: BLE001
                        s_done, s_ch = set(), None
                    res["targets"] = sorted(res["targets"] + story_targets(story, slug, pose, loc_tasks, auto=auto, done=s_done, site_chapter=s_ch),
                                            key=lambda r: (r["dist"] is None, r["dist"] or 0))
                    # 사이트에서 체크해 지도에서 뺀 목표 수(지도 목표가 있는 것만) — 패널의 '다시 보이기' 줄
                    res["story_site_hidden"] = sum(1 for m in story_doc().get("marks") or [] if m.get("id") in s_done)
                    if story == "auto":
                        res["story_auto"] = sorted(auto or {})  # 추정된 진행 중 챕터(slug) — 화면 안내용
                if pre_raid:
                    for r in res["targets"]:
                        r["dist"], r["rel"], r["dy"] = None, None, None
                    # 내 위치가 없으면 이름순이라 언어에 따라 파티원 퀘스트가 내 퀘스트보다 위로 올 수 있다 → 내 것 먼저
                    res["targets"].sort(key=lambda r: (r.get("kind") != "quest", bool(r.get("party")), r.get("name") or ""))
                res["active_quests"] = len(active)
                # 가이드 사이트는 사이트에서 고른 모드로
                # 읽고 앱 지도는 앱 설정의 게임 모드로만 센다 — 설정이 실제로 하는 모드와 다르면 0개. 0개면 다른 모드의 진행 중 퀘스트 수를
                # 같이 보내 앱이 '그 모드로 바꿔 주세요'라고 짚게 한다(설정은 바꾸지 않는다).
                if not active:
                    try:
                        import quest_tracker as qt
                        cur = qt._normalize_request_mode(game_mode)
                        trk = qt.get_tracker()
                        other = {m: sum(1 for s in trk.all_status(m).values() if s == "started") for m in qt.MODES if m != cur}
                        res["active_quests_other"] = {m: n for m, n in other.items() if n}
                    except Exception:  # noqa: BLE001 — 안내 한 줄용이라 실패해도 지도는 그대로
                        pass
            return res


def manual_live(game_mode: str, st: dict) -> set[str]:
    """손으로 '진행 중' 표시한 퀘스트 중 로그에 완료·실패가 아직 안 온 것 — 지도 상태(state)와 같은 규칙.
    파티에 보낼 내 퀘스트(my_map_quests)도 지도와 같은 집합이 되게 쓴다."""
    try:
        import manual_quests
        import quest_tracker as qt

        man = manual_quests.get(qt._normalize_request_mode(game_mode))
    except Exception:  # noqa: BLE001
        return set()
    return {q for q in man if st.get(q) not in ("completed", "failed")}


def _twin_done(tasks: dict, st: dict, man: set) -> set[str]:
    """같은 퀘스트가 번호 둘로 자료에 있을 때, 한쪽을 이미 받았거나 끝냈으면 뺄 나머지 번호.
    보충 표의 퀘스트끼리 상인과 넘길 아이템이 모두 같을 때만 같은 퀘스트로 본다(개수는 자료마다 달라 보지 않는다)."""
    import missing_tasks

    def sig(t: dict):
        objs = t.get("objectives") or []
        if not objs or any(o.get("type") != "giveItem" or not o.get("items") for o in objs):
            return None
        items = lambda o: tuple(sorted(str(i.get("id") if isinstance(i, dict) else i) for i in o["items"]))
        return t.get("trader"), tuple(sorted(items(o) for o in objs))

    by: dict = {}
    for tid in missing_tasks.tasks():
        k = sig(tasks.get(tid) or {})
        if k:
            by.setdefault(k, []).append(tid)
    out: set[str] = set()
    for ids in by.values():
        known = {i for i in ids if st.get(i) or i in man}
        if known:
            out |= set(ids) - known
    return out


def quest_candidates(lang: str, game_mode: str, slug: str, faction: str | None = None) -> list[dict]:
    """직접 추가할 수 있는 퀘스트 목록 — 아직 끝내지 않았고
    (완료·실패 아님) 게임 로그에 받은 기록도 없는 퀘스트 전부 + 이미 직접 추가한 것. 맵과 상관없이 모두 넣고, 이 맵에 목표 자리가
    있으면 here=True(화면이 위로 올림). [{id, name, trader, here, manual}] 이름순. 스토리 목표는 따로라 넣지 않는다.
    faction('BEAR'|'USEC') 을 알면 반대 진영 전용 퀘스트는 뺀다."""
    import manual_quests
    import quest_tracker as qt

    jmode = _mode_doc(game_mode)
    try:
        st = qt.get_tracker().all_status(game_mode)
    except Exception:  # noqa: BLE001
        st = {}
    man = manual_quests.get(qt._normalize_request_mode(game_mode))
    tasks = all_tasks(_jdoc(jmode, "tasks") or {})
    loc_tasks = _jdoc(jmode, f"tasks_{lang}") or {}
    if lang == "ko":
        loc_tasks = quest_ko.overlay(loc_tasks)
    open_ids = {tid for tid in tasks if st.get(tid) not in ("completed", "failed")}
    here: set[str] = set()
    if slug:
        maps_doc = (_doc("regular/maps") or {}).get("maps") or {}
        loc_maps = _doc(f"regular/maps_{lang}") or _doc("regular/maps_en") or {}
        pts = build_targets(maps_doc, slug, loc_maps, tasks, loc_tasks, open_ids, {"x": 0.0, "y": 0.0, "z": 0.0, "heading": None})
        here = {p["task"] for p in pts if p.get("kind") == "quest" and p.get("task")}
        # 위치 점이 없어도 목표의 맵(objectives[].maps)에 이 맵이 있으면 이 맵 퀘스트로 — 보충 퀘스트(공장 Forklift
        # Certified 등, 좌표 없음)·처치 목표처럼 점이 안 찍히는 퀘스트가 목록 위로 오게
        mid = next((m.get("id") or k for k, m in maps_doc.items() if isinstance(m, dict) and m.get("normalizedName") == slug), None)
        if mid:
            for tid in open_ids:
                for o in (tasks.get(tid) or {}).get("objectives") or []:
                    oms = o.get("maps") or []
                    # 맵이 5개 이상인 목표는 '아무 맵에서나'(퍼니셔·생존가의 길·데뷔 등, 맵 수 5~13) — 모든 맵에서 올라오면 안 됨
                    if not o.get("optional") and len(oms) <= 4 and any((mm.get("id") if isinstance(mm, dict) else mm) == mid for mm in oms):
                        here.add(tid)
                        break
    out: list[dict] = []
    twins = _twin_done(tasks, st, man)
    # 시즌판 번호가 따로 있는 퀘스트는 시즌 후보에서 일반판 번호를 뺀다
    twins |= {q["twinOf"] for q in tasks.values() if q.get("twinOf") and jmode in (q.get("gameModes") or [])} - man
    for tid in open_ids:
        if tid in twins:  # 다른 번호로 이미 받은 같은 퀘스트가 한 번 더 나오지 않게
            continue
        # 로그로 이미 받은(진행 중) 퀘스트는 빼고, 직접 추가해 둔 것은 그대로 보인다(끄려면 여기서)
        if st.get(tid) == "started" and tid not in man:
            continue
        q = tasks.get(tid) or {}
        fn = q.get("factionName") or "Any"
        if faction and fn not in ("Any", faction) and tid not in man:
            continue
        # 보충 표의 시즌 전용 퀘스트는 그 모드에서만(일반·PVE 후보에 섞이지 않게)
        gms = q.get("gameModes")
        if gms and jmode not in gms and tid not in man:
            continue
        out.append({
            "id": tid,
            "name": _loc(loc_tasks, f"{tid} name", q.get("name") or tid),
            "trader": q.get("trader") or "",
            "here": tid in here,
            "manual": tid in man,
        })
    return sorted(out, key=lambda r: str(r["name"]))


def key_quest_info(item_id: str, lang: str = "ko", game_mode: str = "regular") -> dict:
    """조회한 열쇠를 쓰는 퀘스트·스토리 챕터(key_quests.py) — {state, quests}.
    state: used · none(쓰지 않음) · unsure(확인 안 됨) · not_key · nodata(자료를 못 받음 — '쓰지 않음'으로 보이면 안 된다).
    quests 한 줄: {id, name, slug, guide, trader, uses, need, alts(이름), story}. 진행 상태는 부르는 쪽(main)이 붙인다."""
    import key_quests
    import quest_ko
    jmode = _mode_doc(game_mode)
    missed0 = _missed_mark()
    try:
        key = is_key_item(item_id)
        own = _doc(f"{jmode}/tasks") or {}
        reg = own if jmode == "regular" else (_doc("regular/tasks") or {})
        loc = _jdoc(jmode, f"tasks_{lang}") or {}
        loc_en = loc if lang == "en" else (_jdoc(jmode, "tasks_en") or {})
    except Exception as e:  # noqa: BLE001
        log.warning(f"[radar] 열쇠 퀘스트 자료 로드 실패: {e}")
        return {"state": "nodata", "quests": []}
    if key is False:
        return {"state": "not_key", "quests": []}
    if key is None or not own.get("tasks"):
        return {"state": "nodata", "quests": []}
    if lang == "ko":
        loc = quest_ko.overlay(loc)
    loc = with_story_loc(loc, lang)

    def mine(doc: dict) -> dict:
        return {i: t for i, t in all_tasks(doc).items() if not t.get("gameModes") or jmode in t["gameModes"]}

    tasks = mine(own)
    optional = {(k["task"], k["key"]) for k in optional_keys()}
    rows = key_quests.find_uses(item_id, tasks, optional)
    try:
        traders, tloc = _jdoc(jmode, "traders") or {}, _jdoc(jmode, f"traders_{lang}") or {}
    except Exception:  # noqa: BLE001 — 상인 이름은 없어도 된다
        traders, tloc = {}, {}
    out = []
    for r in rows:
        t = tasks.get(r["id"]) or {}
        tr = traders.get(t.get("trader")) or {}
        out.append({**r, "name": r.get("name") or _loc(loc, t.get("name")) or _loc(loc_en, t.get("name")) or t.get("name") or r["id"],
                    "slug": t.get("normalizedName"), "guide": f"quest/{t['normalizedName']}/" if t.get("normalizedName") else None,
                    "trader": _loc(tloc, tr.get("name")) or "", "min_level": t.get("minPlayerLevel") or 0,
                    "kappa_required": bool(t.get("kappaRequired")), "story": None})
    chapters = {c["id"]: c for c in story_doc().get("chapters") or []}
    for cid, need, alts in key_quests.STORY.get(item_id) or []:
        c = chapters.get(cid) or {}
        out.append({"id": c.get("questId"), "uses": ["open"], "need": need, "alts": [a for a in alts if a != item_id],
                    "name": _loc(loc, f"{c.get('questId')} name", c.get("name") or cid), "slug": None, "guide": f"story/{cid}/",
                    "trader": {"ko": "스토리", "ru": "Сюжет", "zh": "剧情"}.get(lang, "Story"), "min_level": 0, "kappa_required": False, "story": cid})
    if any(r["alts"] for r in out):
        try:
            items, il, ie = (_jdoc(jmode, "items") or {}).get("items") or {}, _jdoc(jmode, f"items_{lang}") or {}, _jdoc(jmode, "items_en") or {}
        except Exception:  # noqa: BLE001
            items, il, ie = {}, {}, {}
        for r in out:
            names = [_loc(il, (items.get(a) or {}).get("name")) or _loc(ie, (items.get(a) or {}).get("name")) for a in r["alts"]]
            r["alts"] = [n for n in names if n]
    state = key_quests.verdict(item_id, out)
    if state == "none":
        if _missed_since(missed0):
            state = "nodata"  # 뒤로 미룬 문서가 있었다 — 빈 결과를 믿지 않는다
        elif jmode != "regular" and (not reg.get("tasks") or key_quests.find_uses(item_id, all_tasks(reg), optional)):
            state = "unsure"  # 일반판 퀘스트에는 쓰는데 이 모드 자료에만 없다
    return {"state": state, "quests": out}


_service: Optional[RadarService] = None


def get_service() -> RadarService:
    global _service
    if _service is None:
        _service = RadarService()
    return _service
