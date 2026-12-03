"""12-03 퀘스트 열쇠·위치 보정(radar.TASK_KEY_FIX) — 네트워크 없이. python test_task_key_fix.py"""
import copy

import radar

SWAG, VIT = "5979eee086f774311955e614", "5b478eca86f7744642012254"
K303, KTRAIL, K112 = "593aa4be86f77457f56379f8", "5913611c86f77479e0084092", "5a0dc95c86f77452440fc675"
CUS, FAC, NIGHT, SHORE = "56f40101d2720b2a4d8b45d6", "55f2d3fd4bdc2d5f408b4567", "59fc81d786f774390775787e", "5704e554d2720bac5b8b456e"
FIND, PLANT, BOX = "5979ef4586f77431307dc513", "5979ef7986f77431307dc514", "5b478f6886f774464201225a"


def loc(m):
    return {"map": m, "positions": [{"x": 1.0, "y": 0.0, "z": 1.0}]}


DOC = {"tasks": {
    SWAG: {"id": SWAG, "name": "s", "neededKeys": [{"map": CUS, "keys": [K303, KTRAIL]}], "objectives": [
        {"id": FIND, "type": "findQuestItem", "requiredKeys": [[K303]], "maps": [CUS], "possibleLocations": [loc(CUS)]},
        {"id": PLANT, "type": "plantItem", "requiredKeys": [[KTRAIL]], "maps": [CUS], "zones": [{"map": CUS, "position": {"x": 180.0, "y": 0.0, "z": 150.0}}]}]},
    VIT: {"id": VIT, "name": "v", "neededKeys": [{"map": FAC, "keys": [K112]}], "objectives": [
        {"id": BOX, "type": "findQuestItem", "requiredKeys": [[K112]], "maps": [FAC, NIGHT, SHORE],
         "possibleLocations": [loc(FAC), loc(NIGHT), loc(SHORE)]}]},
    "other": {"id": "other", "name": "o", "neededKeys": [{"map": CUS, "keys": [KTRAIL, K112]}], "objectives": [
        {"id": "o1", "type": "plantItem", "requiredKeys": [[KTRAIL]], "maps": [SHORE]}]},
}}


def objs(t):
    return {o["id"]: o for o in t["objectives"]}


def main():
    before = copy.deepcopy(DOC)
    out = radar.all_tasks(DOC)
    assert DOC == before, "받아 둔 원본 문서를 바꾸면 안 된다"
    s = out[SWAG]
    assert s["neededKeys"] == [{"map": CUS, "keys": [K303]}], s["neededKeys"]
    assert objs(s)[PLANT]["requiredKeys"] == [[K303]] and objs(s)[FIND]["requiredKeys"] == [[K303]]
    assert objs(s)[PLANT]["zones"] == before["tasks"][SWAG]["objectives"][1]["zones"], "숨길 자리는 그대로"
    v = out[VIT]
    assert v["neededKeys"] == [] and objs(v)[BOX]["requiredKeys"] == []
    assert objs(v)[BOX]["maps"] == [FAC, NIGHT] and [p["map"] for p in objs(v)[BOX]["possibleLocations"]] == [FAC, NIGHT]
    assert out["other"] is DOC["tasks"]["other"], "다른 퀘스트는 그대로(같은 열쇠를 쓰더라도)"
    # 원본이 고쳐진 뒤 — 새 열쇠·새 맵이 와도 덮어쓰지 않는다
    nw = copy.deepcopy(DOC)
    nw["tasks"][VIT]["neededKeys"] = [{"map": SHORE, "keys": ["new"]}]
    o = nw["tasks"][VIT]["objectives"][0]
    o["requiredKeys"], o["maps"], o["possibleLocations"] = [["new"]], [SHORE], [loc(SHORE)]
    assert radar.all_tasks(nw)[VIT] == nw["tasks"][VIT]
    # id 가 {id: …} 꼴로 와도
    d2 = copy.deepcopy(DOC)
    d2["tasks"][VIT]["neededKeys"] = [{"map": {"id": FAC}, "keys": [{"id": K112}]}]
    d2["tasks"][VIT]["objectives"][0].update(requiredKeys=[[{"id": K112}]], maps=[{"id": FAC}, {"id": SHORE}], possibleLocations=[{**loc(FAC), "map": {"id": FAC}}])
    v2 = radar.all_tasks(d2)[VIT]
    assert v2["neededKeys"] == [] and objs(v2)[BOX]["maps"] == [{"id": FAC}] and len(objs(v2)[BOX]["possibleLocations"]) == 1
    # 빈 문서·퀘스트 없는 모드
    assert radar.all_tasks({}) == {} and radar.all_tasks(None) == {}
    print("test_task_key_fix: 전부 통과")


if __name__ == "__main__":
    main()
