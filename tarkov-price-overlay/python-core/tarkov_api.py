import difflib
import gzip
import json
import math
import os
import re
import threading
import time
from pathlib import Path

import requests

TARKOV_API_URL = "https://api.tarkov.dev/graphql"
# 택일 후보가 이보다 많은 목표(아무 아이템이나 판매 등)는 아이템별 퀘스트 목록에 넣지 않는다
ANY_ITEM_ALTS = 120
# 기본 인식표(BEAR·USEC, 2017~). 같은 이름 변형이 많아 카탈로그 이름 색인에서 이 둘을 우선한다(_install_catalog)
BASE_DOGTAG_IDS = frozenset({"59f32bb586f774757e1e8442", "59f32c3b86f77472a31742f0"})

# Background bulk-cache configuration. The whole tarkov.dev item catalog
# (per language × per game mode) is fetched periodically so that /lookup
# becomes a hashmap lookup + an optional fuzzy match - no per-item network
# round-trip on the hot path.
CACHE_TTL_SEC = 600  # 10 min
REFRESH_RETRY_BACKOFF_SEC = 30  # transient failure cool-down

_QUERY_BY_NAME = """
query ItemByName($name: String!, $lang: LanguageCode, $gameMode: GameMode) {
  items(name: $name, lang: $lang, gameMode: $gameMode) {
    id
    name
    shortName
    width
    height
    weight
    gridImageLink
    wikiLink
    types
    properties {
      __typename
      ... on ItemPropertiesAmmo { caliber }
      ... on ItemPropertiesWeapon { caliber }
    }
    containsItems {
      count
      item {
        id
        name
        shortName
        properties {
          __typename
          ... on ItemPropertiesAmmo { caliber }
          ... on ItemPropertiesWeapon { caliber }
        }
      }
    }
    basePrice
    avg24hPrice
    low24hPrice
    high24hPrice
    lastLowPrice
    lastOfferCount
    changeLast48hPercent
    sellFor {
      priceRUB
      vendor { name }
    }
    bartersFor {
      trader { name }
      level
      taskUnlock { id name }
      requiredItems {
        count
        item { name shortName }
      }
    }
    bartersUsing {
      trader { name }
      level
      taskUnlock { id name }
      requiredItems {
        count
        item { id }
      }
      rewardItems {
        count
        item { name shortName }
      }
    }
    buyFor {
      priceRUB
      vendor {
        name
        ... on TraderOffer { minTraderLevel }
      }
    }
    usedInTasks {
      id
      name
      normalizedName
      minPlayerLevel
      kappaRequired
      trader { name }
      objectives {
        ... on TaskObjectiveItem {
          type
          count
          foundInRaid
          items { id }
        }
      }
    }
    craftsFor {
      station { id name }
      level
      duration
      requiredItems {
        count
        item { name shortName }
      }
    }
    craftsUsing {
      station { id name }
      level
      duration
      requiredItems {
        count
        item { id }
      }
      rewardItems {
        count
        item { name shortName }
      }
    }
  }
}
"""

_QUERY_ALL_NAMES = """
query AllNames($lang: LanguageCode) {
  items(lang: $lang) {
    name
  }
}
"""

# Hideout station upgrade requirements. We invert this into
# {item_id -> [{station, level, count}]} so a per-item lookup can answer
# "is this needed for a hideout upgrade?" without re-walking 26 stations.
_QUERY_HIDEOUT_STATIONS = """
query HideoutReqs($lang: LanguageCode) {
  hideoutStations(lang: $lang) {
    id
    name
    normalizedName
    levels {
      level
      itemRequirements {
        count
        item { id }
        attributes { type value }
      }
    }
  }
}
"""

# All ammunition with the stats the matrix panel needs. Tarkov.dev returns
# ~195 rounds across ~30 calibers — small enough to ship the full payload
# to the frontend once at startup and let it filter client-side.
# Localized name/shortName fall back to English; lang is supported here.
_QUERY_AMMO = """
query AllAmmo($lang: LanguageCode) {
  ammo(lang: $lang) {
    item { id name shortName }
    caliber
    penetrationPower
    damage
    fragmentationChance
    armorDamage
    accuracyModifier
  }
}
"""

_QUERY_ALL_PRICED = """
query AllItems($lang: LanguageCode, $gameMode: GameMode) {
  items(lang: $lang, gameMode: $gameMode) {
    id
    name
    normalizedName
    shortName
    width
    height
    weight
    gridImageLink
    wikiLink
    types
    properties {
      __typename
      ... on ItemPropertiesAmmo { caliber }
      ... on ItemPropertiesWeapon { caliber }
    }
    containsItems {
      count
      item {
        id
        name
        shortName
        properties {
          __typename
          ... on ItemPropertiesAmmo { caliber }
          ... on ItemPropertiesWeapon { caliber }
        }
      }
    }
    basePrice
    avg24hPrice
    low24hPrice
    high24hPrice
    lastLowPrice
    lastOfferCount
    changeLast48hPercent
    sellFor {
      priceRUB
      vendor { name }
    }
    bartersFor {
      trader { name }
      level
      taskUnlock { id name }
      requiredItems {
        count
        item { name shortName }
      }
    }
    bartersUsing {
      trader { name }
      level
      taskUnlock { id name }
      requiredItems {
        count
        item { id }
      }
      rewardItems {
        count
        item { name shortName }
      }
    }
    buyFor {
      priceRUB
      vendor {
        name
        ... on TraderOffer { minTraderLevel }
      }
    }
    usedInTasks {
      id
      name
      normalizedName
      minPlayerLevel
      kappaRequired
      trader { name }
      objectives {
        ... on TaskObjectiveItem {
          type
          count
          foundInRaid
          items { id }
        }
      }
    }
    craftsFor {
      station { id name }
      level
      duration
      requiredItems {
        count
        item { name shortName }
      }
    }
    craftsUsing {
      station { id name }
      level
      duration
      requiredItems {
        count
        item { id }
      }
      rewardItems {
        count
        item { name shortName }
      }
    }
  }
}
"""

_names_cache: dict[str, list[str]] = {}
_names_lock = threading.Lock()

# (lang, game_mode) -> {item_name: entry_dict}
_price_cache: dict[tuple[str, str], dict[str, dict]] = {}
_price_cache_ts: dict[tuple[str, str], float] = {}
# (언어, 모드) → 시장 가격이 마지막으로 갱신된 epoch(원본 아이템 updated 최댓값). 받은 시각(_price_cache_ts)과 다르다
_price_market_ts: dict[tuple[str, str], float] = {}
# (lang, game_mode) -> {canonical_name: entry | None}. None marks an
# AMBIGUOUS canonical form (two different items fold to the same key) —
# never used for matching. See _canon().
_canon_cache: dict[tuple[str, str], dict[str, dict | None]] = {}
# (lang, game_mode) -> {단어 묶음 키: entry | None} — 단어 순서만 다른 이름을 확실히 찾는 색인. None = 모호. _tokkey() 참고
_tokset_cache: dict[tuple[str, str], dict[str, dict | None]] = {}
# (lang, game_mode) -> 한·영 반쪽 이름 키(_finish_install). 정확 일치 전용 — 퍼지·앞부분 후보에서 뺀다
_half_keys_cache: dict[tuple[str, str], set[str]] = {}
_price_cache_lock = threading.Lock()
# (lang, game_mode) -> "json" | "graphql" | "disk" — 마지막으로 카탈로그를 채운 출처(진단·"N시간 전 시세" 표시용)
_price_cache_source: dict[tuple[str, str], str] = {}
_refresher_started = False
_refresher_lock = threading.Lock()

# lang -> {item_id -> [{"station": str, "level": int, "count": int}, ...]}
# Station names are localized (depend on lang); item ids are not. Cached
# per lang so each catalog refresh re-uses the matching index.
_hideout_index_cache: dict[str, dict[str, list[dict]]] = {}
_hideout_station_list_cache: dict[str, list[dict]] = {}
_hideout_index_lock = threading.Lock()

# lang -> {"calibers": {caliber_key: {display, rounds: [...]}}}
# Same lifecycle as the hideout index: refreshed alongside the catalog,
# served from cache for /ammo endpoint and inline lookup hints.
_ammo_cache: dict[str, dict] = {}
_ammo_cache_lock = threading.Lock()


# Map tarkov.dev's CamelCase caliber id ("Caliber545x39") to the
# human-readable display string ("5.45x39"). Falls back to stripping the
# "Caliber" prefix if no specific rule matches, so future calibers don't
# silently get hidden.
def _caliber_display(raw: str) -> str:
    if not raw:
        return ""
    s = raw[len("Caliber"):] if raw.startswith("Caliber") else raw
    # Common shapes: "545x39", "556x45NATO", "762x54R", "12g", "127x55",
    # "9x18PM", "366TKM", "40x46", "1143x23ACP".
    overrides = {
        "1143x23ACP": ".45 ACP",
        "9x18PM":     "9x18 PM",
        "9x18PMM":    "9x18 PMM",
        "9x19PARA":   "9x19",
        "9x21":       "9x21",
        "9x33R":      ".357",
        "9x39":       "9x39",
        "10x25ECDC":  "10x25",
        "127x33":     "12.7x33",
        "127x55":     "12.7x55",
        "127x99":     ".50 BMG",
        "12g":        "12 gauge",
        "20g":        "20 gauge",
        "20x1mm":     "20x1mm",
        "23x75":      "23x75",
        "26x75":      "26x75",
        "366TKM":     ".366 TKM",
        "40mmRU":     "40mm RU",
        "40x46":      "40x46",
        "46x30":      "4.6x30",
        "545x39":     "5.45x39",
        "556x45NATO": "5.56x45 NATO",
        "57x28":      "5.7x28",
        "68x51":      "6.8x51",
        "725":        "72.5mm",   # RShG-2 로켓 발사기(1.2.x) — 숫자만 있어 동적 규칙으로는 '725'가 됐다
        "762x25TT":   "7.62x25 TT",
        "762x35":     "7.62x35 (.300 BLK)",
        "762x39":     "7.62x39",
        "762x51":     "7.62x51",
        "762x54R":    "7.62x54R",
        "784x49":     ".308 ME",
        "86x70":      ".338 LM",
        "93x64":      "9.3x64",
    }
    if s in overrides:
        return overrides[s]
    # Dynamic fallback for NEW calibers not yet in the override map (so a game
    # patch's new ammo shows e.g. "7.62x51" instead of the raw "762x51" and
    # never needs a manual code edit). Only reshapes the clean "<bore>x<case>"
    # pattern; irregular shapes (12g, 366TKM, …) fall through unchanged.
    m = re.match(r"^(\d+)x(.+)$", s)
    if m:
        bore, rest = m.group(1), m.group(2)
        if len(bore) == 2:        # 57  -> 5.7
            bore = f"{bore[0]}.{bore[1]}"
        elif len(bore) == 3:      # 762 -> 7.62 ; 545 -> 5.45 ; 127 -> 12.7
            # The 12.7mm family (127xNN) is the lone XY.Z exception; every
            # other 3-digit bore is X.YZ.
            bore = (
                f"{bore[:2]}.{bore[2]}"
                if bore.startswith("12")
                else f"{bore[0]}.{bore[1:]}"
            )
        elif len(bore) >= 4:      # 1143 -> 11.43
            bore = f"{bore[:-2]}.{bore[-2:]}"
        # 1 digit (9x19) stays as-is
        return f"{bore}x{rest}"
    return s


def _fetch_ammo(lang: str) -> dict:
    """Pulls every ammo entry from tarkov.dev and groups by caliber.
    Returns {"calibers": {caliber_raw: {display, rounds: [...]}}}.
    Empty dict on any failure so the frontend can degrade gracefully."""
    # 카탈로그와 같은 순서(json 먼저, GraphQL 은 예비). GraphQL 은 origin 이 죽어
    # 'GraphQL server unavailable' 만 돌려주므로(the-hideout/tarkov-api#474) 먼저 두면 매번 헛걸음이다.
    # TPO_PRICE_SOURCE=graphql 이면 _source_order() 가 순서를 뒤집어 준다(시험용).
    rows: list = []
    last: Exception | None = None
    for src in _source_order():
        try:
            if src == "json":
                import tarkov_json_fallback
                rows = tarkov_json_fallback.fetch_ammo(lang)
            else:
                response = requests.post(
                    TARKOV_API_URL,
                    json={"query": _QUERY_AMMO, "variables": {"lang": lang}},
                    timeout=20,
                )
                response.raise_for_status()
                rows = (response.json().get("data") or {}).get("ammo") or []
            if rows:
                break
            raise RuntimeError(f"{src} returned no ammo rows")
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"[ammo] {src} failed for lang={lang}: {e!r} - trying next source")
    if not rows:
        print(f"[ammo] all sources failed for lang={lang}: {last!r}")
        return {"calibers": {}}

    by_caliber: dict[str, dict] = {}
    for r in rows:
        cal = r.get("caliber") or ""
        if not cal:
            continue
        item = r.get("item") or {}
        round_entry = {
            "id": item.get("id"),
            "name": item.get("name") or "?",
            "short_name": item.get("shortName") or item.get("name") or "?",
            "penetration": r.get("penetrationPower") or 0,
            "damage": r.get("damage") or 0,
            "fragmentation": r.get("fragmentationChance") or 0.0,
            "armor_damage": r.get("armorDamage") or 0,
            "accuracy_mod": r.get("accuracyModifier") or 0.0,
        }
        slot = by_caliber.setdefault(
            cal, {"display": _caliber_display(cal), "rounds": []}
        )
        slot["rounds"].append(round_entry)

    # Sort each caliber's rounds by penetration descending — that's the
    # "best round" ordering players want to scan first.
    for slot in by_caliber.values():
        slot["rounds"].sort(key=lambda r: r["penetration"], reverse=True)

    return {"calibers": by_caliber}


