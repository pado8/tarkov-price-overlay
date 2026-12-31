"""지금 게임에 있는 탈출구만 남기기 — 레이더(radar.py)가 tarkov.dev 지도 문서의 탈출구를 걸러낼 때 쓴다.

tarkov.dev 지도 문서엔 1.0 개편 전 탈출구(세관 Old Road Gate·Sniper Roadblock·Factory Shacks…, 해안선 Rock Passage…)가
그대로 남아 있고 그라운드 제로는 진영이 None 이다. 우리 표(data/extracts_ours.json, scripts/extracts_ours.py 로 생성 —
tarkov.dev 목록 + 우리 규칙 + 근거 적은 예외)와
영어 이름으로 맞춰 ① 표에 없는 탈출구는 버리고 ② 진영은 표 값으로 바꾸고
③ 같은 탈출구가 PMC·스캐브 두 줄로 들어 있으면(표는 '모두' 하나) 호출 쪽이 정규 키로 하나만 남긴다.
표에 없는 맵은 손대지 않는다(새 맵 대비). 좌표는 tarkov.dev 것을 그대로 쓴다(위치가 안 바뀐 것만 남으므로).
매칭은 정규화 뒤 정확 일치 · 별칭 · 앞의 'The' 제거만 — 접두/부분 일치는 'Trailer Park Workers' Shack'이 'Trailer Park'에 붙는 식으로 틀린다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Optional

# 정규화 이름 별칭(표 이름 ↔ 다른 곳에서 읽힌 이름). 우리 표는 tarkov.dev 이름 그대로라 지금은 비어 있음
ALIASES: dict[str, str] = {}
# 게임 1.4.0.0 에서 영어 이름이 바뀐 탈출구(맵마다 다르다): {맵: {새 이름: 표의 이름}}. 같은 탈출구라 표의 진영을 그대로 쓴다.
MAP_ALIASES: dict[str, dict[str, str]] = {
    "customs": {"uncheckpoint": "crossroads", "undormsvex": "dormsvex"},
    "woods": {"unroadblocksouth": "unroadblock", "unroadblocknorth": "northernunroadblock", "unbridgevex": "bridgevex"},
    "interchange": {"uncheckpoint": "emercomcheckpoint", "unpowerstationvex": "powerstationvex"},
    "ground-zero": {"unpolicecordonvex": "policecordonvex"},
    "shoreline": {"uncheckpoint": "roadtocustoms", "unroadtonorthvex": "roadtonorthvex"},
    "lighthouse": {"uncheckpointnorth": "northerncheckpoint"},
    "streets-of-tarkov": {"unexpocheckpoint": "expocheckpoint", "unprimorskyvex": "primorskyavetaxivex", "cardinalparking": "cardinalapartmentcomplexparking"},
}


def _data_path(name: str = "extracts_ours.json") -> Path:
    base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    return base / "data" / name


_cache: Optional[dict] = None
_removed: Optional[dict] = None


def table() -> dict:
    """{slug: {정규화 이름: faction}} · 자료가 없으면 빈 dict(필터 안 함)."""
    global _cache, _removed
    if _cache is None:
        try:
            raw = json.loads(_data_path().read_text(encoding="utf-8"))
            _cache = {slug: {norm(r["name"]): r.get("faction") for r in rows} for slug, rows in (raw.get("maps") or {}).items()}
            _removed = {slug: {norm(n) for n in names} for slug, names in ((raw.get("evidence") or {}).get("removed") or {}).items()}
        except Exception:  # noqa: BLE001
            _cache, _removed = {}, {}
    return _cache


def removed() -> dict:
    """{slug: {정규화 이름}} — 개편 때 없어졌다고 적어 둔 탈출구(extracts_ours.json evidence.removed)."""
    table()
    return _removed or {}


_extra: Optional[dict] = None


def extra_extracts(map_slug: str, mode: str = "regular") -> list[dict]:
    """tarkov.dev 문서에 없지만 게임에 있는 탈출구(표에 좌표 p 와 함께 손으로 더한 줄, scripts/extracts_ours.py ADDED) —
    tarkov.dev 탈출구와 같은 모양({name, faction, position})으로. modes 가 있으면 그 모드에서만(PvE 에서만 확인한 등대 V-Ex 등).
    mode = 'regular'·'pve'·'pvp-season'(시즌은 PvP 로 보되, modes 에 pvp-season 이 적힌 줄은 시즌에서만)."""
    global _extra
    if _extra is None:
        try:
            raw = json.loads(_data_path().read_text(encoding="utf-8"))
            _extra = {slug: [r for r in rows if isinstance(r.get("p"), list) and len(r["p"]) == 3]
                      for slug, rows in (raw.get("maps") or {}).items()}
        except Exception:  # noqa: BLE001
            _extra = {}
    raw_mode = (mode or "").lower()
    pm = "pve" if raw_mode == "pve" else "regular"
    out = []
    for r in _extra.get(map_slug or "", []):
        modes = r.get("modes")
        if modes and pm not in modes and raw_mode not in modes:
            continue
        x, y, z = r["p"]
        out.append({"name": r["name"], "faction": r.get("faction") or "shared", "position": {"x": x, "y": y, "z": z}, "extra": True})
    return out


_season_rules: Optional[dict] = None
_season_same: Optional[dict] = None
_RULE_KEYS = ("closed", "untar", "late_min", "late", "solo", "skill", "gear", "pay", "unsure")


def season_rules(map_slug: str) -> dict[str, dict]:
    """{정규화한 탈출구 영어 이름: 조건} — 시즌 모드에서만 걸리는 탈출구 조건(data/season_extract_rules.json).
    조건 칸: untar(UNTAR 통제) · late_min(레이드 시작 뒤 몇 분부터) · solo(솔로 전용 — "unsure" 면 이 칸만 확인 중) · skill{name, level} ·
    gear(장비 조건: nopack 배낭 없이 · gps GPS 아이템 · climb 파라코드와 Red Rebel) · pay{cur, amount}(차량 탈출 결제) ·
    late(늦게 열리지만 시각은 모름) · unsure(게임 화면으로 직접 확인하지 못한 줄 — 화면에 '확인 중'으로 표시). 값이 비어 있는 칸은 빼고 돌려준다. 자료가 없으면 {}."""
    global _season_rules
    if _season_rules is None:
        try:
            raw = json.loads(_data_path("season_extract_rules.json").read_text(encoding="utf-8")).get("maps") or {}
        except Exception:  # noqa: BLE001 — 자료가 없거나 깨졌으면 조건 없이
            raw = {}
        out: dict[str, dict[str, dict]] = {}
        for slug, rows in raw.items():
            for r in rows if isinstance(rows, list) else []:
                if not isinstance(r, dict) or not r.get("name"):
                    continue
                rule = {k: r[k] for k in _RULE_KEYS if r.get(k) not in (None, False, "", {}, [])}
                if rule:
                    out.setdefault(slug, {})[norm(r["name"])] = rule
        _season_rules = out
    return _season_rules.get(map_slug or "") or {}


def season_same(map_slug: str) -> dict[str, str]:
    """{게임 화면에 나오는 이름(정규화): 표의 탈출구 열쇠} — 시즌에서 지도 자료에 두 줄로 실린 같은 탈출구
    (data/season_extract_rules.json 의 same). 화면 이름 하나로 합치는 데 쓴다."""
    global _season_same
    if _season_same is None:
        try:
            raw = json.loads(_data_path("season_extract_rules.json").read_text(encoding="utf-8")).get("same") or {}
            _season_same = {slug: {norm(a): norm(b) for a, b in rows.items()} for slug, rows in raw.items() if isinstance(rows, dict)}
        except Exception:  # noqa: BLE001
            _season_same = {}
    return _season_same.get(map_slug or "") or {}


def season_rule_for(map_slug: str, en: Optional[str]) -> Optional[dict]:
    """지도 자료의 탈출구 영어 이름에 맞는 시즌 조건. 지도 자료의 이름은 받을 때마다 옛 이름·새 이름이 섞여 온다
    (시내 'UN Primorsky V-Ex' ↔ 'Primorsky Ave Taxi V-Ex') — 어느 쪽으로 와도 같은 탈출구면 같은 조건을 준다."""
    rules = season_rules(map_slug)
    if en and norm(en).endswith("coop"):
        return {"closed": True}  # 시즌에는 협동 탈출구가 막혀 있다
    if not rules or not en:
        return None
    if norm(en) in rules:
        return rules[norm(en)]
    key = lookup(map_slug, en)[2]
    if not key:
        return None
    if key in rules:
        return rules[key]
    return next((r for rk, r in rules.items() if lookup(map_slug, rk)[2] == key), None)


def norm(s: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("co-op", "coop"))


# 지도 자료에서 같은 자리에 옛 이름과 나란히 올라온 새 이름 → 표의 옛 이름(지도 문서를 읽을 때 채운다): {맵: {새 이름: 표 키}}
RUNTIME_ALIASES: dict[str, dict[str, str]] = {}


def lookup(map_slug: str, en_name: Optional[str]) -> tuple[bool, Optional[str], str]:
    """(지금 있는 탈출구인가, 위키 기준 진영 또는 None, 정규 키). 맵이 표에 없으면 (True, None, '') — 걸러내지 않음."""
    rows = table().get(map_slug or "")
    if not rows:
        return True, None, ""
    k = norm(en_name)
    if not k:
        return False, None, ""
    for cand in (k, MAP_ALIASES.get(map_slug or "", {}).get(k, ""), RUNTIME_ALIASES.get(map_slug or "", {}).get(k, ""), ALIASES.get(k, ""),
                 k[3:] if k.startswith("the") else ""):
        if cand and cand in rows:
            return True, rows[cand], cand
    # 표에 없는 탈출구를 모두 버리면 새 시즌·패치로 생긴 탈출구가 지도에서 사라진다.
    # 없어졌다고 적어 둔 것(evidence.removed)만 버리고, 처음 보는 이름은 tarkov.dev 값 그대로 남긴다(진영은 문서 값).
    if k in removed().get(map_slug or "", set()):
        return False, None, ""
    return True, None, k
