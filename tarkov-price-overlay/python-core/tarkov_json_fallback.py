"""json.tarkov.dev fallback source for when the GraphQL API is unavailable.

Background: tarkov.dev's GraphQL endpoint (api.tarkov.dev/graphql) had a
multi-day outage in 2026-07 returning HTTP 503 "GraphQL server unavailable"
(the-hideout/tarkov-api#474). During that window every price lookup failed.
The project's own maintainers pointed at json.tarkov.dev as the live fallback —
"tarkov.dev is based on this JSON API, not the GraphQL" — so this module fetches
the same catalog from there and reshapes it into the GraphQL item shape that
`tarkov_api._build_cache_entry` already consumes. That reuse means the price
card renders identically; only the barter/quest/craft/hideout ENRICHMENTS are
absent in fallback mode (those live in separate JSON datasets we intentionally
skip to keep the fallback lean and reliable — the core flea + trader prices,
caliber and dimensions all come through).

Shape reference (verified against live data 2026-07):
- `{mode}/items`        -> {data: {items: {id: {name<key>, shortName<key>,
                            avg24hPrice, low24hPrice, high24hPrice, lastLowPrice,
                            lastOfferCount, changeLast48hPercent, width, height,
                            weight, gridImageLink, types, properties{caliber},
                            containsItems[{item:id, count}],
                            sellToTrader[{trader:id, priceRUB}],
                            buyFromTrader[{trader:id, priceRUB, minTraderLevel}]}}}}
- `{mode}/items_{lang}` -> {data: {"<key>": "<localized string>"}}  (name lookup)
- `{mode}/traders`      -> {data: {id: {name<key>}}}
- `{mode}/traders_{lang}` -> {data: {"<key>": "<localized trader name>"}}
"""

import json
import re
import threading
import time

import requests

_JSON_BASE = "https://json.tarkov.dev"
# A real User-Agent — the GraphQL API's Cloudflare rate-limits the bare
# python-requests UA under load; the maintainers' own client sets one too.
_HEADERS = {"User-Agent": "tarkov-price-overlay-fallback"}

_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def _clean(s: str) -> str:
    """번역 문자열의 제어 문자를 빼고 공백을 정리한다('CPU \\x08fan 쿨러' 같은 원본 오류)."""
    return re.sub(r"\s+", " ", _CTRL.sub("", s)).strip()

# The item catalog (prices + trader ids) is language-AGNOSTIC, so the ko/en ×
# regular/pve refresher would otherwise pull the ~15 MB items dump four times a
# cycle. Cache the raw docs per game_mode for a short window so sibling-language
# refreshes reuse them. Locale files (per lang) are small and fetched each time.
_RAW_TTL_SEC = 120
_raw_lock = threading.Lock()
_raw_cache: dict[str, tuple[float, dict]] = {}  # key: "<mode>/items" or "<mode>/traders"
# 플리 수수료 계수(Ti, Tr) — items 덤프 최상위 fleaMarket. fetch_catalog 가 받을 때 채우고,
# 카드 조회(/lookup)는 이 값만 읽는다(_get_cached 는 만료되면 네트워크를 타므로 조회 경로에서 부르지 않는다).
_flea_fee_rates: dict[str, tuple[float, float]] = {}


# 2차 출처: json.tarkov.dev 가 안 될 때만 읽는 우리 미러. 배포 저장소의 data-mirror 사전
# 릴리즈 자산으로, GitHub Actions 가 매일 12:17 KST 에 갱신한다. 파일명은 경로의 '/' 를 '__' 로.
# 배경: GraphQL(api.tarkov.dev)이 죽어 있어 json.tarkov.dev 가 단일 출처다.
_MIRROR_BASE = "https://github.com/pado8/tarkov-price-overlay-releases/releases/download/data-mirror"
_mirror_used = False  # 진단용: 이번 프로세스에서 미러를 한 번이라도 썼는지


def _get_json(url: str, timeout: float, total: float):
    """requests 의 timeout 은 '바이트 사이 간격'이라 조금씩 흘리는 서버면 끝나지 않는다(timeout=2 에
    8초) → 받는 동안 전체 시간(total)을 넘으면 끊는다."""
    t0 = time.monotonic()
    with requests.get(url, headers=_HEADERS, timeout=timeout, stream=True) as r:
        r.raise_for_status()
        buf = bytearray()
        # 도착한 만큼만 읽는다(read1) — urllib3 2.x 의 iter_content 는 크기를 채우거나(크기 지정) 끝까지(None) 기다려 상한 검사가 늦었다
        while True:
            chunk = r.raw.read1(65536, decode_content=True)
            if not chunk:
                break
            buf += chunk
            if time.monotonic() - t0 > total:
                raise TimeoutError(f"download took over {total}s: {url}")
    return json.loads(bytes(buf))