def get_ammo(lang: str) -> dict:
    """Cached read for the /ammo endpoint. Populates on first call."""
    with _ammo_cache_lock:
        cached = _ammo_cache.get(lang)
    if cached is not None:
        return cached
    data = _fetch_ammo(lang)
    with _ammo_cache_lock:
        _ammo_cache[lang] = data
    return data


# OCR-confusion folding for the canonical-match fallback. Both the query and
# every catalog name are folded the same way, so "M8SS" and "M855" land on
# the same key. EXACT match on the folded form only — no fuzzy — so the
# false-positive risk is limited to genuinely ambiguous folds, which the
# index marks as None and never matches.
_CANON_TABLE = str.maketrans(
    {
        "0": "o",
        "1": "l",
        "i": "l",
        "|": "l",
        "5": "s",
        "8": "b",
        "2": "z",
    }
)


# G 는 대소문자로 갈린다 — 대문자 'SJG' = SJ6 · 'M85GAI' = M856A1, 소문자 'SJg' = SJ9 ·
# '9x1g' = 9x19 · 'gxigmm' = 9x18. 소문자로 바꾼 뒤 접으면 'SJg'(SJ9)가 SJ6 에 붙으므로 소문자로 바꾸기 전에 접는다.
_CANON_CASE = str.maketrans({"G": "6", "g": "9"})


def _canon(s: str) -> str:
    return "".join(s.translate(_CANON_CASE).lower().translate(_CANON_TABLE).split())


def _canon_for(s: str, lang: str) -> str:
    """정규화 키 — ru 는 키릴·라틴 닮은꼴(А/A·С/C·Р/P…)도 접는다. ru+en OCR 이 대문자 키릴을 라틴으로
    자주 읽어(ocr.py 주석) 'ПPC гc'(라틴 P·c)가 퍼지로 'ПС гс'(다른 탄)에 붙는다. 양쪽을 같은 식으로 접고 겹치면 모호(None)."""
    return _canon(s.translate(_CYR_LOOKALIKE) if lang == "ru" else s)


_OCR_TIE_PUNCT = re.compile(r"[.,]")
_DIGIT_RUN = re.compile(r"\d+")


def _ocr_tie_key(s: str) -> str:
    """동점 가르기용 키 — 정규화(_canon)에 더해 OCR 이 0 을 'D' 로 읽는 것('3Dmm'·'2D pcs'·'6L2D')과
    마침표·쉼표 빠짐까지 접는다. 진짜 d 도 o 가 되므로 색인(정확 일치)에는 쓰지 않고, 퍼지가 동점일 때만 비교에 쓴다."""
    return _canon(_OCR_TIE_PUNCT.sub("", s)).replace("d", "o")


