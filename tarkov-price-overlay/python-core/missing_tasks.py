"""12-16 피드백 #78 — tarkov.dev 퀘스트 문서에서 빠진 퀘스트 보충(data/missing_tasks.json).

tarkov.dev 가 10월 8일쯤부터 메카닉 퀘스트 17개(네트워크 제공자·평가·익숙해지기·Make Amends…)를 문서에서 빼 버려
(자료 저장소 이슈 #886, 미해결) 게임 로그로 받은 그 퀘스트를 앱이 몰라 지도·열쇠·목록·카드에서 빠졌다.
그 전 문서(2026-10-04)로 채운다 — 받은 문서에 그 id 가 있으면 받은 것을 쓴다(고쳐지면 원본).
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
    return _DATA


def tasks() -> dict:
    """{퀘스트 id: 퀘스트} — tarkov.dev tasks 문서와 같은 모양."""
    t = data().get("tasks")
    return t if isinstance(t, dict) else {}


def merge_tasks(got: dict) -> dict:
    """받은 {id: 퀘스트}에 빠진 보충 퀘스트를 더한 사본(받은 것이 이긴다). 받은 것이 비면 그대로(문서를 못 받은 것)."""
    if not got:
        return got
    add = {k: v for k, v in tasks().items() if k not in got and isinstance(v, dict)}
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