def _get(path: str) -> dict:
    try:
        return _get_json(f"{_JSON_BASE}/{path}", 60, 120)
    except Exception as e:  # noqa: BLE001
        # 404(없는 로케일 등)는 미러에도 없을 가능성이 커 그대로 올린다 — 호출자가 영어로 대체한다.
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status == 404:
            raise
        global _mirror_used
        print(f"[fallback] json.tarkov.dev {path} failed: {e!r} - trying mirror")
        doc = _get_json(f"{_MIRROR_BASE}/{path.replace('/', '__')}.json", 90, 150)
        _mirror_used = True
        return doc


def _get_cached(path: str) -> dict:
    now = time.time()
    with _raw_lock:
        hit = _raw_cache.get(path)
        if hit and (now - hit[0]) < _RAW_TTL_SEC:
            return hit[1]
    doc = _get(path)
    with _raw_lock:
        _raw_cache[path] = (now, doc)
    return doc


def _get_locale(path: str) -> dict:
    """Translation-key -> localized string map. Falls back to English on any
    failure (a missing/404 locale must not blank every name).

    Cached like the raw dumps: a refresh cycle resolves names for 4
    (lang, game_mode) combos and would otherwise re-download the same small
    locale files a dozen times per pass."""
    try:
        return (_get_cached(path) or {}).get("data") or {}
    except Exception:
        return {}


def _hideout_parts(mode: str, lang: str) -> tuple[dict[str, list[dict]], list[dict], dict[str, str]]:
    """(item_index, station_list, station_name) from `{mode}/hideout` — the shape
    `_fetch_hideout_index` returns, plus id→name for craft station labels.
    Raises when the hideout dump itself is unreachable."""
    h_data = (_get_cached(f"{mode}/hideout").get("data")) or {}
    h_loc = _get_locale(f"{mode}/hideout_{lang}")
    h_en = h_loc if lang == "en" else _get_locale(f"{mode}/hideout_en")

    def s_name(key):
        v = h_loc.get(key) or h_en.get(key) or key
        return v.strip() if isinstance(v, str) else v

    index: dict[str, list[dict]] = {}
    stations: list[dict] = []
    station_name: dict[str, str] = {}
    for sid, st in h_data.items():
        if not isinstance(st, dict):
            continue
        nm = s_name(st.get("name")) or "?"
        station_name[sid] = nm
        levels = st.get("levels") or []
        stations.append({
            "id": sid, "name": nm,
            "maxLevel": max((lv.get("level") or 0 for lv in levels), default=0),
        })
        for lv in levels:
            level = lv.get("level") or 1
            for r in lv.get("itemRequirements") or []:
                iid = r.get("item")
                if not iid:
                    continue
                attrs = r.get("attributes") or {}
                index.setdefault(iid, []).append({
                    "station": nm, "station_id": sid, "level": level,
                    "station_slug": st.get("normalizedName") or "",  # 가이드 /guide/hideout/<slug>/
                    "count": r.get("count") or 1,
                    "fir": bool(attrs.get("foundInRaid")),
                })
    for needs in index.values():
        needs.sort(key=lambda n: (n["station"], n["level"]))
    stations.sort(key=lambda s: s["name"])
    return index, stations, station_name


def fetch_hideout_index(lang: str, game_mode: str = "regular") -> tuple[dict[str, list[dict]], list[dict]]:
    """11-06: 은신처 색인만 json 으로 — 카탈로그 갱신 전(캐시 빔)에 은신처 패널·시설 목록이
    죽은 GraphQL 로만 가던 경로를 대신한다. 빈 결과면 예외(호출 쪽이 다음 출처로 넘어가게)."""
    mode = game_mode if game_mode in ("pve", "pvp-season") else "regular"
    index, stations, _ = _hideout_parts(mode, lang)
    if not stations:
        raise RuntimeError(f"json hideout empty ({lang},{mode})")
    return index, stations


