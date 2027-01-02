"""조회한 열쇠가 퀘스트에 필요한지 — 시세 카드의 열쇠 판정 줄과 '퀘스트에 필요' 목록에 쓴다.

카드의 퀘스트 목록(used_in_tasks)은 '건네주기·숨기기'처럼 아이템이 없어지는 목표로만 만든다. 열쇠는 대부분 문을 여는 데
쓰이므로(목표 requiredKeys) 그 목록만 보면 필요한 열쇠도 비어 보인다. 여기서 문을 여는 퀘스트와 스토리 챕터를 더한다.

'쓰지 않음'은 확인된 열쇠에만 말한다. 자료에 퀘스트가 안 걸렸다는 것만으로는 모자란다 — 새로 나온 열쇠는 퀘스트 자료가
늦게 채워지고, 그때 '쓰지 않음'으로 보이면 필요한 열쇠를 팔게 된다."""
from __future__ import annotations

from typing import Optional

# 한 목표에 이보다 많은 아이템이 걸려 있으면 '아무거나' 목표다(화면 sellAdvice.ts WEAK_ALTERNATIVES 와 같은 값)
WEAK_ALTERNATIVES = 20

# 이 시각(2025-01-01 UTC) 뒤에 만들어진 열쇠(아이템 id 앞 8자리 = 만든 시각)는 걸린 퀘스트가 없어도 '확인 안 됨'
NEW_SINCE = 1735689600

# 오래된 열쇠 가운데 쓰임을 확인하지 못한 것
UNSURE = {
    "61a6446f4b5f8b70f451b166",  # Cold storage room key
    "63a39ddda3a2b32b5f6e007a",  # Apartment locked room safe key
    "63a39e5b234195315d4020bf",  # Housing office second floor safe key
    "63a39e6acd6db0635c1975fe",  # Housing office first floor safe key
    "658199a0490414548c0fa83b",  # Horse restaurant toilet key
    "6582dc63cafcd9485374dbc5",  # Unity Credit Bank archive room key
}

# 퀘스트 자료의 목표에 열쇠가 안 적힌 것: 열쇠 → [퀘스트 id 또는 (자료에 아직 없는 퀘스트) 영어 이름]
EXTRA_OPEN: dict[str, list[str]] = {
    "5a0eb6ac86f7743124037a28": ["6afff81825e7cd0e1237ed7f"],  # Cottage back door key · No One Walks Away from This Business
    "6a33c17933cff6b88c08902e": ["Key to Every Door", "My Blood Type Mark is on the Sleeve", "Patch the Vulnerability"],  # Admin's key
}

_MARKED = ["5780cf7f2459777de4559322", "63a3a93f8a56922e82001f5d", "5d80c60f86f77440373c4ece",
           "5ede7a8229445733cb4c18e2", "5d80c62a86f7744036212b3f"]  # 기숙사 314 · 버려진 공장 · RB-BK · RB-PKPM · RB-VO
_DEALER, _MYSTERY = "63a397d3af870e651d58e65b", "64ccc25f95763a1ae376e447"

# 스토리 챕터에 쓰는 열쇠(퀘스트 자료에는 스토리가 없다): 열쇠 → [(챕터, 필요, 대신 쓸 수 있는 열쇠)]
#   required = 그 챕터에 필요 · any = 대신 쓸 수 있는 열쇠 중 하나면 됨 · maybe = 고른 길이나 자리에 따라 필요
STORY: dict[str, list[tuple[str, str, list[str]]]] = {
    **{k: [("they-are-already-here", "any", _MARKED), ("the-ticket", "maybe", [])] for k in _MARKED},
    _DEALER: [("blue-fire", "any", [_DEALER, _MYSTERY])],
    _MYSTERY: [("blue-fire", "any", [_DEALER, _MYSTERY]), ("the-ticket", "maybe", [])],
    "59136e1e86f774432f15d133": [("accidental-witness", "required", [])],  # Dorm room 110 key
    "68e95f4fa4a577e907015787": [("accidental-witness", "required", [])],  # Reshala's bunkhouse key
    "68e960db934bf7b02d005dab": [("accidental-witness", "required", [])],  # Zmeisky 3 apartment key
    "68e63b56ad8cba49190ea529": [("blue-fire", "required", [])],  # Rus Post car key
    "658199aa38c79576a2569e13": [("blue-fire", "maybe", []), ("the-unheard", "maybe", [])],  # TerraGroup science office key
    "66acd6702b17692df20144c0": [("the-unheard", "required", [])],  # TerraGroup storage room keycard
    "67ee7680562d5057e60ccc3a": [("the-unheard", "required", [])],  # TerraGroup corporate apartment key
    "68c14b734a7e0bada00f8fd4": [("the-unheard", "required", [])],  # A.P.'s apartment lock (Green)
    "679baace4e9ca6b3d80586b2": [("the-labyrinth", "required", [])],  # Observation room key
    "68cc09872bdcc15c010c2668": [("they-are-already-here", "required", [])],  # KORD Arshavin K. pass (Restored)
    "68e96180901b9b10270f1eed": [("they-are-already-here", "required", [])],  # Cult victim's apartment key
    "69bb3e54d6c67f6265004ab9": [("boreas", "required", [])],  # Boreas engine room keycard
    "69bb3f278af9f360ee010a7a": [("boreas", "required", [])],  # Compartment C-1 keycard
    "67ab3d4b83869afd170fdd3f": [("boreas", "required", [])],  # BBQ-S43 gas torch
    "69bb3ec9f609db77390b0e1a": [("the-ticket", "required", [])],  # Boreas crew quarters keycard
    "69bb3f7df94327bc0f0230c9": [("the-ticket", "required", [])],  # Compartment C-3 keycard
    "68e95d71a3d110355b03e529": [("the-ticket", "required", [])],  # Elektronik's key
    "67bdea8667098e658f064695": [("the-ticket", "required", [])],  # Kruglov's RFID keycard
    "67bdf04d66ca1d79a2024637": [("the-ticket", "required", [])],  # Activated Kruglov's RFID keycard
    "67c031b79320f644db06f456": [("the-ticket", "maybe", [])],  # Blank RFID keycard
    "67c033fd0610e91bea056998": [("the-ticket", "maybe", [])],  # Reprogrammed RFID keycard (Mr. Kerman)
    "67c04a6f9152fbdfa306cc66": [("the-ticket", "maybe", [])],  # Reprogrammed RFID keycard (Prapor)
    "67c04dac9320f644db06f45c": [("the-ticket", "maybe", [])],  # RFID keycard with unknown name
    "5c1d0f4986f7744bb01837fa": [("the-ticket", "maybe", [])],  # TerraGroup Labs keycard (Black)
    "68e9654d72488961110dbf69": [("the-ticket", "maybe", [])],  # RB-PKPTS key
    "6a8d581fe74010bf70069d83": [("the-ticket", "maybe", [])],  # Lighthouse island stash key
}

