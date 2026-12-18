"""표시(mark) 목표의 마커 시험(12-18 9차 인게임 대조).
json.tarkov.dev 의 표시 목표 76개는 쓸 마커(MS2000·신호 방해기)를 markerItem 칸에만 둔다(items 에도 있는 건 3개뿐).
예전 변환은 items 칸만 읽어 MS2000 카드에 퀘스트가 1개(1개 필요)만 떴다 — 실제로는 36개 퀘스트·82개.
표시하면 마커가 없어지므로 설치(plantItem)처럼 목표마다 더한다.
실행: PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe test_task_marker.py"""
import tarkov_api as ta
import tarkov_json_fallback as jf

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


MARKER = "5991b51486f77447b112d44f"  # MS2000
JAMMER = "5ac78a9b86f7741cca0bbd8d"  # 신호 방해기
WATER = "5448fee04bdc2dbc018b4567"


def mark(oid, marker, items=None):
    o = {"id": oid, "type": "mark", "count": 1, "optional": False, "zones": [], "maps": [], "markerItem": marker}
    if items is not None:
        o["items"] = items
    return o


TASKS = {
    "t_mark3": {"id": "t_mark3", "name": "t_mark3 name", "trader": "tr", "objectives": [
        mark("a1", MARKER), mark("a2", MARKER), mark("a3", MARKER)]},
    # Ease the Move 처럼 items 와 markerItem 둘 다 있는 목표 — 두 번 세면 안 된다
    "t_both": {"id": "t_both", "name": "t_both name", "trader": "tr", "objectives": [
        mark("b1", MARKER, [MARKER]), mark("b2", MARKER, [MARKER])]},
    # 설치 + 표시가 섞인 퀘스트(신호 방해기)
    "t_mix": {"id": "t_mix", "name": "t_mix name", "trader": "tr", "objectives": [
        {"id": "c1", "type": "plantItem", "count": 2, "items": [JAMMER], "foundInRaid": False},
        mark("c2", JAMMER)]},
    # 찾기·건네기 짝은 그대로 큰 수(더하지 않음)
    "t_give": {"id": "t_give", "name": "t_give name", "trader": "tr", "objectives": [
        {"id": "d1", "type": "findItem", "count": 3, "items": [WATER], "foundInRaid": True},
        {"id": "d2", "type": "giveItem", "count": 3, "items": [WATER], "foundInRaid": True}]},
}
DOCS = {
    "regular/items": {"data": {"items": {MARKER: {"id": MARKER, "name": MARKER + " Name", "shortName": MARKER + " ShortName"}}}},
    "regular/tasks": {"data": {"tasks": TASKS}},
    "regular/tasks_en": {"data": {f"{k} name": k for k in TASKS}},
    "regular/barters": {"data": []},
    "regular/crafts": {"data": []},
    "regular/hideout": {"data": {}},
}
jf._get_cached = lambda path: DOCS.get(path) or {}

out = jf._build_enrichments("regular", "en", {}, {}, {})
tf = out["tasks_for"]


def counts(iid):
    entry = ta._build_cache_entry({"id": iid, "name": iid, "usedInTasks": tf.get(iid, [])}, {})
    return {t["id"]: (t["count"], t["fir"]) for t in entry["used_in_tasks"] if t["id"] in TASKS}


eq("markerItem 만 있는 표시 목표 3개 → 마커 3개", counts(MARKER).get("t_mark3"), (3, False))
eq("items 와 markerItem 둘 다 → 두 번 세지 않음(2개)", counts(MARKER).get("t_both"), (2, False))
eq("설치 2 + 표시 1 → 방해기 3개", counts(JAMMER).get("t_mix"), (3, False))
eq("찾기 3·건네기 3 짝은 3개(더하지 않음)·FIR", counts(WATER).get("t_give"), (3, True))
eq("표시 목표가 없는 아이템엔 표시 퀘스트 안 붙음", "t_mark3" in counts(WATER), False)

print("\n" + ("전부 통과" if not fails else f"{fails}건 실패"))
raise SystemExit(1 if fails else 0)