def _build_enrichments(mode: str, lang: str, en_loc: dict, item_loc: dict,
                       trader_name: dict) -> dict:
    """Reverse indexes so a lookup can answer "what else does this item do?".

    json.tarkov.dev serves these as separate flat datasets keyed by id, while
    `_build_cache_entry` expects them already attached per item in the GraphQL
    shape (bartersFor/bartersUsing/craftsFor/usedInTasks). We invert them once
    per refresh — a few hundred rows each, so the cost is negligible next to
    the item dump — and hand back per-item lists.

    Every dataset here is optional: a failure degrades that one panel to empty
    rather than losing the whole (far more valuable) price catalog.
    """
    def loc_name(key):
        if key is None:
            return None
        v = item_loc.get(key) or en_loc.get(key) or key
        return _clean(v) if isinstance(v, str) else v

    out = {
        "barters_for": {},    # item_id -> [GraphQL bartersFor entries]
        "barters_using": {},  # item_id -> [GraphQL bartersUsing entries]
        "crafts_for": {},     # item_id -> [GraphQL craftsFor entries]
        "crafts_using": {},   # item_id -> [GraphQL craftsUsing entries] (재료 쪽 역색인)
        "tasks_for": {},      # item_id -> [GraphQL usedInTasks entries]
        "hideout_index": {},  # item_id -> [{station, station_id, level, count, fir}]
        "stations": [],       # [{id, name, maxLevel}]
    }

    # Item id -> {name, shortName} for barter/craft ingredient lists.
    def item_ref(iid: str, items: dict) -> dict | None:
        it = items.get(iid)
        if not isinstance(it, dict):
            return None
        return {"name": loc_name(it.get("name")), "shortName": loc_name(it.get("shortName"))}

    items_doc = _get_cached(f"{mode}/items")
    items = ((items_doc.get("data") or {}).get("items")) or {}

    # ── tasks: names are translated, so pull the locale like items do ──
    task_name: dict[str, str] = {}
    try:
        tasks_doc = _get_cached(f"{mode}/tasks")
        tasks = ((tasks_doc.get("data") or {}).get("tasks")) or {}
        import missing_tasks  # tarkov.dev 문서에서 빠진 퀘스트 보충 — 카드의 '필요한 퀘스트'에도

        tasks = missing_tasks.merge_tasks(tasks, mode)
        t_loc = {**missing_tasks.loc(lang), **(_get_locale(f"{mode}/tasks_{lang}") or {})}
        if lang == "ko":  # 지도·직접 추가 목록과 같은 한국어 보정(영어로 남은 이름 + 게임 화면 표기)
            import quest_ko

            t_loc = quest_ko.overlay(t_loc)
        t_en = t_loc if lang == "en" else {**missing_tasks.loc("en"), **(_get_locale(f"{mode}/tasks_en") or {})}

        def t_name(key):
            v = t_loc.get(key) or t_en.get(key) or key
            return v.strip() if isinstance(v, str) else v

        for tid, task in tasks.items():
            if not isinstance(task, dict):
                continue
            nm = t_name(task.get("name"))
            task_name[tid] = nm
            # Objectives carry plain item-id strings; the entry builder expects
            # objects with an `id`, and only item-bearing objectives matter.
            objs = []
            referenced: set[str] = set()
            for o in task.get("objectives") or []:
                ids = o.get("items")
                # 표시(mark) 목표는 쓸 마커(MS2000·신호 방해기)를 markerItem 에만 둔다
                # (items 에도 있는 건 Ease the Move 3개뿐). 표시하면 마커가 없어진다.
                if (not isinstance(ids, list) or not ids) and isinstance(o.get("markerItem"), str):
                    ids = [o["markerItem"]]
                # 건스미스 조립 무기(buildWeapon 의 item — 조립해 넘기므로 없어짐)와
                # 쏘는 신호탄(useItem 의 useAny — 쏘면 없어짐)도 카드 '필요한 퀘스트'에. 둘 다 찾기·건네기처럼 퀘스트마다 가장 큰 수로
                # 센다(_build_cache_entry 의 그 밖 분기) — The Price of Independence 처럼 쏠 자리가 둘인 퀘스트가 둘 다 필요한지
                # 택일인지 자료로 알 수 없어 더하지 않는다. 열쇠(requiredKeys)·사용 무기(usingWeapon)는 가지고만 있으면 돼 그대로 뺀다.
                if (not isinstance(ids, list) or not ids) and o.get("type") == "buildWeapon" and isinstance(o.get("item"), str):
                    ids = [o["item"]]
                if (not isinstance(ids, list) or not ids) and o.get("type") == "useItem" and isinstance(o.get("useAny"), list):
                    ids = [s for s in o["useAny"] if isinstance(s, str)]
                if not isinstance(ids, list) or not ids:
                    continue
                objs.append({
                    "type": o.get("type") or "",
                    "count": o.get("count") or 0,
                    "foundInRaid": bool(o.get("foundInRaid")),
                    "items": [{"id": s} for s in ids if isinstance(s, str)],
                })
                referenced.update(s for s in ids if isinstance(s, str))
            if not referenced:
                continue
            entry = {
                "id": tid,
                "name": nm,
                "normalizedName": task.get("normalizedName"),  # 가이드 퀘스트 페이지 슬러그
                "minPlayerLevel": task.get("minPlayerLevel") or 0,
                "kappaRequired": bool(task.get("kappaRequired")),
                "trader": {"name": trader_name.get(task.get("trader"), "")},
                "objectives": objs,
            }
            for iid in referenced:
                out["tasks_for"].setdefault(iid, []).append(entry)
    except Exception as e:
        print(f"[fallback] tasks enrichment skipped ({lang},{mode}): {e!r}")

    def task_unlock_ref(tid):
        if not tid:
            return None
        return {"id": tid, "name": task_name.get(tid, "")}

    out["task_unlock_ref"] = task_unlock_ref  # 상인 현금 판매(fetch_catalog)도 같은 이름표를 쓴다

    # ── barters: offeredItem = what you get, requiredItems = what you pay ──
    try:
        barters = (_get_cached(f"{mode}/barters").get("data")) or []
        for b in barters:
            if not isinstance(b, dict):
                continue
            trader = {"name": trader_name.get(b.get("trader"), "?")}
            level = b.get("minTraderLevel") or 1
            unlock = task_unlock_ref(b.get("taskUnlock"))
            req = []
            for ri in b.get("requiredItems") or []:
                ref = item_ref(ri.get("item"), items)
                if ref:
                    req.append({"count": ri.get("count") or 1, "item": ref})
            offered = b.get("offeredItem") or {}
            oid = offered.get("item")
            # bartersFor: this barter yields the item
            if oid and req:
                out["barters_for"].setdefault(oid, []).append({
                    "trader": trader, "level": level, "taskUnlock": unlock,
                    "requiredItems": req,
                })
            # bartersUsing: the item is an ingredient → show what it buys
            oref = item_ref(oid, items) if oid else None
            if oref:
                reward = [{"count": offered.get("count") or 1, "item": oref}]
                for ri in b.get("requiredItems") or []:
                    iid = ri.get("item")
                    if iid:
                        out["barters_using"].setdefault(iid, []).append({
                            "trader": trader, "level": level, "taskUnlock": unlock,
                            # Same shape as the GraphQL query so the cache
                            # builder reads how many of THIS item the barter
                            # needs identically on both paths.
                            "requiredItems": [
                                {"count": ri.get("count") or 1, "item": {"id": iid}}
                            ],
                            "rewardItems": reward,
                        })
    except Exception as e:
        print(f"[fallback] barters enrichment skipped ({mode}): {e!r}")

    # ── hideout: station names are translated; also feeds craft station names ──
    station_name: dict[str, str] = {}
    try:
        out["hideout_index"], out["stations"], station_name = _hideout_parts(mode, lang)
    except Exception as e:
        print(f"[fallback] hideout enrichment skipped ({lang},{mode}): {e!r}")

    # ── crafts: productItem = what the station makes ──
    try:
        crafts = (_get_cached(f"{mode}/crafts").get("data")) or []
        for c in crafts:
            if not isinstance(c, dict):
                continue
            product = (c.get("productItem") or {}).get("item")
            if not product:
                continue
            req = []
            for ri in c.get("requiredItems") or []:
                ref = item_ref(ri.get("item"), items)
                if ref:
                    req.append({"count": ri.get("count") or 1, "item": ref})
            if not req:
                continue
            sid = c.get("station")
            station = {"id": sid or "", "name": station_name.get(sid, "?")}
            unlock = task_unlock_ref(c.get("taskUnlock"))  # 퀘스트를 깨야 열리는 제작
            out["crafts_for"].setdefault(product, []).append({
                "station": station,
                "level": c.get("level") or 1,
                "duration": c.get("duration") or 0,
                "taskUnlock": unlock,
                "gameEditions": c.get("gameEditions"),
                "requiredItems": req,
            })
            # 재료 쪽 역색인(GraphQL craftsUsing과 같은 모양).
            # 같은 재료가 레시피에 두 줄로 있어도 엔트리는 한 번만 — 개수는
            # _build_cache_entry가 requiredItems에서 id로 합산한다.
            prod_ref = item_ref(product, items)
            if prod_ref:
                using_entry = {
                    "station": station,
                    "level": c.get("level") or 1,
                    "duration": c.get("duration") or 0,
                    "taskUnlock": unlock,
                    "gameEditions": c.get("gameEditions"),
                    "requiredItems": [
                        {"count": ri.get("count") or 1, "item": {"id": ri.get("item")}}
                        for ri in c.get("requiredItems") or [] if ri.get("item")
                    ],
                    "rewardItems": [{
                        "count": (c.get("productItem") or {}).get("count") or 1,
                        "item": prod_ref,
                    }],
                }
                for iid in {ri.get("item") for ri in c.get("requiredItems") or [] if ri.get("item")}:
                    out["crafts_using"].setdefault(iid, []).append(using_entry)
    except Exception as e:
        print(f"[fallback] crafts enrichment skipped ({mode}): {e!r}")

    return out


