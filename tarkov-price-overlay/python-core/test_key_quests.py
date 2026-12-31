"""조회한 열쇠의 퀘스트 판정(key_quests) — 네트워크 없이. python test_key_quests.py"""
import key_quests as K
import radar

K1, K2, K3, OLD, NEW = "5780cfa52459777dfb276eb1", "5a13ef0686f7746e5a411744", "5a0ee34586f774023b6ee092", "591382d986f774465a6413a7", "6aa2f6565d82e97ee9076820"
T = {
    "a": {"name": "a", "objectives": [{"type": "findItem", "items": [K1]}, {"type": "giveItem", "items": [K1]}]},
    "b": {"name": "b", "objectives": [{"type": "visit", "requiredKeys": [[K1]]}]},
    "c": {"name": "c", "objectives": [{"type": "visit", "requiredKeys": [[K2, {"id": K3}]]}]},
    "d": {"name": "d", "objectives": [{"type": "visit", "optional": True, "requiredKeys": [[K2]]}]},
    "e": {"name": "e", "objectives": [{"type": "sellItem", "items": [OLD] + [f"x{i}" for i in range(30)]}]},
    "f": {"name": "f", "objectives": [], "neededKeys": [{"keys": [{"id": K3}]}]},
    "g": {"name": "g", "objectives": [{"type": "visit", "requiredKeys": [[K1]]}, {"type": "plantItem", "items": [K1]}]},
}


def uses(k, opt=frozenset()):
    return {r["id"]: (r["uses"], r["need"], r["alts"]) for r in K.find_uses(k, T, set(opt))}


assert uses(K1) == {"a": (["give"], "required", []), "b": (["open"], "required", []), "g": (["open", "plant"], "required", [])}, uses(K1)
assert uses(K2) == {"c": (["open"], "any", [K3]), "d": (["open"], "optional", [])}, uses(K2)
assert uses(K3) == {"c": (["open"], "any", [K2]), "f": (["open"], "required", [])}, uses(K3)
assert uses(K1, {("b", K1)})["b"][1] == "optional", "'필수 아님'으로 확인한 열쇠"
assert uses(OLD) == {}, "아무 열쇠나 파는 목표는 세지 않는다"

assert K.verdict(OLD, []) == "none" and K.verdict(NEW, []) == "unsure" and K.verdict(NEW, [1]) == "used"
assert K.verdict("61a6446f4b5f8b70f451b166", []) == "unsure" and K.verdict("이상한값", []) == "unsure"

ch = {c["id"] for c in radar.story_doc()["chapters"]}
for k, rows in K.STORY.items():
    assert K.created_at(k), k
    for c, need, alts in rows:
        assert c in ch and need in ("required", "any", "maybe") and (need == "any") == (len(alts) > 1), (k, c)
        assert need != "any" or k in alts, k
assert not K.UNSURE & (set(K.STORY) | set(K.EXTRA_OPEN))

# 문서를 못 받았을 때 '쓰지 않음'이라고 하지 않는다
real = radar._doc, radar._jdoc
try:
    ITEMS = {"items": {k: {"types": ["keys"]} for k in (OLD, K1)}}
    docs = {"regular/items": ITEMS, "regular/tasks": {"tasks": {k: {"id": k, **v} for k, v in T.items()}}, "pvp-season/tasks": {"tasks": {"a": {"id": "a", **T["a"]}}}}
    radar._doc = lambda p: docs.get(p) or {}
    radar._jdoc = lambda m, s: docs.get(f"{m}/{s}") or {}
    st = lambda k, m="regular": radar.key_quest_info(k, "en", m)["state"]
    assert st(OLD) == "none" and st(K1) == "used" and st("zzz") == "not_key"
    ITEMS["items"][K2] = {"types": ["keys"]}
    assert st(K2, "pvp-season") == "unsure", "일반판에서만 쓰는 열쇠"
    keep = docs.pop("regular/tasks")
    assert st(OLD) == "nodata" and st(OLD, "pvp-season") == "unsure"
    docs["regular/tasks"] = keep
    docs.pop("regular/items")
    assert st(OLD) == "nodata"
finally:
    radar._doc, radar._jdoc = real
print("열쇠 퀘스트 판정 OK")
