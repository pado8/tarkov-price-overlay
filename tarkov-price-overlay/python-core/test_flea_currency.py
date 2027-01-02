"""시즌 플리마켓 화폐 판정: 시즌 자료의 플리 값이 유로 숫자로 오면 루블로 환산하고,
환율을 모르면 틀린 루블 값을 보이지 않게 비운다. 루블 자료·지난 시즌에 멈춘 자료·다른 모드는 그대로.
실제 자료를 받아 값만 바꿔 시험한다(받지 못하면 건너뜀). 플리 값이 하나도 없는 새 시즌 자료도 알아본다."""
import copy

import tarkov_json_fallback as F

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  {got!r} != {want!r}"))


try:
    real = copy.deepcopy(F._get_cached("regular/items"))  # 값이 채워진 일반 자료를 시즌 자료인 것처럼 넣어 시험한다(새 시즌 초에는 시즌 자료에 값이 없다)
    assert real["data"]["items"]
except Exception as e:  # noqa: BLE001
    print("건너뜀 — 자료를 받지 못함:", repr(e))
    raise SystemExit(0)

items = real["data"]["items"]
NOW = "2026-12-28T10:00:00.000Z"
priced = [k for k, v in items.items() if isinstance(v, dict) and v.get("avg24hPrice") and (v.get("basePrice") or 0) >= 100]
sample = priced[0]


def variant(scale: float, fresh: int, rate):
    """앞에서 fresh 개 아이템을 '방금 수집 + 값 × scale' 로 바꾼 자료. rate = 상인이 유로로 파는 줄들의 '루블 환산값 ÷ 유로 값'(None 이면 유로 줄 없음)."""
    d = copy.deepcopy(items)
    for k in priced[fresh:]:
        d[k]["lastScan"] = "2026-12-05T10:00:00.000Z"  # 나머지는 지난 시즌에 멈춘 값인 것처럼
    for k in priced[:fresh]:
        it = d[k]
        it["lastScan"] = NOW
        for f in ("avg24hPrice", "low24hPrice", "high24hPrice", "lastLowPrice"):
            if it.get(f):
                it[f] = max(1, round(it[f] * scale))
    for it in d.values():
        if isinstance(it, dict) and it.get("buyFromTrader"):
            it["buyFromTrader"] = [b for b in it["buyFromTrader"] if b.get("currency") != "EUR"]
    if rate is not None:
        for n, k in enumerate(priced[:9]):  # 환율이 줄마다 조금씩 다른 실제 자료처럼 — 중앙값이 rate
            d[k]["buyFromTrader"] = [{"trader": "x", "price": 100, "priceRUB": round(100 * rate * (0.8 + 0.05 * n)), "currency": "EUR"}]
    return d


eq("손대지 않은 루블 자료 → 루블", F._detect_flea_eur("pvp-season", items), None)
eq("새로 수집된 루블 값 → 루블", F._detect_flea_eur("pvp-season", variant(1.0, 800, 150)), None)
eq("새로 수집된 값이 1/150 → 유로 + 환율", F._detect_flea_eur("pvp-season", variant(1 / 150, 800, 150)), ("EUR", 150.0))
eq("유로인데 환율 없음", F._detect_flea_eur("pvp-season", variant(1 / 150, 800, None)), ("EUR", None))
eq("환율을 곱해도 보통 값이 안 됨(1/150 인데 환율 19) → 환율 없음", F._detect_flea_eur("pvp-season", variant(1 / 150, 800, 19)), ("EUR", None))
eq("시즌 환율이 낮은 자료(1/19, 환율 19) → 유로 + 환율", F._detect_flea_eur("pvp-season", variant(1 / 19, 800, 19)), ("EUR", 19.0))
eq("값이 1/19 인데 유로 줄 없음 → 환율 없음(비움)", F._detect_flea_eur("pvp-season", variant(1 / 19, 800, None)), ("EUR", None))
eq("환산이 안 된 유로 줄(배수 1)은 환율로 안 씀", F._eur_rate(variant(1.0, 800, 1)), None)
eq("새 수집이 너무 적음(30개) → 판정 안 함", F._detect_flea_eur("pvp-season", variant(1 / 150, 30, 150)), None)
eq("일반 모드는 값이 작아도 판정 안 함", F._detect_flea_eur("regular", variant(1 / 150, 800, 150)), None)
eq("값이 절반으로 떨어진 것(폭락)은 유로가 아님", F._detect_flea_eur("pvp-season", variant(0.5, 800, 150)), None)

# 카탈로그까지: 환산값·원래 유로 값·판정 기억
real_get = F._get_cached


def run(doc_items):
    fake = {"data": dict(real["data"], items=doc_items)}
    F._get_cached = lambda path: fake if path == "pvp-season/items" else real_get(path)
    try:
        out, _, _ = F.fetch_catalog("en", "pvp-season")
    finally:
        F._get_cached = real_get
    return {x["id"]: x for x in out}