def _remember_flea_fee_rates(mode: str, items_doc: dict) -> None:
    fm = ((items_doc or {}).get("data") or {}).get("fleaMarket") or {}
    try:
        ti = float(fm.get("sellOfferFeeRate"))
        tr = float(fm.get("sellRequirementFeeRate"))
    except (TypeError, ValueError):
        return
    if 0 < ti < 1 and 0 < tr < 1:
        _flea_fee_rates[mode] = (ti, tr)


_market_ts: dict[str, float] = {}

# 시즌 플리마켓 화폐. 게임 1.4.0.0 부터 시즌 모드 플리는 유로로 거래한다. 자료가 유로 숫자로 오는지 루블 환산으로
# 오는지는 자료에 적혀 있지 않아 값으로 가린다: 플리 값은 보통 기준가(basePrice, 루블)의 두 배쯤이다(중앙값 2 안팎).
# 최근에 수집된 아이템들의 '플리 값 ÷ 기준가' 중앙값이 뚜렷이 낮고(0.4 아래), 유로 환율을 곱하면 보통 범위(0.5~8)로
# 돌아오면 유로로 보고 루블로 환산한다. 환율은 그 모드 자료에서 상인이 유로로 파는 줄들의
# '루블 환산값 ÷ 유로 값' 중앙값(모드마다 다르다 — 일반 180 안팎, 시즌은 훨씬 낮을 수 있다).
# 환율이 없거나 곱해도 보통 범위가 안 되는데 값이 루블일 수 없게 낮으면(0.15 아래) 틀린 ₽ 를 보이느니 플리 값을 비운다.
EUR_ITEM_ID = "569668774bdc2da2298b4568"
FLEA_EUR_RATIO = 0.4
FLEA_EUR_RATIO_NORATE = 0.15
FLEA_RATIO_OK = (0.5, 8.0)
FLEA_EUR_MIN_SAMPLES = 50
_flea_currency: dict[str, tuple[str, float | None]] = {}