_KIND = {"giveItem": "give", "plantItem": "plant", "findItem": "find", "sellItem": "sell"}
_NEED_RANK = {"required": 0, "any": 1, "maybe": 2, "optional": 3}


def _kid(k):
    return k.get("id") if isinstance(k, dict) else k


def created_at(item_id: str) -> Optional[int]:
    """아이템 id(24자리 16진수) 앞 8자리 = 만든 시각(초)."""
    try:
        return int(item_id[:8], 16) if len(item_id) == 24 else None
    except ValueError:
        return None


def unsure(item_id: str) -> bool:
    ts = created_at(item_id)
    return item_id in UNSURE or ts is None or ts >= NEW_SINCE


def task_use(task: dict, item_id: str, optional: set) -> Optional[dict]:
    """퀘스트 하나에서 이 열쇠의 쓰임 {uses, need, alts} — 안 쓰면 None. optional = '필수 아님'으로 확인한 (퀘스트, 열쇠)."""
    uses: list[str] = []
    need: Optional[str] = None
    alts: list[str] = []

    def take(kind: str, n: str, others: list) -> None:
        nonlocal need, alts
        if kind not in uses:
            uses.append(kind)
        if need is None or _NEED_RANK[n] < _NEED_RANK[need]:
            need, alts = n, others

    for o in (task or {}).get("objectives") or []:
        opt = bool(o.get("optional"))
        for grp in o.get("requiredKeys") or []:  # 묶음끼리는 모두 필요, 한 묶음 안에서는 하나만
            ids = [i for i in (_kid(k) for k in grp or []) if isinstance(i, str)]
            if item_id in ids:
                n = "optional" if opt or (task.get("id"), item_id) in optional else "any" if len(ids) > 1 else "required"
                take("open", n, [i for i in ids if i != item_id])
        items = [i for i in (_kid(k) for k in o.get("items") or []) if isinstance(i, str)]
        kind = _KIND.get(o.get("type") or "")
        if kind and item_id in items and len(items) <= WEAK_ALTERNATIVES:
            take(kind, "optional" if opt else "any" if len(items) > 1 else "required", [i for i in items if i != item_id])
    if not uses:  # 목표에는 없고 퀘스트 전체의 필요 열쇠에만 적힌 것
        for nk in (task or {}).get("neededKeys") or []:
            if item_id in [_kid(k) for k in (nk or {}).get("keys") or []]:
                take("open", "optional" if (task.get("id"), item_id) in optional else "required", [])
    if "give" in uses and "find" in uses:
        uses.remove("find")  # 구해서 건네주는 한 가지 일
    return {"uses": uses, "need": need, "alts": alts} if uses else None


def find_uses(item_id: str, tasks: dict, optional: set) -> list[dict]:
    """퀘스트 문서에서 이 열쇠를 쓰는 퀘스트 [{id, uses, need, alts}] + 자료에 열쇠가 안 적힌 퀘스트(EXTRA_OPEN)."""
    out: list[dict] = []
    for tid, t in (tasks or {}).items():
        if isinstance(t, dict):
            u = task_use({"id": tid, **t}, item_id, optional)
            if u:
                out.append({"id": tid, **u})
    have = {r["id"]: r for r in out}
    for q in EXTRA_OPEN.get(item_id) or []:
        if q in have:
            if "open" not in have[q]["uses"]:
                have[q]["uses"].insert(0, "open")
        elif q in (tasks or {}):
            out.append({"id": q, "uses": ["open"], "need": "required", "alts": []})
        elif not created_at(q):  # 자료에 아직 없는 퀘스트 — 이름만 안다
            out.append({"id": None, "name": q, "uses": ["open"], "need": "required", "alts": []})
    return out


def verdict(item_id: str, rows: list) -> str:
    """'used' 쓰는 곳 있음 · 'none' 쓰지 않음 · 'unsure' 확인 안 됨(새 열쇠 등). 끝낸 퀘스트인지는 화면이 판단한다."""
    return "used" if rows else "unsure" if unsure(item_id) else "none"