eur_doc = variant(1 / 150, 800, 150)
cat = run(eur_doc)
raw = eur_doc[sample]["avg24hPrice"]
eq("유로 자료: 카드 값은 루블 환산", cat[sample]["avg24hPrice"], round(raw * 150))
eq("유로 자료: 원래 유로 값 보존", cat[sample]["fleaEur"], raw)
eq("유로 자료: 판정 기억", F.flea_currency("pvp-season"), ("EUR", 150.0))
cat = run(variant(1 / 150, 800, None))
eq("환율 없음: 플리 값을 비움", (cat[sample]["avg24hPrice"], cat[sample]["lastLowPrice"]), (None, None))
eq("환율 없음: 판정 기억", F.flea_currency("pvp-season"), ("EUR", None))
cat = run(variant(1.0, 800, 150))
eq("루블 자료: 값 그대로", cat[sample]["avg24hPrice"], items[sample]["avg24hPrice"])
eq("루블 자료: 유로 칸 없음·판정 지움", (cat[sample]["fleaEur"], F.flea_currency("pvp-season")), (None, None))
# 새 시즌: 플리 값이 하나도 없으면 '플리마켓이 아직 안 열림'으로 안다
eq("값이 있는 자료: 비어 있지 않음", F.flea_empty("pvp-season"), False)
blank = copy.deepcopy(items)
for it in blank.values():
    if isinstance(it, dict):
        for f in ("avg24hPrice", "low24hPrice", "high24hPrice", "lastLowPrice"):
            it[f] = None
run(blank)
eq("플리 값이 하나도 없는 시즌 자료", F.flea_empty("pvp-season"), True)
eq("받은 적 없는 모드는 False", F.flea_empty("pve") if "pve" not in F._flea_priced else False, False)
# 시즌 플리마켓이 플레이어에게 닫혀 있을 때 수집기가 상인 판매 줄을 플리 값으로 올린다 → 시세로 쓰지 않는다
def _it(avg, low, trader, cur="EUR"):
    return {"basePrice": 1000, "avg24hPrice": avg, "lastLowPrice": low, "low24hPrice": 9000, "high24hPrice": avg,
            "buyFromTrader": [{"price": trader, "currency": cur, "priceRUB": trader * 184}] if trader else []}
eq("상인 값과 같은 플리 값 = 상인 줄", F._is_trader_echo(_it(205, 205, 205)), True)
eq("값이 다르면 플레이어 매물", F._is_trader_echo(_it(230, 230, 205)), False)
eq("마지막 최저가가 다르면 플레이어 매물", F._is_trader_echo(_it(205, 190, 205)), False)
eq("상인이 안 파는 아이템은 해당 없음", F._is_trader_echo(_it(205, 205, None)), False)
_echo = {f"e{i}": _it(100 + i, 100 + i, 100 + i) for i in range(60)}
_mix = dict(_echo, p1=_it(500, 480, 100))
_c = F._drop_trader_echo("pvp-season", _mix)
eq("상인 줄뿐이고 남는 매물이 한 줌 → 전부 비움(플리마켓 닫힘)", sum(1 for v in _c.values() if v.get("avg24hPrice")), 0)
eq("원본은 안 바뀜", _mix["e1"]["avg24hPrice"], 101)
_open = dict(_echo, **{f"p{i}": _it(500 + i, 480, 100) for i in range(30)})
eq("플레이어 매물이 충분하면 상인 줄만 비움", sum(1 for v in F._drop_trader_echo("pvp-season", _open).values() if v.get("avg24hPrice")), 30)
# 환율이 바뀌어 상인 값이 조금 달라진 뒤에도 닫힘으로 본다
_drift = {f"d{i}": _it(100 + i, 100 + i, 99 + i if i % 2 else 100 + i) for i in range(200)}
eq("환율로 조금 달라진 상인 줄 = 닫힘", sum(1 for v in F._drop_trader_echo("pvp-season", dict(_drift, p1=_it(1263, 1263, 172))).values() if v.get("avg24hPrice")), 0)
_near = dict(_drift, **{f"p{i}": _it(500 + i, 480, 100) for i in range(30)})
eq("열린 뒤에는 상인 값과 똑같은 것만 비움", sum(1 for v in F._drop_trader_echo("pvp-season", _near).values() if v.get("avg24hPrice")), 130)
eq("다른 모드는 손대지 않음", F._drop_trader_echo("regular", _mix) is _mix, True)
# 조회 응답을 만드는 쪽(main)이 같은 판정을 실제로 받아 가는지 — 이름을 못 찾아 늘 꺼져 있던 적이 있다
import main as _M
_keep_p, _keep_c = dict(F._flea_priced), dict(F._flea_currency)
F._flea_priced["pvp-season"] = 0
F._flea_currency.pop("pvp-season", None)
eq("main: 플리 값 0 → 미개방", _M._flea_empty_for("pvp-season"), True)
F._flea_priced["pvp-season"] = 300
eq("main: 플리 값 있음 → 미개방 아님", _M._flea_empty_for("pvp-season"), False)
F._flea_currency["pvp-season"] = ("EUR", 184.0)
eq("main: 유로 + 환율", _M._flea_currency_for("pvp-season"), "EUR")
F._flea_currency["pvp-season"] = ("EUR", None)
eq("main: 유로인데 환율 없음", _M._flea_currency_for("pvp-season"), "EUR?")
F._flea_currency.pop("pvp-season", None)
eq("main: 판정 없음 · 일반 모드", (_M._flea_currency_for("pvp-season"), _M._flea_currency_for("regular"), _M._flea_empty_for("regular") if "regular" not in _keep_p else False), (None, None, False))
F._flea_priced.clear(); F._flea_priced.update(_keep_p); F._flea_currency.clear(); F._flea_currency.update(_keep_c)
print("실패", fails)
raise SystemExit(1 if fails else 0)