def _eur_rate(items: dict) -> float | None:
    """그 모드 자료에서 1유로의 루블 값 — 상인이 유로로 파는 줄들의 '루블 환산값 ÷ 유로 값' 중앙값. 줄이 모자라면 None."""
    rs: list[float] = []
    for it in (items or {}).values():
        for b_ in (it.get("buyFromTrader") or []) if isinstance(it, dict) else []:
            if isinstance(b_, dict) and b_.get("currency") == "EUR":
                pr, rub = b_.get("price"), b_.get("priceRUB")
                if isinstance(pr, (int, float)) and isinstance(rub, (int, float)) and pr >= 5 and rub > 0:
                    rs.append(rub / pr)
    if len(rs) < 5:
        return None
    rs.sort()
    r = rs[len(rs) // 2]
    return float(r) if r > 1.5 else None  # 1 안팎이면 환산이 안 된 자료다


def _detect_flea_eur(mode: str, items: dict) -> tuple[str, float | None] | None:
    """시즌 자료의 플리 값이 유로면 ("EUR", 1유로의 루블 값 또는 None), 루블이면 None."""
    if mode != "pvp-season":
        return None
    from datetime import datetime
    rows: list[tuple[float, float]] = []
    for it in (items or {}).values():
        if not isinstance(it, dict):
            continue
        avg, base, scan = it.get("avg24hPrice"), it.get("basePrice"), it.get("lastScan")
        if not avg or not base or base < 100 or not isinstance(scan, str) or len(scan) < 19:
            continue
        try:
            rows.append((datetime.fromisoformat(scan.replace("Z", "+00:00")).timestamp(), avg / base))
        except ValueError:
            continue
    if not rows:
        return None
    newest = max(ts for ts, _ in rows)
    recent = sorted(r for ts, r in rows if ts >= newest - 3 * 86400)  # 지난 시즌에 멈춘 값은 빼고 본다
    if len(recent) < FLEA_EUR_MIN_SAMPLES:
        return None
    med = recent[len(recent) // 2]
    if med >= FLEA_EUR_RATIO:
        return None
    rate = _eur_rate(items)
    if rate is not None and FLEA_RATIO_OK[0] <= med * rate <= FLEA_RATIO_OK[1]:
        return ("EUR", rate)
    return ("EUR", None) if med < FLEA_EUR_RATIO_NORATE else None


def flea_currency(game_mode: str) -> tuple[str, float | None] | None:
    """그 모드 플리 값을 유로로 판정했으면 ("EUR", 환율 또는 None). 루블이거나 아직 모르면 None. 네트워크를 타지 않는다."""
    mode = game_mode if game_mode in ("pve", "pvp-season") else "regular"
    return _flea_currency.get(mode)


_FLEA_KEYS = ("avg24hPrice", "low24hPrice", "high24hPrice", "lastLowPrice")
_FLEA_OPEN_MIN = 20  # 상인 줄이 대부분인 자료에서 플레이어 매물로 볼 값이 이보다 적으면 플리마켓이 닫힌 것으로 본다


_ECHO_NEAR = 0.03  # 상인의 유로·달러 가격은 환율을 따라 조금씩 바뀐다 — 수집한 때와 지금의 차이로 볼 폭


def _is_trader_echo(it: dict, near: bool = False) -> bool:
    """이 아이템의 '플리 값'이 실제로는 상인의 판매 줄인가 — 평균과 마지막 최저가가 같고 상인이 파는 값과 똑같다.
    시즌 플리마켓이 플레이어에게 아직 닫혀 있을 때 수집기가 상인 매물만 보고 이런 값을 올린다.
    near=True 면 값이 조금 다른 것(_ECHO_NEAR 안이거나 1 차이)도 상인 줄로 본다. 플레이어가 상인 값 근처에 올린 매물과
    구별되지 않으므로 '플리마켓이 닫혀 있나'를 판단할 때만 쓴다."""
    avg = it.get("avg24hPrice")
    if not isinstance(avg, (int, float)) or not avg:
        return False
    if it.get("lastLowPrice") not in (None, avg):  # 24시간 최저·최고에는 지난 시즌 값이 남아 있을 수 있어 보지 않는다
        return False
    prices = [b_["price"] for b_ in it.get("buyFromTrader") or [] if isinstance(b_, dict) and isinstance(b_.get("price"), (int, float))]
    if near:
        return any(abs(p - avg) <= max(1, avg * _ECHO_NEAR) for p in prices)
    return avg in prices


def _drop_trader_echo(mode: str, items: dict) -> dict:
    """시즌 자료에서 상인 판매 줄이 플리 값으로 올라온 아이템의 플리 값을 비운다(_is_trader_echo). 다른 모드는 그대로."""
    if mode != "pvp-season":
        return items
    echo = [k for k, it in items.items() if isinstance(it, dict) and _is_trader_echo(it)]
    if not echo:
        return items
    out = dict(items)
    # 상인 줄을 빼고 남는 값이 한 줌이면(플레이어 매물이 사실상 없음) 그것도 시세로 쓰지 않는다 — 플리마켓이 닫힌 상태로 본다
    priced = [k for k, it in items.items() if isinstance(it, dict) and it.get("avg24hPrice")]
    players = sum(1 for k in priced if not _is_trader_echo(items[k], near=True))
    if len(priced) - players >= FLEA_EUR_MIN_SAMPLES and players < _FLEA_OPEN_MIN:
        echo = priced
    for k in echo:
        out[k] = dict(items[k], **{f: None for f in _FLEA_KEYS})
    print(f"[fallback] {mode}: {len(echo)} flea values are trader offers, dropped")
    return out


_flea_priced: dict[str, int] = {}


def flea_empty(game_mode: str) -> bool:
    """그 모드 목록에 플리 값이 있는 아이템이 하나도 없다(시즌이 새로 열려 플리마켓이 아직 닫혀 있을 때).
    목록을 아직 안 받았으면 False. 네트워크를 타지 않는다."""
    mode = game_mode if game_mode in ("pve", "pvp-season") else "regular"
    return _flea_priced.get(mode) == 0


def _remember_market_ts(mode: str, items: dict) -> None:
    """그 모드 시장 가격이 마지막으로 갱신된 때를 기억한다.
    시즌이 끝나 시즌 모드가 닫히면 시즌 시세가 멈추는데, 우리가 목록을 받은 시각(price_age)은 그대로 새로워
    카드가 멈춘 값을 아무 표시 없이 보이게 된다.
    tarkov.dev 는 값이 그대로여도 파일을 다시 만들 때마다 updated 를 새로 찍는다
    — 실제 플리 수집 시각은 lastScan. 그래서
    시세(avg24hPrice)가 있는 아이템의 lastScan 을 쓰고, lastScan 이 하나도 없을 때만 updated 최댓값으로 물러난다.
    lastScan 은 **최댓값이 아니라 중앙값**으로 본다. 수집이 일부만 다시 돌면
    최댓값은 '방금'이 되어 정상으로 판정한다. 중앙값 = 시세 있는 아이템의 절반이
    그 시각 뒤에 수집됐다는 뜻. 시즌은 평소에도 수집이 느리다(중앙값 9시간쯤 —
    그래서 화면 기준 MARKET_STALE_SEC·SEASON_FROZEN_SEC 는 24·48시간)."""
    from datetime import datetime

    def stamps(key: str, priced_only: bool) -> list[float]:
        out: list[float] = []
        for it in (items or {}).values():
            if not isinstance(it, dict) or (priced_only and not it.get("avg24hPrice")):
                continue
            u = it.get(key)
            if isinstance(u, str) and len(u) >= 19:
                try:
                    out.append(datetime.fromisoformat(u.replace("Z", "+00:00")).timestamp())
                except ValueError:
                    continue
        return out

    scans = sorted(stamps("lastScan", True))
    best = scans[len(scans) // 2] if scans else max(stamps("updated", False), default=0.0)
    if best > 0:
        _market_ts[mode] = best


def market_ts(game_mode: str) -> float | None:
    """그 모드 시장 가격이 마지막으로 갱신된 epoch(마지막으로 받은 목록 기준). 아직 모르면 None. 네트워크를 타지 않는다."""
    mode = game_mode if game_mode in ("pve", "pvp-season") else "regular"
    return _market_ts.get(mode)


def flea_fee_rates(game_mode: str) -> tuple[float, float] | None:
    """판매 수수료 계수 (Ti=sellOfferFeeRate, Tr=sellRequirementFeeRate). 카탈로그를 아직 안 받았으면 None.
    네트워크를 타지 않는다 — 카드 조회 경로에서 부른다."""
    mode = game_mode if game_mode in ("pve", "pvp-season") else "regular"
    return _flea_fee_rates.get(mode)


def fetch_catalog(lang: str, game_mode: str) -> tuple[list[dict], dict, list[dict]]:
    """Fetch the whole catalog from json.tarkov.dev.

    Returns (items, hideout_index, station_list) where `items` are in the
    GraphQL shape `_build_cache_entry` reads — including the barter/quest/craft
    enrichments — and the hideout pair mirrors `_fetch_hideout_index` so the
    caller can serve the hideout panel too while GraphQL is unreachable.

    Raises on hard failure (items dump unreachable) so the caller keeps serving
    stale cache instead of overwriting it with nothing."""
    # pvp-season 을 regular로 조용히 강등하면 시즌 조회가 엉뚱한 경제의 시세를 보여준다
    # (아이템 대부분의 시세가 모드마다 다르다). 화이트리스트로 수용.
    mode = game_mode if game_mode in ("pve", "pvp-season") else "regular"

    items_doc = _get_cached(f"{mode}/items")
    items = ((items_doc.get("data") or {}).get("items")) or {}
    if not items:
        raise RuntimeError("json.tarkov.dev returned no items")
    _remember_flea_fee_rates(mode, items_doc)
    items = _drop_trader_echo(mode, items)
    _remember_market_ts(mode, items)
    _flea_priced[mode] = sum(1 for it in items.values() if isinstance(it, dict) and it.get("avg24hPrice"))
    eur = _detect_flea_eur(mode, items)
    if eur:
        _flea_currency[mode] = eur
        print(f"[fallback] {mode} flea prices look like EUR (rate={eur[1]})")
    else:
        _flea_currency.pop(mode, None)

    def flea_rub(v):
        """플리 값을 루블로. 유로 자료면 환산하고, 환율을 모르면 비운다."""
        if not eur or not isinstance(v, (int, float)):
            return v
        return round(v * eur[1]) if eur[1] else None

    # Name/shortName/description are translation KEYS; resolve via the locale
    # file. English is the universal fallback for a missing locale.
    item_loc = _get_locale(f"{mode}/items_{lang}")
    if lang != "en":
        en_loc = _get_locale(f"{mode}/items_en")
    else:
        en_loc = item_loc
    # items 는 받았는데 번역(언어·영어 둘 다)이 실패하면 이름이 번역 키('5447a9cd… Name')로 깔린
    # 카탈로그가 설치되고 디스크 스냅샷의 좋은 사본까지 덮는다(다시 켜도 최대 7일). 실패로 올려 기존 카탈로그·스냅샷을 지킨다.
    # 게임 언어 번역만 실패하고 영어는 받은 경우도 같다 — 영어 이름 카탈로그가 깔리면 한국어·러시아어 조회가
    # 거의 다 '못 찾음'이 되고 스냅샷까지 덮는다. 게임 언어 번역이 없으면 실패로 올린다(다음 갱신에서 다시 받음).
    if not item_loc:
        raise RuntimeError(f"item locale unavailable for {mode}/{lang}")

    def loc(key):
        if key is None:
            return None
        # Some json.tarkov.dev locale strings carry trailing whitespace
        # ("...돌격소총 "); the GraphQL names don't, so strip for exact-match
        # parity with the primary source (canon/fuzzy would otherwise absorb it).
        val = item_loc.get(key) or en_loc.get(key) or key
        # 원본 번역에 제어 문자가 섞인 이름이 있다(예: "CPU \x08fan 쿨러") — 카드에 □로 보이고
        # 가이드 검색 링크도 깨진다. 가이드 생성기와 같게 걸러 낸다.
        return _clean(val) if isinstance(val, str) else val

    # Trader id -> localized name (for sellFor/buyFor vendor labels).
    traders_doc = _get_cached(f"{mode}/traders")
    trader_loc = _get_locale(f"{mode}/traders_{lang}")
    if lang != "en":
        trader_en = _get_locale(f"{mode}/traders_en")
    else:
        trader_en = trader_loc
    trader_name: dict[str, str] = {}
    for tid, t in ((traders_doc.get("data") or {}).items()):
        nm = (t or {}).get("name")
        resolved = trader_loc.get(nm) or trader_en.get(nm) or nm or "?"
        trader_name[tid] = resolved.strip() if isinstance(resolved, str) else resolved

    # Barter / quest / craft / hideout panels. Best-effort: if these datasets
    # fail we still return prices (the previous "lean mode" behaviour).
    try:
        enrich = _build_enrichments(mode, lang, en_loc, item_loc, trader_name)
    except Exception as e:
        print(f"[fallback] enrichments unavailable ({lang},{mode}): {e!r}")
        enrich = {"barters_for": {}, "barters_using": {}, "crafts_for": {},
                  "crafts_using": {}, "tasks_for": {}, "hideout_index": {},
                  "stations": []}

    unlock_ref = enrich.get("task_unlock_ref")
    out: list[dict] = []
    for iid, it in items.items():
        if not isinstance(it, dict):
            continue
        props = it.get("properties") or {}
        gql_props: dict = {}
        if isinstance(props, dict) and props.get("caliber"):
            gql_props = {"__typename": "ItemPropertiesAmmo", "caliber": props["caliber"]}

        sell_for = []
        for s in it.get("sellToTrader") or []:
            tid = s.get("trader")
            if s.get("priceRUB") is None or not tid:
                continue
            sell_for.append({"vendor": {"name": trader_name.get(tid, "?")}, "priceRUB": s["priceRUB"]})

        buy_for = []
        for b in it.get("buyFromTrader") or []:
            tid = b.get("trader")
            if b.get("priceRUB") is None or not tid:
                continue
            buy_for.append({
                "vendor": {"name": trader_name.get(tid, "?"), "minTraderLevel": b.get("minTraderLevel") or 1},
                "priceRUB": b["priceRUB"],
                "taskUnlock": unlock_ref(b.get("taskUnlock")) if unlock_ref else None,
            })

        # Ammo boxes carry no caliber themselves — the round inside does. Resolve
        # the contained round so the ammo matrix still triggers for pack lookups.
        contains = []
        for ci in it.get("containsItems") or []:
            inner_id = ci.get("item")
            inner = items.get(inner_id) if isinstance(inner_id, str) else None
            if not isinstance(inner, dict):
                continue
            ip = inner.get("properties") or {}
            ipr = {"__typename": "ItemPropertiesAmmo", "caliber": ip["caliber"]} if ip.get("caliber") else {}
            contains.append({
                "count": ci.get("count") or 1,
                "item": {
                    "id": inner_id,
                    "name": loc(inner.get("name")),
                    "shortName": loc(inner.get("shortName")),
                    "properties": ipr,
                },
            })

        out.append({
            "id": it.get("id") or iid,
            "name": loc(it.get("name")),
            "normalizedName": it.get("normalizedName"),  # 가이드 상세 주소용
            "shortName": loc(it.get("shortName")),
            "width": it.get("width"),
            "height": it.get("height"),
            "weight": it.get("weight"),
            "gridImageLink": it.get("gridImageLink"),
            "wikiLink": it.get("wikiLink"),
            "types": it.get("types") or [],
            "properties": gql_props,
            "containsItems": contains,
            "basePrice": it.get("basePrice"),  # 플리 수수료 계산용(게임 내부 기준가)
            "avg24hPrice": flea_rub(it.get("avg24hPrice")),
            "low24hPrice": flea_rub(it.get("low24hPrice")),
            "high24hPrice": flea_rub(it.get("high24hPrice")),
            "lastLowPrice": flea_rub(it.get("lastLowPrice")),
            "fleaEur": it.get("avg24hPrice") if eur else None,  # 유로로 판정한 자료의 원래 값(카드에 '€' 로 덧붙임)
            "lastOfferCount": it.get("lastOfferCount"),
            "changeLast48hPercent": it.get("changeLast48hPercent"),
            "sellFor": sell_for,
            "buyFor": buy_for,
            "bartersFor": enrich["barters_for"].get(iid, []),
            "bartersUsing": enrich["barters_using"].get(iid, []),
            "usedInTasks": enrich["tasks_for"].get(iid, []),
            "craftsFor": enrich["crafts_for"].get(iid, []),
            "craftsUsing": enrich["crafts_using"].get(iid, []),
        })

    if not out:
        raise RuntimeError("json.tarkov.dev fallback produced no usable items")
    return out, enrich["hideout_index"], enrich["stations"]


def fetch_ammo(lang: str) -> list[dict]:
    """탄약 매트릭스용 데이터를 json.tarkov.dev에서 가져와 GraphQL `ammo` 쿼리와
    같은 행 모양으로 돌려준다.

    items/quests/barters/crafts/hideout 과 달리 `/ammo` 는 GraphQL 전용이었다 — GraphQL 이 죽어 있으면
    탄약 비교표가 비므로 json 폴백을 둔다.

    다행히 items 덤프의 탄약 아이템(properties.propertiesType ==
    "ItemPropertiesAmmo")이 매트릭스에 필요한 6개 필드를 모두 갖고 있어,
    별도 데이터셋 없이 이미 받아둔 카탈로그에서 뽑아낼 수 있다.
    """
    mode = "regular"  # 탄약 스탯은 게임 모드와 무관
    items_doc = _get_cached(f"{mode}/items")
    items = ((items_doc.get("data") or {}).get("items")) or {}
    if not items:
        raise RuntimeError("json.tarkov.dev returned no items for ammo")

    item_loc = _get_locale(f"{mode}/items_{lang}")
    en_loc = item_loc if lang == "en" else _get_locale(f"{mode}/items_en")

    def loc(key):
        if key is None:
            return None
        v = item_loc.get(key) or en_loc.get(key) or key
        return v.strip() if isinstance(v, str) else v

    rows: list[dict] = []
    for iid, it in items.items():
        if not isinstance(it, dict):
            continue
        p = it.get("properties") or {}
        if not isinstance(p, dict) or p.get("propertiesType") != "ItemPropertiesAmmo":
            continue
        if not p.get("caliber"):
            continue
        rows.append({
            "item": {
                "id": it.get("id") or iid,
                "name": loc(it.get("name")),
                "shortName": loc(it.get("shortName")),
            },
            "caliber": p.get("caliber"),
            "penetrationPower": p.get("penetrationPower"),
            "damage": p.get("damage"),
            "fragmentationChance": p.get("fragmentationChance"),
            "armorDamage": p.get("armorDamage"),
            "accuracyModifier": p.get("accuracyModifier"),
        })
    if not rows:
        raise RuntimeError("json.tarkov.dev fallback produced no ammo rows")
    return rows