def _jamo(s: str) -> str:
    """한글 음절을 초성·중성·종성 자모로 푼다. 동점 가르기의 마지막 기준 — OCR 이 '블랙'을 '불택'으로 읽으면
    글자 단위로는 '블랙'·'레토' 둘 다 0자 일치라 동점이지만, 자모로는 ㅂ·ㄹ·ㅐ·ㄱ 이 맞아 '블랙'이 가까운 것이 드러난다."""
    out = []
    for ch in s:
        o = ord(ch) - 0xAC00
        if 0 <= o < 11172:
            out.append(chr(0x1100 + o // 588))
            out.append(chr(0x1161 + (o % 588) // 28))
            if o % 28:
                out.append(chr(0x11A7 + o % 28))
        else:
            out.append(ch)
    return "".join(out)


_TOKKEY_PUNCT = re.compile(r"[()\[\],]")


def _tokkey(s: str) -> str:
    """단어 묶음 키 — 소문자·괄호/쉼표 뺌·단어 정렬. '기숙사 306호실 열쇠 (Dorm room 306 key)' 와
    'Dorm room 306 key 기숙사 306호실 열쇠' 가 같은 키가 된다."""
    return " ".join(sorted(_TOKKEY_PUNCT.sub(" ", s.lower()).split()))


_HANGUL_RE = re.compile(r"[가-힣]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_PAREN_NAME_RE = re.compile(r"^(.*?\S)\s*\(([^()]+)\)$")


def _bilingual_halves(name: str, entry: dict) -> tuple[str, str] | None:
    """한국어판 이름 'English 한국어'(Soap 비누) / '한국어 (English)'(서류 가방 (Document case)) → (영어, 한국어).
    영어 쪽이 그 아이템 위키 제목(= 영어 이름)과 같을 때만 — 'PP-19-01 Vityaz 9x19 총구 제동기' 처럼 앞부분이
    다른 아이템(총) 이름인 경우를 거른다. 위키 제목은 색상 변형끼리 같이 쓰기도 해서 그런 것도 여기서 빠진다."""
    m = _PAREN_NAME_RE.match(name)
    if m and _HANGUL_RE.search(m.group(1)) and not _LATIN_RE.search(m.group(1)) and not _HANGUL_RE.search(m.group(2)):
        eng, kor = m.group(2).strip(), m.group(1).strip()
    else:
        toks = name.split()
        i = next((k for k, t in enumerate(toks) if _HANGUL_RE.search(t)), 0)
        if i == 0:
            return None
        eng, kor = " ".join(toks[:i]), " ".join(toks[i:])
        if _LATIN_RE.search(kor):
            return None
    wiki = entry.get("wiki") or ""
    if "/wiki/" not in wiki:
        return None
    from urllib.parse import unquote

    if eng.lower() != unquote(wiki.rsplit("/wiki/", 1)[1]).replace("_", " ").strip().lower():
        return None
    return eng, kor


# 라틴과 모양이 똑같은 키릴 글자 → 라틴. 업스트림 ko 로케일 일부 이름에 키릴이
# 섞여 있다(약칭 'АK-74N'의 А, 'ТТ 855A1'의 ТТ, 'МЕ4' 등).
# 게임 화면에선 라틴과 구분이 안 되고 ko/en OCR은 라틴으로만 읽으므로 정확
# 일치가 실패하고, fuzzy가 엉뚱한 아이템(AKS-74N·낱발 탄·.308 ME)을 집는다.
_CYR_LOOKALIKE = str.maketrans(
    {
        "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O",
        "Р": "P", "С": "C", "Т": "T", "Х": "X", "У": "Y",
        "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
        "і": "i", "ј": "j", "ѕ": "s",
    }
)
_CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")

# 탄약 매트릭스용 구경 보정: 무기의 구경 문자열이 탄 쪽 키와 다른 경우.
# PP-9 "Klin"은 무기가 Caliber9x18PMM인데 장전 가능한 14종이 전부
# Caliber9x18PM이라(json 덤프 allowedAmmo로 확인) 표가 한 번도 뜨지 않았다.
_CALIBER_MATRIX_ALIAS = {"Caliber9x18PMM": "Caliber9x18PM"}


_FLEA_MARKET_NAMES = {"Flea Market", "플리마켓", "Барахолка", "跳蚤市场", "蚤の市"}


def _is_flea(vendor_name: str) -> bool:
    return vendor_name in _FLEA_MARKET_NAMES


def _fetch_hideout_index(lang: str) -> tuple[dict[str, list[dict]], list[dict]]:
    """(item_index, station_list) — json.tarkov.dev first, GraphQL only as a last resort.
    item_index: {item_id: [{station, station_id, level, count}]}
    station_list: [{id, name, maxLevel}] sorted by name.
    Raises when every source fails so callers keep serving stale data."""
    # 카탈로그와 같은 순서. GraphQL 단독이면 GraphQL 장애 때 캐시가 빈 상태
    # (카탈로그 갱신 전)의 은신처 패널·시설 목록 요청이 늘 빈 값이 된다.
    try:
        import tarkov_json_fallback
        return tarkov_json_fallback.fetch_hideout_index(lang)
    except Exception as e:
        print(f"[hideout] json index failed for lang={lang}: {e!r} — trying GraphQL")
    response = requests.post(
        TARKOV_API_URL,
        json={"query": _QUERY_HIDEOUT_STATIONS, "variables": {"lang": lang}},
        timeout=20,
    )
    response.raise_for_status()
    stations = response.json().get("data", {}).get("hideoutStations", []) or []
    index: dict[str, list[dict]] = {}
    station_list: list[dict] = []
    for s in stations:
        sid = s.get("id") or ""
        sname = s.get("name") or "?"
        sslug = s.get("normalizedName") or ""
        levels = s.get("levels") or []
        max_level = max((lv.get("level") or 0 for lv in levels), default=0)
        station_list.append({"id": sid, "name": sname, "maxLevel": max_level})
        for lv in levels:
            level = lv.get("level") or 1
            for r in lv.get("itemRequirements") or []:
                inner = r.get("item") or {}
                iid = inner.get("id")
                if not iid:
                    continue
                # Some hideout upgrade materials must be Found-in-Raid (e.g.
                # Medical tools, Ophthalmoscope). tarkov.dev encodes this as a
                # {type: "foundInRaid", value: "true"/"false"} attribute.
                fir = any(
                    (a.get("type") == "foundInRaid")
                    and str(a.get("value")).lower() == "true"
                    for a in (r.get("attributes") or [])
                    if a  # schema marks list elements nullable; a None here
                    # would AttributeError and blank the whole hideout index
                    # for the session (it's cached on first build).
                )
                index.setdefault(iid, []).append(
                    {
                        "station": sname,
                        "station_id": sid,
                        "station_slug": sslug,  # 가이드 /guide/hideout/<slug>/
                        "level": level,
                        "count": r.get("count") or 1,
                        "fir": fir,
                    }
                )
    for needs in index.values():
        needs.sort(key=lambda n: (n["station"], n["level"]))
    station_list.sort(key=lambda s: s["name"])
    return index, station_list


def _get_hideout_index(lang: str) -> dict[str, list[dict]]:
    """Cached read; populates on first miss. Empty dict on fetch failure."""
    with _hideout_index_lock:
        cached = _hideout_index_cache.get(lang)
    if cached is not None:
        return cached
    try:
        idx, station_list = _fetch_hideout_index(lang)
    except Exception as e:
        print(f"[hideout] cold fetch failed for lang={lang}: {e!r}")
        idx, station_list = {}, []
    with _hideout_index_lock:
        _hideout_index_cache[lang] = idx
        _hideout_station_list_cache[lang] = station_list
    return idx


def get_station_list(lang: str) -> list[dict]:
    """Return [{id, name, maxLevel}] for all hideout stations, sorted by name.

    Does NOT rely on _get_hideout_index as a side-effect because that function
    returns early on index cache-hit without touching the station-list cache.
    Instead we fetch directly when the station list is missing or empty
    (empty means a prior fetch failed — treat it as uncached so we retry)."""
    with _hideout_index_lock:
        cached = _hideout_station_list_cache.get(lang)
    if cached:  # truthy: non-empty list means we have real data
        return cached
    try:
        idx, station_list = _fetch_hideout_index(lang)
        with _hideout_index_lock:
            _hideout_index_cache[lang] = idx
            _hideout_station_list_cache[lang] = station_list
        return station_list
    except Exception as e:
        print(f"[hideout] station list fetch failed for lang={lang}: {e!r}")
        return []


def _norm_barter_count(raw) -> tuple[float | int, bool]:
    """바터 요구 개수를 정수로 정규화하고, 올림했는지 여부를 함께 돌려준다.

    tarkov.dev의 barters 덤프는 요구 개수 일부를 소수로 준다 — 1,062건 중
    313건이고 **전부 레프(Ref)의 GP 코인** 한 종류였다. 위키의 실제 레프 바터
    목록(은신처 키 ×100, 무기케이스 ×220, 아이템케이스 ×150, THICC ×500 …)은
    전부 정수이고 우리 덤프의 정수 18건과 일치한다. 즉 소수 쪽은 바터가 아니라
    레프의 **GP코인 판매가**가 환산돼 섞여 들어온 것이다. 값들이 1.2/1.23/1.24/
    1.25/1.26처럼 연속적으로 퍼져 있어 '노이즈 낀 정수'도 아니다.

    가격이라면 필요한 건 "최소 몇 개를 들고 가야 하나"이므로 **올림**한다.
    0.42개를 건넬 수는 없으니 1개, 155.1이면 156개. 모자라는 것보다 하나 남는
    쪽이 안전하다. 올림한 경우 approx=True를 돌려 카드가 "~"를 붙이게 한다.

    ⚠️ 제작(craft)에는 쓰지 않는다. 제작의 유일한 소수는 정수기의
    물 필터 ×0.66인데, 이건 필터 내구도를 66% 쓴다는 **진짜 소수**라서
    올림하면 없는 소모량을 지어내는 셈이 된다.
    """
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return 1, False
    if v <= 0:
        return 1, False
    if v == int(v):
        return int(v), False
    return math.ceil(v), True


def _task_unlock_ref(barter: dict) -> dict | None:
    """taskUnlock on a barter or craft → {"id", "name"} or None when it has
    no quest gate. The id is passed verbatim to the quest tracker later, so
    no normalization here."""
    tu = barter.get("taskUnlock") or {}
    if not tu.get("id"):
        return None
    return {"id": tu["id"], "name": tu.get("name") or ""}


def _build_cache_entry(item: dict, hideout_idx: dict[str, list[dict]]) -> dict:
    sell_for_all = item.get("sellFor", []) or []
    trader_entries = [
        {"name": s["vendor"]["name"], "price": s["priceRUB"]}
        for s in sell_for_all
        if not _is_flea(s["vendor"]["name"]) and s.get("priceRUB") is not None
    ]
    trader_entries.sort(key=lambda e: e["price"], reverse=True)

    # Flatten bartersFor: [{trader, level, items: [{name, short_name, count}]}]
    barters: list[dict] = []
    for b in item.get("bartersFor", []) or []:
        items_list = []
        for ri in b.get("requiredItems", []) or []:
            inner = ri.get("item") or {}
            if inner.get("name"):
                cnt, approx = _norm_barter_count(ri.get("count"))
                items_list.append(
                    {
                        "name": inner["name"],
                        "short_name": inner.get("shortName"),
                        "count": cnt,
                        "approx": approx or None,
                    }
                )
        if not items_list:
            continue
        trader = b.get("trader") or {}
        barters.append(
            {
                "trader": trader.get("name") or "?",
                "level": b.get("level") or 1,
                "task_unlock": _task_unlock_ref(b),
                "items": items_list,
            }
        )

    # Quest references — for each task, find which objectives reference this
    # specific item (by id) and aggregate count + FiR requirement.
    #   - giveItem / findItem: paired objectives (find then hand in) — use max
    #     so we don't double-count.
    #   - plantItem: each is a separate drop point — sum.
    #   - mark: 표시할 때마다 마커(MS2000·신호 방해기)가 하나 없어진다 — plantItem 처럼 더한다.
    #   - Any matching objective with foundInRaid=True flips the task's FiR.
    item_id = item.get("id")
    used_in_tasks = []
    for t in item.get("usedInTasks", []) or []:
        if not t.get("name"):
            continue
        max_carry = 0  # findItem / giveItem (paired)
        sum_plant = 0  # plantItem · mark (separate)
        fir = False
        # 이 아이템이 걸린 목표들의 택일 후보 수 중 가장 작은 값(1 = 이 아이템을 콕 집은 목표).
        # 「Key Partner」「Building Foundations」처럼 '아무 아이템이나 N개 판매'(후보 3,300여 개)는
        # 모든 카드에 붙어 소음이었다 → 후보 ANY_ITEM_ALTS 초과 목표만 있는 퀘스트는 목록에서 뺀다(가이드도 같은 기준).
        min_alts = None
        for obj in t.get("objectives", []) or []:
            obj_items = obj.get("items") or []
            if not any(oi.get("id") == item_id for oi in obj_items):
                continue
            n_alts = len(obj_items)
            if n_alts > ANY_ITEM_ALTS:
                continue
            min_alts = n_alts if min_alts is None else min(min_alts, n_alts)
            cnt = obj.get("count") or 0
            otype = obj.get("type") or ""
            if obj.get("foundInRaid"):
                fir = True
            if otype in ("plantItem", "mark"):
                sum_plant += cnt
            else:  # giveItem, findItem, fallback
                if cnt > max_carry:
                    max_carry = cnt
        if min_alts is None and any(
            any(oi.get("id") == item_id for oi in (o.get("items") or [])) for o in (t.get("objectives") or [])
        ):
            continue  # 이 아이템이 걸린 목표가 전부 '아무 아이템' 목표
        total = max_carry + sum_plant
        if total <= 0:
            # Item appeared in usedInTasks but no item-objective matched it
            # (e.g. it's referenced indirectly). Still surface the task so
            # the user sees the "used in quest" hint, just without a count.
            total = None
        trader = t.get("trader") or {}
        used_in_tasks.append(
            {
                "id": t.get("id"),
                "name": t["name"],
                # 가이드 연결: tarkov.aquapado.com/guide/quest/<slug>/ (가이드 슬러그 = normalizedName)
                "slug": t.get("normalizedName"),
                "trader": trader.get("name") or "",
                "min_level": t.get("minPlayerLevel") or 0,
                "count": total,
                "fir": fir,
                # Kappa flag drives the loot-tier badge (B vs A): Kappa-required
                # tasks boost the item to at least A even at low ₽/slot.
                "kappa_required": bool(t.get("kappaRequired")),
                "alternatives": min_alts,
            }
        )

    # bartersUsing: barters where THIS item is a required ingredient. Show
    # only the reward side — user already has this item, they want to know
    # what comes out.
    barters_using: list[dict] = []
    for b in item.get("bartersUsing", []) or []:
        rewards = []
        for ri in b.get("rewardItems", []) or []:
            inner = ri.get("item") or {}
            if inner.get("name"):
                rewards.append(
                    {
                        "name": inner["name"],
                        "short_name": inner.get("shortName"),
                        "count": ri.get("count") or 1,
                    }
                )
        if not rewards:
            continue
        # How many of THIS item the barter consumes. Without it the panel isn't
        # actionable: GP coin alone appears in 331 barters, and "→ GPU ×1" says
        # nothing about whether you need 5 coins or 25. Summed in
        # case an item ever shows up as two separate required rows.
        #
        # tarkov.dev reports some requirements as fractions — measured 313 of
        # 1,062 rows, every one of them GP coin (Ref's currency). You can't hand
        # over 0.42 of a coin, so round UP (carrying one spare beats coming up
        # short) and flag it so the card renders "~156" rather than pretending
        # the figure is exact.
        need_raw = 0.0
        for ri in b.get("requiredItems", []) or []:
            if (ri.get("item") or {}).get("id") == item_id:
                need_raw += float(ri.get("count") or 1)
        need, need_approx = _norm_barter_count(need_raw) if need_raw > 0 else (0, False)
        trader = b.get("trader") or {}
        barters_using.append(
            {
                "trader": trader.get("name") or "?",
                "level": b.get("level") or 1,
                "task_unlock": _task_unlock_ref(b),
                # None when the source didn't carry counts (older cache) so the
                # UI can omit the badge instead of showing a wrong ×0.
                "need_count": need or None,
                "need_approx": need_approx or None,
                "rewards": rewards,
            }
        )

    # buyFor: cash purchase offers (traders only — Flea Market is already
    # captured by flea_price). minTraderLevel is the rep gate.
    buy_for: list[dict] = []
    for b in item.get("buyFor", []) or []:
        vendor = b.get("vendor") or {}
        vname = vendor.get("name") or ""
        if _is_flea(vname) or b.get("priceRUB") is None:
            continue
        buy_for.append(
            {
                "name": vname,
                "price": b["priceRUB"],
                "min_level": vendor.get("minTraderLevel") or 1,
                "task_unlock": _task_unlock_ref(b),
            }
        )
    buy_for.sort(key=lambda e: e["price"])

    # Hideout production recipes that produce THIS item (item is the reward).
    crafts_for: list[dict] = []
    for c in item.get("craftsFor", []) or []:
        items_list = []
        for ri in c.get("requiredItems", []) or []:
            inner = ri.get("item") or {}
            if inner.get("name"):
                items_list.append(
                    {
                        "name": inner["name"],
                        "short_name": inner.get("shortName"),
                        "count": ri.get("count") or 1,
                    }
                )
        if not items_list:
            continue
        station = c.get("station") or {}
        crafts_for.append(
            {
                "station": station.get("name") or "?",
                # Same id space as the hideout station list, so the frontend
                # can compare against the user's per-station levels.
                "station_id": station.get("id") or "",
                "level": c.get("level") or 1,
                "duration_sec": c.get("duration") or 0,
                "task_unlock": _task_unlock_ref(c),
                "editions": [e for e in c.get("gameEditions") or [] if isinstance(e, str)] or None,
                "items": items_list,
            }
        )

    # 이 아이템을 재료로 쓰는 은신처 제작. 필요 개수는
    # requiredItems 중 이 아이템 id의 count 합. 제작의 소수(정수기 물 필터 0.66 =
    # 필터 내구도 소모)는 실제 소모량이라 바터와 달리 올리지 않는다.
    crafts_using: list[dict] = []
    my_id = item.get("id")
    for c in item.get("craftsUsing", []) or []:
        need = 0.0
        for ri in c.get("requiredItems", []) or []:
            if (ri.get("item") or {}).get("id") == my_id:
                try:
                    need += float(ri.get("count") or 0)
                except (TypeError, ValueError):
                    pass
        rewards = []
        for rw in c.get("rewardItems", []) or []:
            inner = rw.get("item") or {}
            if inner.get("name"):
                rewards.append(
                    {
                        "name": inner["name"],
                        "short_name": inner.get("shortName"),
                        "count": rw.get("count") or 1,
                    }
                )
        if not rewards:
            continue
        station = c.get("station") or {}
        crafts_using.append(
            {
                "station": station.get("name") or "?",
                "station_id": station.get("id") or "",
                "level": c.get("level") or 1,
                "duration_sec": c.get("duration") or 0,
                "task_unlock": _task_unlock_ref(c),
                "editions": [e for e in c.get("gameEditions") or [] if isinstance(e, str)] or None,
                "need_count": (
                    (int(need) if need == int(need) else round(need, 2))
                    if need > 0 else None
                ),
                "rewards": rewards,
            }
        )

    # Hideout upgrades that need this item. Pre-sorted by station/level inside
    # _fetch_hideout_index, so list order is stable across calls.
    needed_for_hideout = list(hideout_idx.get(item.get("id") or "", []))

    # Caliber for ammo/weapons — drives the inline Ammo Matrix panel on the
    # frontend. None for everything else, in which case the panel is hidden.
    # Ammo *boxes* don't have caliber on their own properties (the type is
    # `null` from the API) but their containsItems[0] is the round they
    # hold, which does carry caliber. Treat the box as if it has the
    # round's caliber so the matrix shows up for the common "I picked up
    # an ammo pack, is this any good?" lookup.
    props = item.get("properties") or {}
    caliber_raw = props.get("caliber") if isinstance(props, dict) else None
    # For packs we also remember WHICH round is inside, so the frontend can
    # highlight that row in the matrix. A pack could in principle hold more
    # than one round type; we surface only the first (representative) one.
    ammo_pack_round_id = None
    ammo_pack_round_name = None
    if not caliber_raw and "ammoBox" in (item.get("types") or []):
        for ci in item.get("containsItems") or []:
            inner_item = ci.get("item") or {}
            inner_props = inner_item.get("properties") or {}
            if isinstance(inner_props, dict) and inner_props.get("caliber"):
                caliber_raw = inner_props["caliber"]
                ammo_pack_round_id = inner_item.get("id")
                ammo_pack_round_name = inner_item.get("name")
                break
    # 'Mk 17 LB'·'MDR 기본' 같은 무기 프리셋(types 에
    # preset)은 자체 구경이 없다. 안에 든 첫 총(본체, containsItems[0])의 구경을 쓴다.
    # 방탄복·헬멧 프리셋(99개)은 안에 구경 있는 물건이 없어 그대로 None.
    if not caliber_raw and "preset" in (item.get("types") or []):
        for ci in item.get("containsItems") or []:
            inner_props = (ci.get("item") or {}).get("properties") or {}
            if isinstance(inner_props, dict) and inner_props.get("caliber"):
                caliber_raw = inner_props["caliber"]
                break
    caliber_raw = _CALIBER_MATRIX_ALIAS.get(caliber_raw, caliber_raw)
    caliber_display = _caliber_display(caliber_raw) if caliber_raw else None

    return {
        "id": item.get("id"),
        "name": item["name"],
        "short_name": item.get("shortName"),
        "width": item.get("width"),
        "height": item.get("height"),
        "weight": item.get("weight"),
        "icon": item.get("gridImageLink"),
        # Fandom wiki page for the item — surfaced as a link button on the card
        # (requested twice via in-app feedback). Present in both sources.
        "wiki": item.get("wikiLink"),
        # 가이드 연결: 열쇠면 카드 버튼이 가이드 열쇠 페이지로 간다
        "is_key": "keys" in (item.get("types") or []),
        # 가이드 상세 주소용 슬러그(tarkov.dev normalizedName — 가이드 열쇠 페이지 /guide/key/<slug>/ 가 같은 값을 쓴다)
        "slug": item.get("normalizedName"),
        # 플리 금지 아이템(이벤트·화폐·보관함 등). 시세가 비었을 때 카드가 '거래 불가'와 '아직 시세 없음(새 아이템·거래 적음)'을 가른다
        "no_flea": "noFlea" in (item.get("types") or []),
        "base_price": item.get("basePrice"),  # 플리 수수료 계산용
        # 포스터·돋을새김(은신처 장식 — 상인 판매가도 없어 늘 시세 없음 카드) → 쓰임새 한 줄(item_usage.POSTER_USE)
        "poster": "poster" in (item.get("types") or []),
        "flea": item.get("avg24hPrice"),
        "flea_eur": item.get("fleaEur"),  # 시즌 플리가 유로일 때의 원래 값(없으면 None)
        "flea_low_24h": item.get("low24hPrice"),
        "flea_high_24h": item.get("high24hPrice"),
        "flea_last_low": item.get("lastLowPrice"),
        "flea_last_offer_count": item.get("lastOfferCount"),
        "flea_change_48h_pct": item.get("changeLast48hPercent"),
        "trader": trader_entries[0]["price"] if trader_entries else None,
        "sell_for": trader_entries,
        "barters_for": barters,
        "barters_using": barters_using,
        "buy_for": buy_for,
        "used_in_tasks": used_in_tasks,
        "crafts_for": crafts_for,
        "crafts_using": crafts_using,
        "needed_for_hideout": needed_for_hideout,
        "caliber": caliber_raw,
        "caliber_display": caliber_display,
        "ammo_pack_round_id": ammo_pack_round_id,
        "ammo_pack_round_name": ammo_pack_round_name,
    }


# ── 카탈로그 소스 순서 · 디스크 스냅샷 ─────────────────────────────
# tarkov.dev GraphQL 이 422/503 으로 사실상 죽어 있어(the-hideout/tarkov-api#474) json.tarkov.dev 가 1순위,
# GraphQL 은 json 이 막혔을 때의 폴백이다.
# 거기에 마지막으로 성공한 카탈로그를 %LOCALAPPDATA%\TarkovPriceOverlay\catalog\ 에 gzip 으로 남겨, 앱 시작 때
# 네트워크보다 먼저 올리고(즉시 조회 가능) 둘 다 막힌 패치 당일에도 "N시간 전 시세" 로 버틴다.
# 시험용: TPO_PRICE_SOURCE=graphql 이면 순서를 뒤집고, TPO_CATALOG_DIR 로 스냅샷 폴더를 바꾼다.
SNAPSHOT_MAX_AGE_SEC = 7 * 24 * 3600  # 이보다 오래된 스냅샷은 안 올린다(시세로서 의미가 없다)


def _source_order() -> list[str]:
    pref = (os.environ.get("TPO_PRICE_SOURCE") or "json").strip().lower()
    return ["graphql", "json"] if pref == "graphql" else ["json", "graphql"]


def _snapshot_dir() -> Path:
    env = os.environ.get("TPO_CATALOG_DIR")
    if env:
        p = Path(env)
    else:
        from quest_tracker import _state_dir  # 같은 %LOCALAPPDATA%\TarkovPriceOverlay

        p = _state_dir() / "catalog"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _snapshot_path(lang: str, game_mode: str) -> Path:
    return _snapshot_dir() / f"{lang}_{game_mode}.json.gz"


def _save_snapshot(lang: str, game_mode: str, by_name: dict[str, dict], hideout_pair: tuple | None, source: str,
                   market_ts: float | None = None) -> None:
    """갱신 성공 직후 호출. 가공된 엔트리를 저장한다(원본 아이템 목록은 1.6GB라 불가, 엔트리는 ~6MB → gzip 1MB).
    별칭(짧은 이름·라틴 변환)은 같은 dict 를 가리키므로 고유 엔트리 목록 + 이름→번호 표로 푼다.
    실패해도 조회엔 영향 없게 삼키고, 임시 파일에 쓰고 교체해 반쯤 쓰인 파일을 남기지 않는다."""
    try:
        seen: dict[int, int] = {}
        entries: list[dict] = []
        names: dict[str, int] = {}
        halves = _half_keys_cache.get((lang, game_mode)) or ()  # 반쪽 이름은 설치 때마다 다시 만든다 — 저장하지 않음
        for n, e in by_name.items():
            if n in halves:
                continue
            i = seen.get(id(e))
            if i is None:
                i = len(entries)
                seen[id(e)] = i
                entries.append(e)
            names[n] = i
        hp = list(hideout_pair) if hideout_pair else [{}, []]
        doc = {"v": 2, "ts": time.time(), "source": source, "lang": lang, "mode": game_mode,
               "entries": entries, "names": names, "hideout": hp, "mts": market_ts}
        p = _snapshot_path(lang, game_mode)
        tmp = p.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=5) as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, p)
    except Exception as e:  # noqa: BLE001
        print(f"[cache] snapshot save failed ({lang},{game_mode}): {e!r}")


def _load_snapshot(lang: str, game_mode: str) -> dict | None:
    try:
        p = _snapshot_path(lang, game_mode)
        if not p.exists():
            return None
        with gzip.open(p, "rt", encoding="utf-8") as f:
            doc = json.load(f)
        ts = float(doc.get("ts") or 0)
        if doc.get("v") != 2 or not doc.get("entries") or (time.time() - ts) > SNAPSHOT_MAX_AGE_SEC:
            return None
        return doc
    except Exception as e:  # noqa: BLE001
        print(f"[cache] snapshot load failed ({lang},{game_mode}): {e!r}")
        return None


def _json_fetch_catalog(lang: str, game_mode: str):
    """json.tarkov.dev — 테스트에서 바꿔 끼우기 쉽게 한 겹 감쌌다."""
    import tarkov_json_fallback

    return tarkov_json_fallback.fetch_catalog(lang, game_mode)


def _graphql_fetch_items(lang: str, game_mode: str) -> list[dict]:
    if game_mode == "pvp-season":
        # 시즌 래더(2026-08)는 GraphQL 스키마보다 늦게 생겨 GameMode enum 에 없다 — json 만 공급한다.
        raise RuntimeError("pvp-season is served by json.tarkov.dev only")
    response = requests.post(
        TARKOV_API_URL,
        json={"query": _QUERY_ALL_PRICED, "variables": {"lang": lang, "gameMode": game_mode}},
        timeout=30,
    )
    response.raise_for_status()
    items = response.json().get("data", {}).get("items", []) or []
    if not items:
        raise RuntimeError("GraphQL returned an empty item list")
    return items


def _fetch_catalog_items(lang: str, game_mode: str) -> tuple[list[dict], tuple | None, str]:
    """소스 순서대로 시도해 (items, hideout_pair|None, source) 를 돌려준다. 전부 실패하면 마지막 예외를 올린다."""
    last: Exception | None = None
    for src in _source_order():
        try:
            if src == "json":
                items, idx, stations = _json_fetch_catalog(lang, game_mode)
                return items, (idx, stations), "json"
            return _graphql_fetch_items(lang, game_mode), None, "graphql"
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"[cache] {src} failed for ({lang},{game_mode}): {e!r} - trying next source")
    raise last if last else RuntimeError("no catalog source")


# ── 못 찾음 → 카탈로그 즉시 재갱신 ─────────────────────────────────
# 패치 직후 새 아이템은 tarkov.dev 에 들어오기 전까지 목록에 없다. GraphQL 단건 조회는 422 로 죽어 있어 쓸 수 없으므로,
# 못 찾음이 나오면 그 (언어, 서버) 목록을 백그라운드로
# 바로 다시 받는다 — tarkov.dev 에 막 들어온 아이템이면 10분 주기를 기다리지 않고 다음 F2 부터 잡힌다. 같은 목록은
# 5분에 한 번만, 정기 갱신 직후(2분 안)엔 하지 않는다(원본 캐시 TTL 120초라 어차피 같은 데이터).
FORCED_REFRESH_MIN_GAP_SEC = 300
FORCED_REFRESH_SKIP_IF_FRESH_SEC = 120
_forced_lock = threading.Lock()
_forced_at: dict[tuple[str, str], float] = {}
_forced_running: set[tuple[str, str]] = set()


def request_catalog_refresh(lang: str, game_mode: str) -> bool:
    """못 찾음 뒤 호출. 재갱신을 시작했으면 True(카드가 '목록 받는 중 — 몇 초 뒤 다시 F2'를 안내)."""
    key = (lang, game_mode)
    now = time.time()
    with _forced_lock:
        if key in _forced_running:
            return True
        if now - _forced_at.get(key, 0.0) < FORCED_REFRESH_MIN_GAP_SEC:
            return False
        with _price_cache_lock:
            fresh = now - _price_cache_ts.get(key, 0.0) < FORCED_REFRESH_SKIP_IF_FRESH_SEC
        if fresh:
            return False
        _forced_at[key] = now
        _forced_running.add(key)
    threading.Thread(target=_forced_refresh, args=(lang, game_mode), daemon=True).start()
    return True


def catalog_refresh_running(lang: str, game_mode: str) -> bool:
    with _forced_lock:
        return (lang, game_mode) in _forced_running


def _forced_refresh(lang: str, game_mode: str) -> None:
    key = (lang, game_mode)
    try:
        with _price_cache_lock:
            before = {e.get("id") for e in (_price_cache.get(key) or {}).values()}
        try:
            import tarkov_json_fallback as _jf
            with _jf._raw_lock:
                _jf._raw_cache.clear()  # 원본 캐시(120초)를 비워 정말 새로 받는다
        except Exception:  # noqa: BLE001
            pass
        _refresh_one(lang, game_mode)
        with _price_cache_lock:
            after = {e.get("id") for e in (_price_cache.get(key) or {}).values()}
        print(f"[cache] forced refresh ({lang},{game_mode}) after no-match: new items {len(after - before)}")
    except Exception as e:  # noqa: BLE001
        print(f"[cache] forced refresh ({lang},{game_mode}) failed: {e!r}")
    finally:
        with _forced_lock:
            _forced_running.discard(key)


def _refresh_one(lang: str, game_mode: str) -> int:
    items, hideout_pair, source = _fetch_catalog_items(lang, game_mode)
    by_name = _install_catalog(lang, game_mode, items, hideout_pair, source)
    mts = None
    if source == "json":
        try:
            import tarkov_json_fallback

            mts = tarkov_json_fallback.market_ts(game_mode)
        except Exception:  # noqa: BLE001 — 시장 시각은 덤
            mts = None
    with _price_cache_lock:
        if mts:
            _price_market_ts[(lang, game_mode)] = mts
        else:
            _price_market_ts.pop((lang, game_mode), None)  # GraphQL 은 updated 를 안 받는다 — 모름
    with _hideout_index_lock:
        pair = (_hideout_index_cache.get(lang, {}), _hideout_station_list_cache.get(lang, []))
    _save_snapshot(lang, game_mode, by_name, pair, source, mts)
    return len(by_name)


def name_for_id(lang: str, game_mode: str, item_id: str) -> str | None:
    """지금 (언어, 모드) 시세 목록에서 아이템 id 의 정식 이름. 목록이 없거나 없는 id 면 None."""
    if not item_id:
        return None
    # 잠금 밖에서 dict 를 돌면 다른 조회의 cold 경로가 같은 dict 에 끼워 넣는 순간 'dictionary changed size' 로 /lookup 이 500
    with _price_cache_lock:
        by_name = _price_cache.get((lang, game_mode))
        if not by_name:
            return None
        for e in by_name.values():
            if e.get("id") == item_id and e.get("name"):
                return e["name"]
    return None


def load_snapshots() -> int:
    """앱 시작 때 네트워크보다 먼저 — 디스크 스냅샷이 있는 (lang, mode) 를 메모리에 올린다. 올린 카탈로그 수."""
    n = 0
    for lang in ("ko", "en", "ru"):
        for game_mode in ("regular", "pve", "pvp-season"):
            if _price_cache.get((lang, game_mode)):
                continue  # 이미 네트워크로 채워졌으면 덮지 않는다
            doc = _load_snapshot(lang, game_mode)
            if not doc:
                continue
            try:
                entries = doc["entries"]
                by_name = {name: entries[i] for name, i in (doc.get("names") or {}).items() if 0 <= i < len(entries)}
                if not by_name:
                    continue
                hp = doc.get("hideout")
                if isinstance(hp, list) and len(hp) == 2:
                    with _hideout_index_lock:
                        _hideout_index_cache.setdefault(lang, hp[0] or {})
                        _hideout_station_list_cache.setdefault(lang, hp[1] or [])
                _finish_install(lang, game_mode, by_name, "disk", ts=float(doc.get("ts") or time.time()))
                try:
                    if doc.get("mts"):
                        with _price_cache_lock:
                            _price_market_ts[(lang, game_mode)] = float(doc["mts"])
                except (TypeError, ValueError):
                    pass
                n += 1
            except Exception as e:  # noqa: BLE001
                print(f"[cache] snapshot install failed ({lang},{game_mode}): {e!r}")
    if n:
        print(f"[cache] {n} catalog(s) restored from disk snapshot")
    return n


def catalog_age(lang: str, game_mode: str) -> tuple[int | None, str | None]:
    """(시세 나이 초, 출처) — 카탈로그가 없으면 (None, None)."""
    with _price_cache_lock:
        ts = _price_cache_ts.get((lang, game_mode))
        src = _price_cache_source.get((lang, game_mode))
    if ts is None:
        return None, None
    return int(max(0.0, time.time() - ts)), src


def catalog_status() -> dict:
    out = {}
    with _price_cache_lock:
        for key, cache in _price_cache.items():
            ts = _price_cache_ts.get(key)
            out[f"{key[0]}/{key[1]}"] = {"items": len(cache), "ts": ts, "age_sec": int(time.time() - ts) if ts else None,
                                        "source": _price_cache_source.get(key)}
    return {"order": _source_order(), "snapshot_dir": str(_snapshot_dir()), "catalogs": out}


def _install_catalog(lang: str, game_mode: str, items: list[dict], hideout_pair: tuple | None, source: str,
                     ts: float | None = None) -> dict[str, dict]:
    """items(GraphQL 모양) 를 메모리 캐시로 — 엔트리·별칭·정규화 색인. 네트워크 갱신과 디스크 복원이 같이 쓴다."""
    fb_hideout = hideout_pair
    # Refresh the lang's hideout index alongside prices so cached entries
    # always have the latest "needed for upgrade" mapping baked in. On the
    # fallback path it arrived with the catalog; otherwise it's its own
    # GraphQL call.
    if fb_hideout is not None:
        hideout_idx, station_list = fb_hideout
        with _hideout_index_lock:
            _hideout_index_cache[lang] = hideout_idx
            _hideout_station_list_cache[lang] = station_list
    else:
        try:
            hideout_idx, station_list = _fetch_hideout_index(lang)
            with _hideout_index_lock:
                _hideout_index_cache[lang] = hideout_idx
                _hideout_station_list_cache[lang] = station_list
        except Exception as e:
            print(f"[hideout] refresh failed for lang={lang}: {e!r} - using stale/empty")
            with _hideout_index_lock:
                hideout_idx = _hideout_index_cache.get(lang, {})
    by_name: dict[str, dict] = {}
    # 같은 전체 이름을 가진 아이템이 둘 이상일 수 있다(카탈로그에 46~53쌍). 예: '물품 보관함(Item case)·무기
    # 보관함(Weapon case)·문서 케이스'와 이름이 똑같은 거래 불가 변형(noFlea). 나중 것이 무조건 덮어쓰면
    # 시세 있는 원본이 색인에서 사라져 진짜 케이스를 조회해도 "시세 없음"이 뜬다.
    # 5.45 gs 탄약 팩(120발)·Girl poster 도 같은 모양. 화면에 같은 이름으로 보이는
    # 아이템이면 시세 있는 쪽이 사용자가 찾는 것이므로, 시세 없는 변형은 시세 있는
    # 원본을 가리지 못하게 한다. 둘 다 있거나 둘 다 없으면 나중 것이 이긴다.
    # 짧은 이름 별칭은 아래에서 by_name[전체 이름] 을 거치므로 함께 바로잡힌다.
    priced: dict[str, bool] = {}
    for it in items:
        name = it.get("name")
        if not name:
            continue
        # 상인 판매가만 있는 원본도 '시세 있음'으로 — 의약품 보관함(Medicine case, 플리 금지·상인 24만₽)이
        # 같은 이름의 거래 불가 변형(6a997c0…)에 가려 진짜 케이스를 조회해도 '시세 없음'이 떴다(통계 시세 없음 14건).
        has_price = bool(
            it.get("avg24hPrice") or it.get("lastLowPrice") or it.get("low24hPrice")
            or any((s.get("priceRUB") or 0) > 0 and not _is_flea(((s.get("vendor") or {}).get("name")) or "")
                   for s in it.get("sellFor") or [])
        )
        if name in by_name and priced.get(name) and not has_price:
            continue
        # 'BEAR/USEC 인식표'는 이름이 같은 변형이 11~12개(에디션·프레스티지·1.3 새 id)라 나중 것이 이기면
        # 그림도 없는 최신 변형(6aa2d5ee…·6ab60a62…, 상인 612₽)이 잡혔다 → 같은 조건이면 기본 인식표를 지킨다.
        # 다른 같은 이름 묶음(45개)은 어느 쪽이 맞는지 근거가 없어 예전 규칙 그대로.
        if name in by_name and by_name[name].get("id") in BASE_DOGTAG_IDS and priced.get(name) == has_price:
            continue
        by_name[name] = _build_cache_entry(it, hideout_idx)
        priced[name] = has_price
    # Alias by shortName too so ground-pickup / inventory-full ("공간 부족
    # (MP9)") OCR matches the same entry as the full inventory name. Short
    # names COLLIDE across items — e.g. ko "MP9" is shared by the B&T MP9 gun,
    # its suppressor AND its stock — and the old first-write-wins arbitrarily
    # gave "MP9" to the suppressor (user report: aimed at an MP9 on the
    # ground, card showed a wrong item). Resolution: a gun beats non-gun
    # items for the alias (ground/no-space labels are shortName-based and a
    # bare "MP9"-style label is far more often the weapon than one of its
    # mods); among equals, first write wins. A full catalog name is never
    # shadowed by an alias.
    alias_pick: dict[str, tuple[bool, str]] = {}  # short -> (is_gun, full_name)
    for it in items:
        name = it.get("name")
        if not name:
            continue
        short = (it.get("shortName") or "").strip()
        if not short or short == name:
            continue
        is_gun = "gun" in (it.get("types") or [])
        cur = alias_pick.get(short)
        if cur is None or (is_gun and not cur[0]):
            alias_pick[short] = (is_gun, name)
    for short, (_is_gun, full_name) in alias_pick.items():
        if short not in by_name:
            by_name[short] = by_name[full_name]
    # 키릴이 섞인 이름에 라틴 별칭을 더한다(_CYR_LOOKALIKE 참고). 기존 키는
    # 절대 가리지 않고, 바꾼 뒤에도 키릴이 남으면(진짜 러시아어 단어) 건너뛴다.
    # ru는 키릴 OCR로 읽으므로 대상이 아니다.
    if lang != "ru":
        for n in list(by_name.keys()):
            if not _CYRILLIC_RE.search(n):
                continue
            latin = n.translate(_CYR_LOOKALIKE)
            if latin != n and not _CYRILLIC_RE.search(latin) and latin not in by_name:
                by_name[latin] = by_name[n]
    _finish_install(lang, game_mode, by_name, source, ts)
    return by_name


_ALIAS_DOC: dict | None = None


def _item_aliases() -> dict[str, dict[str, str]]:
    """data/item_alias.json → {lang: {별칭: 아이템 id}}. 한 번만 읽고, 없거나 깨졌으면 빈 표."""
    global _ALIAS_DOC
    if _ALIAS_DOC is None:
        try:
            import sys as _sys
            from pathlib import Path as _P
            base = _P(getattr(_sys, "_MEIPASS", "")) if getattr(_sys, "frozen", False) else _P(__file__).resolve().parent
            doc = json.loads((base / "data" / "item_alias.json").read_text(encoding="utf-8"))
            _ALIAS_DOC = {k: v for k, v in doc.items() if not k.startswith("_") and isinstance(v, dict)}
        except Exception as e:  # noqa: BLE001
            print(f"[cache] item_alias.json unavailable: {e!r}")
            _ALIAS_DOC = {}
    return _ALIAS_DOC


def _finish_install(lang: str, game_mode: str, by_name: dict[str, dict], source: str, ts: float | None = None) -> None:
    """정규화 색인을 만들고 메모리 캐시에 설치. 네트워크 갱신(_install_catalog)과 디스크 복원(load_snapshots)이 같이 쓴다."""
    # 별칭표(data/item_alias.json): 게임 툴팁 표기가 카탈로그 이름과 다른 아이템('Wires 전선' ↔ '전선 묶음 (Bundle of
    # wires)'). 두 경로가 다 여기를 지나므로 스냅샷 복원 때도 붙는다. 기존 이름(전체·짧은 이름)은 절대 덮지 않는다.
    _ammo_index_cache.pop((lang, game_mode), None)
    aliases = _item_aliases().get(lang) or {}
    if aliases:
        by_id = {e.get("id"): e for e in by_name.values() if e.get("id")}
        added = 0
        for alias, item_id in aliases.items():
            entry = by_id.get(item_id)
            if entry is not None and alias not in by_name:
                by_name[alias] = entry
                added += 1
        if added:
            print(f"[cache] aliases ({lang}): {added}/{len(aliases)} attached")
    # 한국어판 이름의 영어·한국어 반쪽만으로도 찾게 한다. 영어 이름만 넣으면 퍼지가 영어 목록에서
    # 비슷한 다른 아이템을 고르고('Dorm room 303 key' → 203호 열쇠 — 틀린 시세), 한국어만 읽히면('전선 묶음') 못 찾는다.
    # 반쪽 글자가 다른 아이템 이름 어디에도 안 들어 있을 때만('개머리판' 같은 흔한 말은 수십 개 이름에 들어 있어 빠진다),
    # 기존 이름(전체·짧은 이름·별칭)은 덮지 않는다. 반쪽은 정확·정규화·단어 묶음 일치에만 쓰고 퍼지·앞부분 후보에는
    # 넣지 않는다 — 짧은 반쪽이 퍼지 후보가 되면 '청어 통조림' 이 '곰사연어 통조림' 에 끌려간다.
    half_keys: set[str] = set()
    if lang != "en":
        halves: dict[str, dict] = {}
        for n, entry in by_name.items():
            if entry.get("name") != n or not entry.get("id"):
                continue
            for p in _bilingual_halves(n, entry) or ():
                if len(p) >= 2 and p not in by_name:
                    halves[p] = entry
        # 정규화(_canon: 소문자·띄어쓰기 뺌·혼동 글자 접기)한 글자로 본다 — '개머리판 (빨간색)' 과 '개머리판(빨간색)' 은 같은 말
        blob = "\n".join(_canon(n) for n, e in by_name.items() if e.get("name") == n)
        for p, entry in halves.items():
            cp = _canon(p)
            if cp and blob.count(cp) == _canon(entry["name"]).count(cp):  # 자기 이름 밖에는 안 나온다
                by_name[p] = entry
                half_keys.add(p)
        # 반쪽까지 저장된 옛 디스크 스냅샷을 다시 읽으면 반쪽이 '이미 있는 이름'이라 위에서 빠지고 퍼지 후보에
        # 섞인다('알 수 없는 아이템' → 퍼지로 '알 수 없는 열쇠'). 같은 아이템을 가리키는 반쪽 모양 키는 반쪽으로 되돌리고,
        # 지금 목록에서 유일하지 않으면 지운다. 저장 쪽(_save_snapshot)은 반쪽을 안 쓴다.
        for n, entry in list(by_name.items()):
            if entry.get("name") != n or not entry.get("id"):
                continue
            for p in _bilingual_halves(n, entry) or ():
                old = by_name.get(p)
                if p in half_keys or old is None or old.get("id") != entry["id"] or p in (old.get("name"), old.get("short_name")):
                    continue
                cp = _canon(p)
                if cp and blob.count(cp) == _canon(n).count(cp):
                    half_keys.add(p)
                else:
                    del by_name[p]
        if half_keys:
            print(f"[cache] bilingual halves ({lang}): {len(half_keys)} attached")
    # 단어 묶음 색인(순서만 다른 이름) — 서로 다른 아이템이 같은 키면 None(모호).
    tok_map: dict[str, dict | None] = {}
    for n, entry in by_name.items():
        if len(n.split()) < 2:
            continue
        key = _tokkey(n)
        if key in tok_map and tok_map[key] is not entry:
            tok_map[key] = None
        elif key not in tok_map:
            tok_map[key] = entry
    # Canonical (OCR-confusion-folded) index for the last-resort exact match.
    # Built once per refresh so the hot path pays a single dict lookup.
    canon_map: dict[str, dict | None] = {}
    for n, entry in by_name.items():
        key = _canon_for(n, lang)
        if not key:
            continue
        prev = canon_map.get(key)
        if prev is None and key in canon_map:
            continue  # already marked ambiguous
        if prev is not None and prev is not entry:
            canon_map[key] = None  # two items collide → ambiguous, never match
        else:
            canon_map[key] = entry
    with _price_cache_lock:
        _price_cache[(lang, game_mode)] = by_name
        _canon_cache[(lang, game_mode)] = canon_map
        _tokset_cache[(lang, game_mode)] = tok_map
        _half_keys_cache[(lang, game_mode)] = half_keys
        _price_cache_ts[(lang, game_mode)] = ts if ts is not None else time.time()
        _price_cache_source[(lang, game_mode)] = source
    # Reuse the populated names for fuzzy matching too (one source of truth).
    with _names_lock:
        _names_cache[lang] = [n for n in by_name if n not in half_keys]
    print(f"[cache] refreshed ({lang},{game_mode}) - {len(by_name)} items [{source}]")


# ── 쓰는 조합만 갱신 ───────────────────────────────────────────
# 9개(ko·en·ru × regular·pve·pvp-season)를 10분마다 전부 받으면 사이드카가 30~60초 동안 코어 45~65% 를 쓴다.
# 조회는 (게임 언어, 모드) 하나만 쓴다 → 앱이 알려 준 조합(POST /catalog/active)과 최근 조회에 쓴
# 조합만 CACHE_TTL_SEC 마다 갱신. 나머지는 시작 때 디스크 스냅샷만 — 처음 쓰면 _cold_warm·mark_active 가 바로 받는다.
ACTIVE_WINDOW_SEC = 2 * 3600  # 조회에 쓴 조합은 이 시간 동안 '쓰는 중'
REFRESH_TICK_SEC = 60
_active_lock = threading.Lock()
_active_used: dict[tuple[str, str], float] = {}
_active_announced: tuple[str, str] | None = None
_refreshing_now: set[tuple[str, str]] = set()
# 실패한 조합을 F2 마다(mark_active)·1분 틱마다 곧바로 다시 받지 않는다(오프라인 F2 10번 = 30요청).
# 실패하면 30초부터 두 배씩 최대 10분 쉰다. 성공하면 초기화.
REFRESH_RETRY_MAX_SEC = 600
_refresh_fail: dict[tuple[str, str], tuple[int, float]] = {}


def market_age(lang: str, game_mode: str) -> float | None:
    """그 (언어, 모드) 시장 가격이 마지막으로 갱신된 뒤 지난 초. 모르면(GraphQL·옛 스냅샷) None. 네트워크 없음."""
    with _price_cache_lock:
        ts = _price_market_ts.get((lang, game_mode))
    return max(0.0, time.time() - ts) if ts else None


def _catalog_age(lang: str, game_mode: str) -> float:
    with _price_cache_lock:
        ts = _price_cache_ts.get((lang, game_mode))
    return time.time() - ts if ts else float("inf")


def _active_combos() -> list[tuple[str, str]]:
    now = time.time()
    with _active_lock:
        keys = {k for k, t in _active_used.items() if now - t < ACTIVE_WINDOW_SEC}
        if _active_announced:
            keys.add(_active_announced)
    return sorted(keys)


def _refresh_guarded(lang: str, game_mode: str) -> None:
    """같은 조합을 두 곳(틱·알림)에서 동시에 받지 않게."""
    key = (lang, game_mode)
    with _active_lock:
        if key in _refreshing_now:
            return
        n_fail, at = _refresh_fail.get(key, (0, 0.0))
        if n_fail and time.time() - at < min(REFRESH_RETRY_BACKOFF_SEC * 2 ** (n_fail - 1), REFRESH_RETRY_MAX_SEC):
            return
        _refreshing_now.add(key)
    try:
        _refresh_one(lang, game_mode)
        with _active_lock:
            _refresh_fail.pop(key, None)
        # 새 구경(패치 추가 탄)이 탄약표에 들어오게 — 예전처럼 갱신 뒤마다 탄약 캐시를 비운다
        with _ammo_cache_lock:
            _ammo_cache.clear()
    except Exception as e:  # noqa: BLE001
        print(f"[cache] refresh ({lang},{game_mode}) failed: {e!r}")
        with _active_lock:
            _refresh_fail[key] = (min(_refresh_fail.get(key, (0, 0.0))[0] + 1, 10), time.time())
    finally:
        with _active_lock:
            _refreshing_now.discard(key)


def mark_active(lang: str, game_mode: str, announced: bool = False) -> None:
    """이 조합을 쓰는 중으로 기록. 비었거나 TTL 이 지났으면 백그라운드로 바로 받는다(조회는 기다리지 않음)."""
    global _active_announced
    if lang not in ("ko", "en", "ru") or game_mode not in ("regular", "pve", "pvp-season"):
        return
    key = (lang, game_mode)
    with _active_lock:
        _active_used[key] = time.time()
        if announced:
            _active_announced = key
    if _catalog_age(lang, game_mode) > CACHE_TTL_SEC:
        threading.Thread(target=_refresh_guarded, args=key, daemon=True, name=f"catalog-{lang}-{game_mode}").start()


def _refresher_loop() -> None:
    """시작: 디스크 스냅샷 전부. 그 뒤 1분마다 '쓰는 조합'만 TTL 지나면 갱신."""
    try:
        load_snapshots()  # 네트워크 전에 디스크 스냅샷부터 — 첫 조회를 바로, 오프라인이면 끝까지 이걸로
    except Exception as e:  # noqa: BLE001
        print(f"[cache] snapshot restore failed: {e!r}")
    while True:
        for lang, game_mode in _active_combos():
            if _catalog_age(lang, game_mode) > CACHE_TTL_SEC:
                _refresh_guarded(lang, game_mode)
                time.sleep(1)
        time.sleep(REFRESH_TICK_SEC)


def start_background_refresher() -> None:
    """Idempotent - call from FastAPI lifespan to warm + keep cache fresh."""
    global _refresher_started
    with _refresher_lock:
        if _refresher_started:
            return
        _refresher_started = True
    t = threading.Thread(target=_refresher_loop, daemon=True, name="price-cache-refresher")
    t.start()
    print("[cache] background refresher started")


def _load_all_names(lang: str) -> list[str]:
    with _names_lock:
        if lang in _names_cache:
            return _names_cache[lang]
        try:
            response = requests.post(
                TARKOV_API_URL,
                json={"query": _QUERY_ALL_NAMES, "variables": {"lang": lang}},
                timeout=20,
            )
            response.raise_for_status()
            items = response.json().get("data", {}).get("items", [])
            names = [it["name"] for it in items if it.get("name")]
            _names_cache[lang] = names
            print(f"[tarkov_api] cached {len(names)} item names for lang={lang}")
            return names
        except Exception as e:
            print(f"[tarkov_api] failed to load all names for lang={lang}: {e!r}")
            _names_cache[lang] = []
            return []


def _find_closest_name(text: str, lang: str, cutoff: float = 0.6) -> str | None:
    names = _load_all_names(lang)
    if not names:
        return None
    matches = difflib.get_close_matches(text, names, n=1, cutoff=cutoff)
    return matches[0] if matches else None


def _query_by_name(name: str, lang: str, game_mode: str) -> list[dict]:
    if game_mode == "pvp-season":
        # 시즌 모드는 GraphQL enum에 없어 이 POST가 항상 실패한다 — 조회
        # 핫패스에서 10초 타임아웃을 기다리느니 빈 결과(→no-match)로 즉시
        # 강등한다. 시즌 시세는 워밍된 json 카탈로그가 전담한다.
        return []
    response = requests.post(
        TARKOV_API_URL,
        json={
            "query": _QUERY_BY_NAME,
            "variables": {"name": name, "lang": lang, "gameMode": game_mode},
        },
        timeout=10,
    )
    response.raise_for_status()
    return response.json().get("data", {}).get("items", [])


def _empty_result(matched_from: str | None = None) -> dict:
    return {
        "id": None,
        "name": None,
        "short_name": None,
        "width": None,
        "height": None,
        "weight": None,
        "icon": None,
        "flea": None,
        "flea_low_24h": None,
        "flea_high_24h": None,
        "flea_last_low": None,
        "flea_last_offer_count": None,
        "flea_change_48h_pct": None,
        "trader": None,
        "sell_for": [],
        "barters_for": [],
        "barters_using": [],
        "buy_for": [],
        "used_in_tasks": [],
        "crafts_for": [],
        "crafts_using": [],
        "needed_for_hideout": [],
        "caliber": None,
        "caliber_display": None,
        "matched_from": matched_from,
    }


_TOKSORT_CACHE: dict[int, dict[str, str]] = {}  # id(names 목록) → {단어 정렬 키: 이름} — 목록이 바뀌면(새로 받으면) 새로 만든다


def _toksort(s: str) -> str:
    return " ".join(sorted(s.lower().split()))


def _token_sort_match(item_name: str, names: list[str]) -> str | None:
    """단어 순서를 무시한 퍼지 — 양쪽 단어를 정렬해 견준다. 기준 0.8, 1·2등이 0.05 안이면 None(모호)."""
    key = id(names)
    idx = _TOKSORT_CACHE.get(key)
    if idx is None:
        idx = {}
        for n in names:
            if len(n.split()) >= 2:
                idx.setdefault(_toksort(n), n)
        _TOKSORT_CACHE.clear()  # 옛 목록 것은 버린다(언어별로 하나씩만 쓰므로 작게 유지)
        _TOKSORT_CACHE[key] = idx
    q = _toksort(item_name)
    cands = difflib.get_close_matches(q, list(idx.keys()), n=2, cutoff=0.8)
    if not cands:
        return None
    if len(cands) == 2:
        r1 = difflib.SequenceMatcher(None, q, cands[0]).ratio()
        r2 = difflib.SequenceMatcher(None, q, cands[1]).ratio()
        if r1 - r2 < 0.05:
            return None
    return idx[cands[0]]


_UNEXAMINED_RE = re.compile(r"알 수 없는 아이템|\bunknown item\b|неизвестный предмет", re.IGNORECASE)


def _prefix_candidates(item_name: str, cache: dict, lang: str, game_mode: str) -> list[str]:
    """입력이 정확한 앞부분인 목록 이름들(입력 6자+, 이름 길이의 30%+ 를 덮을 때)."""
    prefix_lower = item_name.strip().lower()
    if len(prefix_lower) < 6:
        return []
    half_keys = _half_keys_cache.get((lang, game_mode)) or ()
    return [n for n in cache if n not in half_keys and n.lower().startswith(prefix_lower) and len(prefix_lower) >= 0.3 * len(n)]


# ── 탄약 이름 맞추기 ─────────────────────────────────────────────
# 탄 이름은 짧고 서로 비슷해 글자 수만 세는 퍼지로는 옆 칸 글자가 섞였을 때 다른 탄이 뽑힌다
# ('특수 슬릇 9xigmm Pst (M62 GPS gzh' → 9x18mm PM PSO). 구경과 탄 이름 단어를 따로 견준다.
_AMMO_CALIBERS = ("5.45x39", "5.56x45", "7.62x25", "7.62x39", "7.62x51", "7.62x54", "9x18", "9x19", "9x21", "9x39", "4.6x30",
                  "5.7x28", "5.8x42", "6.8x51", "9.3x64", "12.7x55", "12.7x33", "12.7x99", "20x1", "23x75", "26x75", "40x46")
_OCR_DIGIT = {"0": "0oOdD", "1": "1iIl|!", "2": "2zZ", "3": "3", "4": "4", "5": "5sS", "6": "6bG", "7": "7", "8": "8Bg", "9": "9gq"}


def _caliber_re(cal: str) -> re.Pattern:
    body = "".join("[.,]?" if ch == "." else "[xXхХ×]" if ch == "x" else f"[{re.escape(_OCR_DIGIT[ch])}]" for ch in cal)
    return re.compile(rf"(?<![0-9A-Za-zА-Яа-яЁё.]){body}(?=\s?(?:mm|мм))")


_CALIBER_RES = {c: _caliber_re(c) for c in _AMMO_CALIBERS}
_CALIBER_SHAPE = re.compile(r"(?<![0-9A-Za-zА-Яа-яЁё.])[0-9oOdDiIl|!zZsSbBgGq.,]{1,5}[xXхХ×][0-9oOdDiIl|!zZsSbBgGq]{1,2}\s?(?:mm|мм)"
                            r"(?:(?<=4mm)\s?R|(?<=4мм)\s?[RР])?")  # 7.62x54mm R 의 R 은 뒤 글자에 붙어 읽힌다('RT-46M')
_AMMO_SPLIT = re.compile(r"[\s()\[\]{}]+")
_AMMO_COUNT = re.compile(r"[(\[]([^()\[\]]*?)\s*(?:pcs|p[eE]s|rounds|발|штук|шт)", re.IGNORECASE)
_AMMO_PACK = re.compile(r"\bpack\b|\bammo\b|\bp[ce]s\b|[탄단]약\s*(?:팩|상자)|пачка", re.IGNORECASE)
_AMMO_COUNT_CUT = re.compile(r"[(\[]\s*[0-9][0-9oOcC]{0,2}(?![0-9A-Za-zА-Яа-яЁё]|\s*[)\]])")  # 뒤가 잘린 개수 '(50 pcs)' → '(5C'
_PACK_WORDS = ("ammo pack", "пачка патронов", "патронов в")
_AMMO_NOISE = {_ocr_tie_key(w.translate(_CYR_LOOKALIKE)) for w in ("gzh", "gs", "гж", "гс", "ammo", "pack", "box", "탄약", "팩", "상자", "Пачка", "патронов")}
_ammo_index_cache: dict[tuple[str, str], tuple[int, int, list[tuple]]] = {}


def _ammo_word(w: str) -> str:
    return _ocr_tie_key(w.translate(_CYR_LOOKALIKE))


def _text_calibers(text: str) -> set[str]:
    """글에서 읽히는 구경들 — 'g' 는 8·9 둘 다로 읽히므로('9xigmm') 여럿일 수 있다."""
    return {c for c, r in _CALIBER_RES.items() if r.search(text)}


_CALIBER_FOLD = str.maketrans("oOdDiIl|!zZsSbBGgqXхХ×", "0000" "11111" "22" "55" "88" "6" "99" "xxxx")


def _near_calibers(text: str) -> set[str]:
    """글의 구경과 숫자가 한 자리만 다르거나 같은 구경들. 숫자가 빠져 길이가 다르면 가릴 수 없어 전부."""
    m = _CALIBER_SHAPE.search(text)
    if not m:
        return set(_AMMO_CALIBERS)
    d = re.sub(r"[^0-9x]", "", m.group(0).translate(_CALIBER_FOLD))
    known = {c: c.replace(".", "") for c in _AMMO_CALIBERS}
    if not any(len(k) == len(d) for k in known.values()):
        return set(_AMMO_CALIBERS)
    near = {c for c, k in known.items() if len(k) == len(d) and sum(x != y for x, y in zip(k, d)) <= 1}
    return near or {c for c, k in known.items() if k.split("x")[0] == d.split("x")[0]}  # 없는 구경('5.56x39') — 앞 숫자가 같은 것


def _looks_pack(text: str) -> bool:
    """'ammo pack' 이 깨져 읽힌 글('ammD Dack')도 상자로 본다 — 못 알아보면 낱알 탄으로 나온다."""
    if _AMMO_PACK.search(text) or _AMMO_COUNT_CUT.search(text):
        return True
    ws = [w.lower() for w in _AMMO_SPLIT.split(text) if w]
    return any(difflib.SequenceMatcher(None, f"{a} {b}", p).ratio() >= 0.7 for a, b in zip(ws, ws[1:]) for p in _PACK_WORDS)


def _ammo_parts(name: str) -> tuple[frozenset, bool, str]:
    """(탄 이름 단어들, 상자인가, 상자의 개수) — 구경·gzh·'탄약 팩' 같은 공통 글자는 뺀다."""
    m = _AMMO_COUNT.search(name)
    pack = _looks_pack(name)
    body = _CALIBER_SHAPE.sub(" ", _AMMO_COUNT.sub(" ", name) if m else name, count=1)
    words = frozenset(w for w in map(_ammo_word, _AMMO_SPLIT.split(body)) if w and w not in _AMMO_NOISE)
    return words, pack, _ammo_word(m.group(1)) if m else ""


def _ammo_index(cache: dict, lang: str, game_mode: str) -> list[tuple]:
    """[(이름, 구경, 단어들, 상자인가, 개수)] — 목록이 새로 설치되면 다시 만든다."""
    got = _ammo_index_cache.get((lang, game_mode))
    if got and got[:2] == (id(cache), len(cache)):
        return got[2]
    rows = []
    for n, e in list(cache.items()):
        if not e.get("caliber"):
            continue
        cals = _text_calibers(n)
        if len(cals) == 1:
            words, pack, count = _ammo_parts(n)
            if words:
                rows.append((n, next(iter(cals)), words, pack, count))
    _ammo_index_cache[(lang, game_mode)] = (id(cache), len(cache), rows)
    return rows


def _ammo_run(text: str) -> frozenset:
    """구경 바로 뒤에 이어지는 단어들(gzh·괄호 앞까지) — 뒤에 섞인 옆 칸 글자를 뺀 탄 이름."""
    m = _CALIBER_SHAPE.search(text)
    out = []
    for w in re.split(r"[(\[{]", text[m.end():])[0].split() if m else ():
        k = _ammo_word(w)
        if k in _AMMO_NOISE:
            break
        out.append(k)
    return frozenset(out)


def _ammo_fit(rows: list[tuple], cals: set[str], words: frozenset, pack: bool, count: str) -> tuple | None:
    """구경이 cals 안이고 탄 이름 단어가 words 에 모두 있는 것 중 가장 많이 맞는 하나. 없으면 None, 여럿이라 못 가르면 ()."""
    fit = [r for r in rows if r[1] in cals and r[3] == pack and r[2] <= words]
    size = max((sum(map(len, r[2])) for r in fit), default=0)
    fit = [r for r in fit if sum(map(len, r[2])) == size]
    if pack and len(fit) > 1:
        fit = [r for r in fit if r[4] == count]
    elif not fit:
        return None
    return fit[0] if len(fit) == 1 else ()


def _ammo_pick(text: str, rows: list[tuple], cals: set[str]) -> str | None:
    """글에 단어가 그대로 다 있는 탄. 구경 한 자리만 다른 쪽이 단어를 더 많이 설명하면 그쪽
    ('9x19mm PM PSO' → 9x18mm PM PSO: 9x19 에는 PM 이 없다)."""
    if not cals:
        return None
    words, pack, count = _ammo_parts(text)
    near = _near_calibers(text) | cals
    for ws in (_ammo_run(text), words):
        got = _ammo_fit(rows, cals, ws, pack, count)
        wide = _ammo_fit(rows, near, ws, pack, count)
        if got and wide and got[2] < wide[2]:
            return wide[0]
        if got is not None:
            return got[0] if got else None
    return None


def _ammo_supported(text: str, row: tuple) -> bool:
    """탄 이름 단어가 하나하나 글에 (한두 글자 틀리게라도) 있는가. 글이 이름의 앞부분뿐이면 있는 것으로 본다."""
    words = _ammo_parts(text)[0]
    if words and words <= row[2]:
        return True
    return all(any(difflib.SequenceMatcher(None, w, t).ratio() >= 0.5 for t in words) for w in row[2])


def _ammo_check(text: str, hit: str, rows: list[tuple], cals: set[str]) -> str | None:
    """퍼지가 고른 이름 확인. 구경이 다르거나 글에 없는 단어가 든 탄이면 한 자리만 다른 구경에서 다시 찾고, 없으면 None."""
    row = next((r for r in rows if r[0] == hit), None)
    if row is None:
        return None if cals and _AMMO_PACK.search(hit) else hit
    near = _near_calibers(text)
    if row[1] in (cals or near) and _ammo_supported(text, row):
        return hit
    words, pack, count = _ammo_parts(text)
    got = _ammo_fit(rows, near, _ammo_run(text), pack, count) or _ammo_fit(rows, near, words, pack, count)
    return got[0] if got else None


def _cache_lookup(
    item_name: str, lang: str, game_mode: str, matched_from: str | None
) -> dict | None:
    """Hot-path cache hit (exact + fuzzy). Returns a result dict ready to
    return, or None if cache is empty / no fuzzy hit either. Even stale
    caches are served - the background refresher will eventually update."""
    cache = _price_cache.get((lang, game_mode))
    if not cache:
        return None

    # Exact hit
    entry = cache.get(item_name)
    if entry:
        return {**entry, "matched_from": matched_from, "match_kind": "c"}  # 계측: 정확

    # Canonical confusion-fold match (0↔O, 1/i↔l, 5↔S, 8↔B, …) BEFORE fuzzy:
    # an unambiguous fold hit is a *certain* identification of a pure
    # character-confusion misread, while case-sensitive difflib at 0.6 can
    # snipe those same misreads onto the WRONG item first (verified against
    # the live catalog: e.g. 'SALEWA' fuzzy-matched 'SAW' when fuzzy ran
    # first; canon resolves it exactly with zero mis-matches). Ambiguous
    # folds are indexed as None and fall through to fuzzy/prefix below.
    # 짧은 조각은 '추정 일치'(정규화·퍼지)를 하지 않는다 — 빈 곳에서 조회해도 무언가 답하는 것을 막는다.
    # 빈 바닥·벽·UI 테두리에서 OCR 이 흔히 내는 2~3글자 잡문자열이 정규화로 'll/Il/1l'→L1 주사기, 'ss'→스페이서,
    # 퍼지로 'RU'→루블(RUB 0.8), 'PMC'→PM 권총, 'USE'→USEC 인식표처럼 한 글자 긴 짧은 이름에 붙는다
    # (difflib 2M/(a+b): 2자 vs 3자 0.8, 3자 vs 4~5자 0.75~0.86 — 컷오프 0.75 를 넘는다).
    # 정확 일치(AP·PS·SAS·MP9·CAT)는 위에서 이미 끝나 그대로다.
    # 잃는 것 = 3자 이하 짧은 이름의 1글자 오독 구제('MP8'·'PP9' 처럼 어차피 오답인 경우가 대부분).
    n_chars = len(item_name.strip())
    # 아직 검사 안 한 아이템의 툴팁 이름은 추정 일치(정규화·퍼지)를 하지 않는다 — en 'Unknown item' 이 퍼지로
    # 'Unknown key'(다른 아이템)에 붙으면 화면의 '검사하면 이름이 보여요' 안내(lookupOutcome.isUnexaminedText)도 안 뜬다.
    # ko 는 실제 화면에서 확인한 문구, en·ru 는 추정(틀려도 손해 없음 — 원래 오답이던 경우만 끊는다)
    if _UNEXAMINED_RE.search(item_name):
        return None
    canon_map = _canon_cache.get((lang, game_mode)) if n_chars >= 3 else None
    if canon_map:
        entry = canon_map.get(_canon_for(item_name, lang))
        if entry is not None:
            print(f"[cache] canon: {item_name!r} -> {entry['name']!r}")
            return {**entry, "matched_from": matched_from or item_name, "match_kind": "f"}  # 정규화

    # 단어 묶음이 똑같은 이름이 하나뿐이면 확실한 일치 — 퍼지(0.6)보다 먼저. OCR 이 영어를 먼저 읽어
    # 'Dorm room 306 key 기숙사 306호실 열쇠' 가 되면 퍼지가 'Dorm room 204 key' 를 고른다.
    if n_chars >= 8 and len(item_name.split()) >= 2:
        tok_map = _tokset_cache.get((lang, game_mode))
        entry = tok_map.get(_tokkey(item_name)) if tok_map else None
        if entry is not None:
            print(f"[cache] token-set: {item_name!r} -> {entry['name']!r}")
            return {**entry, "matched_from": matched_from or item_name, "match_kind": "f"}  # 정규화(단어 묶음)

    ammo_rows: list[tuple] = []
    ammo_cals: set[str] = set()
    if _CALIBER_SHAPE.search(item_name):  # '9x19mm' 처럼 mm 가 붙은 구경 = 탄 이름(총·탄창 이름에는 mm 가 없다)
        ammo_rows = _ammo_index(cache, lang, game_mode)
        ammo_cals = _text_calibers(item_name)
        hit = _ammo_pick(item_name, ammo_rows, ammo_cals)
        entry = cache.get(hit) if hit else None
        if entry is not None:
            print(f"[cache] ammo: {item_name!r} -> {hit!r}")
            return {**entry, "matched_from": matched_from or item_name, "match_kind": "p"}

    # Fuzzy match against cached names. Re-use the pre-built names list
    # populated by _refresh_one() so we don't rebuild list(cache.keys())
    # (~5k entries) on every fuzzy fallback. Falls back to the live keys
    # view when the names cache is empty (cold cache path).
    with _names_lock:
        names = _names_cache.get(lang)
    if not names:
        halfk = _half_keys_cache.get((lang, game_mode)) or ()
        names = [n for n in cache if n not in halfk]
    # 짧은 조각은 더 엄격하게: 'SPACE'→PACA(0.67), 'Jnatt'→Wyatt(0.60) 같은
    # 거짓 양성은 전부 5~7자 조각이 0.6 기준을 턱걸이로 넘은 것. 글자 수가 적을수록 한두 글자 차이가
    # 비율을 크게 흔들므로 길이별 기준을 둔다. 'Bolte'→'Bolts'(0.80), 4자 1글자 오독(0.75)은 그대로 통과.
    cutoff = 0.75 if n_chars <= 5 else 0.7 if n_chars <= 8 else 0.6
    matches = difflib.get_close_matches(item_name, names, n=3, cutoff=cutoff) if n_chars >= 4 else []
    # 애매하면 고르지 않는다(못 찾음이 엉뚱한 시세보다 낫다). n=1 이면 동점·근소 차이도 문자열 순서로
    # 하나를 확신 있게 고른다('Dorm room 1 key' →
    # Dorm room 315 key, '2/70 Poleva-3' → 20/70 …). ① 1등이 2등보다 맞은 글자 수(difflib 의 M)가 하나 이상
    # 많지 않으면 모호(점수 차 기준은 긴 이름에서 한 글자 차이를 못 가려 맞는 답까지 버린다) ② 입력이 다른 이름의 정확한
    # 앞부분(잘린 긴 이름)이고 퍼지 점수가 0.9 미만이면 앞부분 일치(아래)에 맡긴다('Military COFDM' 이 Military cable 로 가지 않게).
    if matches:
        sms = [difflib.SequenceMatcher(None, item_name, m) for m in matches]
        mcount = [sum(b.size for b in sm.get_matching_blocks()) for sm in sms]
        # 맞은 글자 수가 같아도 1등이 더 짧으면(빠진 글자를 덜 가정) 1등 — 'HK G36 … E' 대 'E2'. 길이까지 같으면 모호('RB-MP1' → 21·13)
        rival = [i for i in range(1, len(mcount)) if mcount[0] - mcount[i] < 1 and len(matches[i]) <= len(matches[0])]
        if rival:
            # 동점이면 OCR 헷갈림(0↔D·O, 6↔G, 1↔I·l, 5↔S …)과 마침표·쉼표를 접고 다시 센다 — 한 후보가 한 글자 이상 앞서면 그것.
            # 예: '6L2D' → 6L20(6L23 아님)·'3Dmm' → 30mm(34mm 아님)·'VI' → V1(V2 아님)·'M85GAI' → M856A1
            qk = _ocr_tie_key(item_name)
            pool = difflib.get_close_matches(item_name, names, n=6, cutoff=cutoff)
            # 위와 같은 기준: 맞은 글자 수가 많고, 같으면 짧은 쪽('V1' 대 'V1) 기본'), 그래도 같으면 한글 자모 단위로 맞은 수
            # ('불택' → 블랙·레토). 셋 다 같은 후보가 또 있으면 모호
            qj = _jamo(qk)
            # 넷째: 읽은 글자에 통째로 있는 숫자 덩어리 수. '1/2 30발 SR-ZM 9x21 탄창'은
            # 30발·20발이, '…room 221 38 key'는 221·218 이 앞 셋이 같다 — '30'·'221'이 그대로 있는 쪽. 숫자 한 자리가
            # 빠진 글자('room 21 key')는 어느 후보의 덩어리와도 안 맞아 그대로 모호
            qn = set(_DIGIT_RUN.findall(item_name))
            fc = sorted(
                (
                    -sum(b.size for b in difflib.SequenceMatcher(None, qk, _ocr_tie_key(m)).get_matching_blocks()),
                    len(m),
                    -sum(b.size for b in difflib.SequenceMatcher(None, qj, _jamo(_ocr_tie_key(m))).get_matching_blocks()),
                    -len(qn & set(_DIGIT_RUN.findall(m))),
                    m,
                )
                for m in pool
            )
            if len(fc) >= 2 and fc[1][:4] != fc[0][:4]:
                print(f"[cache] fuzzy tie broken by OCR fold: {item_name!r} -> {fc[0][4]!r}")
                matches = [fc[0][4]]
            else:
                print(f"[cache] fuzzy ambiguous: {item_name!r} -> {matches[:2]!r}")
                matches = []
        elif sms[0].ratio() < 0.9 and len(item_name.strip()) >= 6 and _prefix_candidates(item_name, cache, lang, game_mode):
            matches = []  # 앞부분 일치가 처리
    q1 = item_name.strip()
    if matches and " " not in q1 and len(q1) - len(matches[0]) >= 3 and difflib.SequenceMatcher(None, q1, matches[0]).ratio() < 0.75:
        # 한 단어 화면 글자가 더 짧은 짧은 이름에 붙지 않게('Microsoft' → Micron 총열덮개 0.67).
        # OCR 오독은 글자를 바꾸지 세 글자씩 보태지 않는다
        print(f"[cache] fuzzy too long for {matches[0]!r}: {item_name!r}")
        matches = []
    if matches:
        hit = _ammo_check(item_name, matches[0], ammo_rows, ammo_cals) if ammo_rows else matches[0]
        # cache.get (not cache[hit]): the names list and the price cache can
        # drift out of sync across a refresh generation — names is published
        # with the full catalog while a cold-path lookup backfills only one
        # price entry, so fuzzy can hit a name not yet in `cache`. A bare
        # subscript would KeyError → /lookup 500 (and poison every fuzzy
        # lookup until the next refresh). Miss → fall through to prefix/cold.
        entry = cache.get(hit) if hit else None
        if entry is None and ammo_rows:
            print(f"[cache] ammo rejected: {item_name!r} -> {matches[0]!r}")
            return None
        if entry is not None:
            print(f"[cache] fuzzy: {item_name!r} -> {hit!r}")
            return {**entry, "matched_from": matched_from or item_name, "match_kind": "p"}  # 퍼지

    # 단어 순서가 뒤바뀐 OCR — '20x1mm toy gun' 툴팁을 EasyOCR 가 조각 순서를 'gun','toy' 로 돌려주면 '2Dxlmm gun toy'
    # 가 되어 퍼지 0.571(기준 0.6)로 못 찾는다. 양쪽 단어를 정렬해 다시 견주면 0.857. 순서를 무시하는 만큼
    # 엄격하게: 단어 2개 이상·8자 이상만, 기준 0.8, 1·2등이 0.05 안이면 모호해서 안 고른다.
    if n_chars >= 8 and len(item_name.split()) >= 2:
        hit = _token_sort_match(item_name, names)
        if hit is not None and ammo_rows:
            hit = _ammo_check(item_name, hit, ammo_rows, ammo_cals)
        if hit is not None:
            entry = cache.get(hit)
            if entry is not None:
                print(f"[cache] token-sort: {item_name!r} -> {hit!r}")
                return {**entry, "matched_from": matched_from or item_name, "match_kind": "p"}  # 퍼지(단어 순서)

    # Prefix fallback for long item names that don't fit the user's capture
    # box. When the box is narrow, OCR catches only the start of the item
    # name (e.g. "GP-25 attachment" instead of "GP-25 attachment for the
    # Kalashnikov system") — fuzzy ratio for a heavy right-truncation drops
    # below cutoff so the match fails. Try matching against catalog names
    # that START WITH the OCR text instead. Requires the captured prefix to
    # be at least 6 chars AND to cover at least 30% of the matched name
    # length so a short generic prefix ("5.45") can't snipe an unrelated
    # long name. When multiple catalog names share the prefix, prefer the
    # shortest one (most specific to the captured fragment).
    item_stripped = item_name.strip()
    if len(item_stripped) >= 6:
        prefix_candidates = _prefix_candidates(item_name, cache, lang, game_mode)
        if prefix_candidates:
            hit = min(prefix_candidates, key=len)
            # 가장 짧은 길이의 후보가 서로 다른 아이템이면 고르지 않는다 — 목록 순서로 하나를 고르면
            # 'equipment' → 잠긴 장비 상자(Rare/Epic/BP 0 중 하나)·'RB-ORB' → ORB1/ORB3 중 하나가 확신 있게 뜬다
            tie = {(cache.get(n) or {}).get("id") or n for n in prefix_candidates if len(n) == len(hit)}
            if len(tie) > 1:
                print(f"[cache] prefix ambiguous: {item_name!r} -> {sorted(n for n in prefix_candidates if len(n) == len(hit))[:3]!r}")
                prefix_candidates = []
        if prefix_candidates:
            # cache.get for the same generation-skew reason as the fuzzy path
            # above (here a concurrent refresh could also drop the key between
            # the comprehension and the read). Miss → fall through to cold-path.
            entry = cache.get(hit)
            if entry is not None:
                print(f"[cache] prefix: {item_name!r} -> {hit!r}")
                return {**entry, "matched_from": matched_from or item_name, "match_kind": "k"}  # 앞부분

    # Cache populated but no name matches. Return None (not an empty result)
    # so the caller falls through to the cold-path GraphQL query — that's how
    # newly-released items (post-cache-warmup patch additions) get found.
    # Returning _empty_result here used to make every novel item silently
    # invisible until app restart.
    return None


def _is_junk_ocr(text: str) -> bool:
    """Reject obvious garbage OCR before burning GraphQL calls + fuzzy
    matching against the full 4700-item catalog. Common cause: capture
    region misaligned for the user's resolution (QHD/4K with 1080p
    defaults) — OCR grabs empty UI or partial chars and we'd otherwise
    spend up to ~20s per attempt on doomed network lookups.

    Heuristics (validated against the full live catalog, 4946 items × 2
    languages → 0% full-name false positives, <1% shortName FP):
      - n < 2: single chars are noise (longest real names are >70 chars
        anyway; shortest real Korean items are 2 chars like 비누 / 송곳)
      - n > 80: multi-line UI captures
      - 0 letters in stripped text: pure digit/symbol noise ("..", "12345",
        "*&^%"). Items with any letter (incl. "M855", "AR-15 10.3\"",
        "비누", "5.56x45mm M855A1") pass.
    """
    stripped = text.strip()
    n = len(stripped)
    if n < 2 or n > 80:
        return True
    # Need at least one alphabetic char (Latin or Hangul). Anything with
    # zero letters is reliably noise — separators, digits, punctuation.
    return not any(c.isalpha() or "가" <= c <= "힣" for c in stripped)


def has_price_cache(lang: str, game_mode: str) -> bool:
    """True when the full-catalog price cache for this (lang, mode) is
    populated — i.e. a cache miss is meaningful (the item almost certainly
    isn't on the server either, barring a brand-new patch item)."""
    return bool(_price_cache.get((lang, game_mode)))


# 차가운 경로(이 언어·모드 카탈로그가 아직 없음)에서 GraphQL 단건 조회 대신 json 카탈로그를
# 그 자리에서 한 번 채운다. 잠금으로 한 번에 하나만, 실패하면 60초는 다시 안 함(조회마다 다운로드 방지).
_cold_warm_lock = threading.Lock()
_cold_warm_failed_at: dict[tuple[str, str], float] = {}
COLD_WARM_RETRY_SEC = 60


def _cold_warm(lang: str, game_mode: str) -> bool:
    """Make sure the (lang, mode) catalog is loaded; True when it is afterwards."""
    if has_price_cache(lang, game_mode):
        return True
    key = (lang, game_mode)
    with _cold_warm_lock:
        if has_price_cache(lang, game_mode):  # another lookup warmed it while we waited
            return True
        if time.time() - _cold_warm_failed_at.get(key, 0.0) < COLD_WARM_RETRY_SEC:
            return False
        try:
            n = _refresh_one(lang, game_mode)
            print(f"[tarkov_api] cold warm {lang}/{game_mode}: {n} items")
        except Exception as e:
            print(f"[tarkov_api] cold warm failed {lang}/{game_mode}: {e!r}")
        if has_price_cache(lang, game_mode):
            return True
        _cold_warm_failed_at[key] = time.time()
        return False


def get_item_price(
    item_name: str,
    lang: str = "ko",
    game_mode: str = "regular",
    corrections: dict[str, str] | None = None,
    allow_cold: bool = True,
) -> dict:
    """allow_cold=False: on a cache miss, return no-match WITHOUT the
    cold-path GraphQL round trip — honored only while the catalog cache is
    populated (a full snapshot makes the network re-check redundant except
    for brand-new patch items). The /lookup capture flow passes False for
    its many per-fragment probes and spends the network budget ONCE at the
    end on the best-read candidates (main._cold_rescue). Previously every
    no-match string cost a 0.3-1s round trip, multiplied across attempts ×
    fragments — the dominant latency behind a user's ~7s lookups. Cold-start
    behavior (cache not yet populated) is unchanged: network as before."""
    if not item_name:
        return _empty_result()

    matched_from: str | None = None

    # User-trained OCR correction takes priority over fuzzy matching. The
    # frontend ships the dict each call; key is the lowercased OCR text.
    if corrections:
        key = item_name.strip().lower()
        if key in corrections:
            corrected = corrections[key]
            if corrected and corrected != item_name:
                print(
                    f"[tarkov_api] user correction: {item_name!r} -> {corrected!r}"
                )
                matched_from = item_name
                item_name = corrected

    # Reject obvious junk OCR *after* corrections (so user-trained
    # mappings still work) but *before* cold-path GraphQL + fuzzy. Spares
    # us the 10s-per-network-call cost when capture region is misaligned.
    # 목록에 정확히 있는 이름은 잡문자로 보지 않는다 — 80자가 넘는 이름(A.P. 아파트 키카드 3종)도 정확한 이름이면 찾는다.
    if _is_junk_ocr(item_name) and not (len(item_name.strip()) > 80 and item_name in (_price_cache.get((lang, game_mode)) or {})):
        print(f"[tarkov_api] junk OCR rejected: {item_name!r}")
        return _empty_result(matched_from)

    # Fast path: in-memory cache.
    cached = _cache_lookup(item_name, lang, game_mode, matched_from)
    if cached is not None:
        return cached

    # Cache-only probe: the caller defers the network to a single end-of-
    # request rescue. Only honored when the cache holds the full catalog —
    # with an empty cache (cold start) the network below is the only source.
    if not allow_cold and has_price_cache(lang, game_mode):
        return _empty_result(matched_from)

    # GraphQL 은 죽어 있어 아래 단건 조회는 10초 기다린 뒤 실패만 한다.
    # 카탈로그가 이미 있으면 그 결과가 답(새 아이템은 '못 찾음 → json 즉시 재갱신'이 맡음),
    # 없으면 json 카탈로그를 지금 채워서 다시 찾는다. 둘 다 안 될 때만 GraphQL 로 내려간다.
    if _cold_warm(lang, game_mode):
        cached = _cache_lookup(item_name, lang, game_mode, matched_from)
        return cached if cached is not None else _empty_result(matched_from)

    # Last resort (json catalog unreachable too): individual GraphQL queries,
    # the pre-v0.4.0 flow.
    # Network errors degrade to "no match" instead of raising: an unhandled
    # exception here 500s the request, and during a tarkov.dev outage the
    # zoom-out rescue feeds MORE unmatched text into this path — the stale
    # in-memory cache keeps real lookups working, so a cold-path miss must
    # never take the whole lookup down with it.
    try:
        items = _query_by_name(item_name, lang, game_mode)
    except Exception as e:
        print(f"[tarkov_api] cold-path query failed: {e!r} - degrading to no-match")
        return _empty_result(matched_from)

    if not items:
        closest = _find_closest_name(item_name, lang)
        if closest and closest != item_name:
            print(f"[tarkov_api] fuzzy match: {item_name!r} -> {closest!r}")
            if matched_from is None:
                matched_from = item_name
            try:
                items = _query_by_name(closest, lang, game_mode)
            except Exception as e:
                print(f"[tarkov_api] cold-path retry failed: {e!r} - degrading to no-match")
                return _empty_result(matched_from)

    if not items:
        return _empty_result(matched_from)

    item = items[0]
    entry = _build_cache_entry(item, _get_hideout_index(lang))
    # Backfill the cache with this single entry so the next lookup is hot.
    with _price_cache_lock:
        _price_cache.setdefault((lang, game_mode), {})[item["name"]] = entry
    return {**entry, "matched_from": matched_from}
