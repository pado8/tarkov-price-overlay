"""tarkov.dev 퀘스트 문서에서 빠진 퀘스트 보충(data/missing_tasks.json).

tarkov.dev 가 10월 8일쯤부터 메카닉 퀘스트 17개(네트워크 제공자·평가·익숙해지기·Make Amends…)를 문서에서 빼 버려
(자료 저장소 이슈 #886, 미해결) 게임 로그로 받은 그 퀘스트를 앱이 몰라 지도·열쇠·목록·카드에서 빠졌다.
빠지기 전 문서로 채운다 — 받은 문서에 그 id 가 있으면 받은 것을 쓴다(고쳐지면 원본).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_DATA: dict | None = None


def data() -> dict:
    global _DATA
    if _DATA is None:
        try:
            base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
            _DATA = json.loads((base / "data" / "missing_tasks.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 — 없으면 보충 없이(지금과 같음)
            _DATA = {}
        try:
            add_zones(_DATA.get("tasks"), json.loads((base / "data" / "task_zones.json").read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001 — 자리 표가 없으면 자리 없이
            pass
    return _DATA


def add_zones(tasks_: dict | None, zones: dict | None) -> None:
    """보충 퀘스트 목표에 자리를 붙인다. zones = {목표 id: [{map, position{x,y,z}}…]}.
    목표에 자리(zones)가 이미 있으면 그대로 둔다."""
    if not isinstance(tasks_, dict) or not isinstance(zones, dict):
        return
    for t in tasks_.values():
        for o in (t.get("objectives") if isinstance(t, dict) else None) or []:
            z = zones.get(o.get("id"))
            if isinstance(z, list) and z and not o.get("zones"):
                o["zones"] = z


def tasks() -> dict:
    """{퀘스트 id: 퀘스트} — tarkov.dev tasks 문서와 같은 모양."""
    t = data().get("tasks")
    return t if isinstance(t, dict) else {}


def aliases() -> dict:
    """{옛 임시 id: 게임 id} — 게임 번호를 모를 때 임시 id 로 넣었던 퀘스트가 번호를 찾아 옮겨 간 표.
    앱에 저장된 옛 id(손 표시)를 새 id 로 읽는 데 쓴다."""
    a = data().get("aliases")
    return a if isinstance(a, dict) else {}


def merge_tasks(got: dict, mode: str | None = None) -> dict:
    """받은 {id: 퀘스트}에 빠진 보충 퀘스트를 더한 사본(받은 것이 이긴다). 받은 것이 비면 그대로(문서를 못 받은 것).
    게임에서 없어진 퀘스트(retired)는 더하지 않는다. mode 를 주면 그 모드에 없는 퀘스트(gameModes)도 뺀다."""
    if not got:
        return got
    add = {k: v for k, v in tasks().items() if k not in got and isinstance(v, dict) and not v.get("retired")
           and (not mode or not v.get("gameModes") or mode in v["gameModes"])}
    if not add:
        return got
    out = dict(got)
    out.update(add)
    return out


def loc(lang: str) -> dict:
    """보충 퀘스트 번역 {키: 글} — 그 언어가 없으면 영어."""
    L = data().get("loc") or {}
    out = dict(L.get("en") or {})
    out.update(L.get(lang) or {})
    return out
