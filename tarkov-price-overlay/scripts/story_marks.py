"""지도 스토리 목표 위치 자료 python-core/data/story_marks.json 다시 만들기 (11-27, 시즌 2 대비 — 전엔 손으로 옮겨 다시 만들 방법이 없었다)

- 목표 위치: szepiz/tarkov-quest-data api/firstparty/story-marks.json (CC0-1.0, 손으로 찍고 게임에서 확인)
- 챕터 목록·영어 목표 문구: 같은 프로젝트 mapdata/story.json (챕터 = tarkov-data-overlay, MIT)
- 화면에 보이는 이름·목표 번역은 실행 때 tarkov.dev 번역표 + data/story_loc.json (radar.with_story_loc)

사용: python scripts/story_marks.py            → data/story_marks.json 갱신(바뀐 것 요약 출력)
      python scripts/story_marks.py --check    → 파일은 그대로, 원본과 다른지만 출력(다르면 종료 코드 1)
스토리가 바뀌면(새 시즌·패치) 이것을 돌리고, 새 목표의 한국어는 data/story_loc.json 을 함께 손볼 것.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "python-core" / "data" / "story_marks.json"
SRC_MARKS = "https://szepiz.github.io/tarkov-quest-data/api/firstparty/story-marks.json"
SRC_STORY = "https://szepiz.github.io/tarkov-quest-data/mapdata/story.json"
SRC_STORY_RAW = "https://raw.githubusercontent.com/szepiz/tarkov-quest-data/main/mapdata/story.json"


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "tarkov-price-overlay story_marks"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode("utf-8"))


def slug(map_name: str) -> str:
    """'Streets of Tarkov' → 'streets-of-tarkov' (앱 맵 slug)"""
    return "-".join((map_name or "").lower().split())


def build(marks_doc: dict, story_doc: dict) -> dict:
    desc = {}
    chapters = []
    for c in sorted(story_doc.get("chapters") or [], key=lambda c: c.get("order") or 0):
        chapters.append({"id": c["id"], "questId": c.get("questId"), "name": c.get("name"), "order": c.get("order")})
        for o in c.get("objectives") or []:
            if o.get("id") and o.get("description"):
                desc[o["id"]] = o["description"]
    marks = []
    for m in marks_doc.get("marks") or []:
        pts = []
        for p in m.get("points") or []:
            pts.append({"map": slug(p.get("map")), "kind": p.get("kind"), "floor": p.get("floor"),
                        "pts": [[q["x"], q["z"]] for q in p.get("pts") or []]})
        marks.append({"id": m["objectiveId"], "chapter": m.get("chapterId"), "quest": m.get("sourceQuestId"),
                      "en": desc.get(m["objectiveId"], ""), "points": pts})
    gen = marks_doc.get("generatedAt") or "?"
    return {
        "_source": "Story objective positions: szepiz/tarkov-quest-data api/firstparty/story-marks.json (CC0-1.0, placed by hand and "
                   f"checked in game, generatedAt {gen}). Chapter list and English fallback wording: tarkov-data-overlay (MIT) via the "
                   "same project. Display names come from tarkov.dev locale at runtime.",
        "_url": SRC_MARKS,
        "chapters": chapters,
        "marks": marks,
    }


def main() -> int:
    check = "--check" in sys.argv
    try:
        story = get(SRC_STORY)
    except Exception:  # noqa: BLE001
        story = get(SRC_STORY_RAW)
    new = build(get(SRC_MARKS), story)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    om = {m["id"]: m for m in old.get("marks") or []}
    nm = {m["id"]: m for m in new["marks"]}
    added = [i for i in nm if i not in om]
    gone = [i for i in om if i not in nm]
    changed = [i for i in nm if i in om and nm[i] != om[i]]
    chap = [c["id"] for c in new["chapters"]] != [c["id"] for c in old.get("chapters") or []]
    print(f"표식 {len(nm)}개 · 새로 {len(added)} · 빠짐 {len(gone)} · 바뀜 {len(changed)} · 챕터 목록 바뀜 {chap}")
    for i in (added + changed)[:20]:
        print("  ", nm[i]["chapter"], "|", nm[i]["en"][:60])
    same = not (added or gone or changed or chap)
    if check:
        return 0 if same else 1
    if same and old.get("_source") == new["_source"]:
        print("바뀐 것 없음 — 파일 그대로")
        return 0
    OUT.write_text(json.dumps(new, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print("저장:", OUT)
    if added:
        print("※ 새 목표가 있음 — data/story_loc.json 의 한국어도 손볼 것(가이드 사이트 스토리 스냅샷에서)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
