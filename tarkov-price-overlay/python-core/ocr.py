import os
import re
import shutil
import sys
import threading

import cv2
import easyocr
import numpy as np
import torch

# torch 기본 스레드(코어 수만큼)로 OCR 이 돌면 그 순간 여러 코어를 써서 게임(메인 스레드에 묶임)과
# 다투고 프레임이 떨어진다. 작은 조각 OCR 은 4스레드 넘게 줘도 거의 안 빨라진다.
# 반대로 2스레드로 떨어지면 크게 느려져(툴팁 조각 1장: 2스레드 457ms · 3 → 347 · 4 → 313 · 8 → 260)
# 논리 코어의 절반, 최소 3·최대 4.
OCR_THREADS = max(3, min(4, (os.cpu_count() or 8) // 2))
try:
    torch.set_num_threads(OCR_THREADS)
    torch.set_num_interop_threads(1)
except Exception:  # noqa: BLE001 — 이미 병렬 작업이 시작됐으면 interop 은 못 바꾼다(무시)
    pass


def _resource_base() -> str:
    """Return the directory that holds bundled resources.
    - dev / source run: this file's directory (python-core/)
    - PyInstaller frozen: sys._MEIPASS (onedir => <app>/_internal)
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS  # type: ignore[attr-defined]
    return os.path.dirname(os.path.abspath(__file__))


# Bundle EasyOCR models with the project rather than the user-global
# ~/.EasyOCR cache so the app is self-contained.
MODEL_DIR = os.path.join(_resource_base(), "models", "easyocr")
os.makedirs(MODEL_DIR, exist_ok=True)


def _migrate_legacy_models() -> None:
    """One-time copy from the user-global ~/.EasyOCR/model into the
    project-local MODEL_DIR so we don't re-download on first run."""
    legacy = os.path.expanduser("~/.EasyOCR/model")
    if not os.path.isdir(legacy):
        return
    moved = 0
    for fname in os.listdir(legacy):
        src = os.path.join(legacy, fname)
        dst = os.path.join(MODEL_DIR, fname)
        if os.path.isfile(src) and not os.path.exists(dst):
            shutil.copy2(src, dst)
            moved += 1
    if moved:
        print(f"[ocr] migrated {moved} EasyOCR model file(s) to {MODEL_DIR}")


_migrate_legacy_models()

_readers: dict[tuple[str, ...], easyocr.Reader] = {}
_reader_lock = threading.Lock()


def _load_craft(path, quantize):
    from easyocr.detection import CRAFT, copyStateDict

    # Building the VGG backbone normally allocates a large temporary classifier
    # that CRAFT discards. Construct only metadata, then attach the real weights.
    with torch.device("meta"):
        net = CRAFT()
    # EasyOCR 1.7.2 verifies the bundled legacy checkpoint in getDetectorPath
    # before initDetector. Its pre-zip format requires the same loader as EasyOCR.
    weights = torch.load(path, map_location="cpu", weights_only=False)
    net.load_state_dict(copyStateDict(weights), strict=True, assign=True)
    if any(t.is_meta for t in (*net.parameters(), *net.buffers())):
        raise RuntimeError("Incomplete CRAFT weights")
    if quantize:
        torch.quantization.quantize_dynamic(net, dtype=torch.qint8, inplace=True)
    return net.eval()


class _Reader(easyocr.Reader):
    def initDetector(self, detector_path):
        if self.device == "cpu" and self.detect_network == "craft":
            # Only the recognizer changes with language. Each reader still sets
            # up its own detection callbacks and language-specific dictionaries.
            for other in _readers.values():
                if other.device == self.device and other.detect_network == self.detect_network:
                    return other.detector
            try:
                return _load_craft(detector_path, self.quantize)
            except (TypeError, AttributeError, ImportError, RuntimeError, NotImplementedError) as exc:
                print(f"[ocr] using standard EasyOCR detector loader: {exc!r}")
        return super().initDetector(detector_path)


def _get_reader(langs: tuple[str, ...]) -> easyocr.Reader:
    if langs in _readers:
        return _readers[langs]
    with _reader_lock:
        if langs in _readers:
            return _readers[langs]
        print(f"[ocr] loading reader langs={langs} from {MODEL_DIR}")
        _readers[langs] = _Reader(
            list(langs),
            gpu=False,
            model_storage_directory=MODEL_DIR,
        )
        print(f"[ocr] reader ready for langs={langs}")
    return _readers[langs]


def _to_gray(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    if image.shape[-1] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


# EFT tooltip background envelope (HSV) — conservative pass-1 thresholds.
# Goal here is to drop ONLY obviously-not-tooltip pixels (highly saturated
# colored icons, bright UI), while keeping anything plausibly on the
# tooltip's dark-grey panel. The first attempt at this filter (S<50 and
# 15<=V<=110) inverted on real EFT captures — actual tooltip BG can be
# near-black (V<15) and tooltips often OVERLAP neighboring item icons
# (so "RatCola"-style icon text ends up over the tooltip BG too). Loose
# bounds + the multi-candidate retry by length (longest fragment wins)
# is the safer combo until we have a debug capture for precise tuning.
#   S (saturation): max 100 — drop only clearly colored backgrounds
#   V (value):      max 150 — drop bright UI elements
# Tighten these once we have a real debug PNG to sample EFT tooltip pixels
# against. Set TARKOV_DEBUG_CAPTURE=1 to write captures to _debug_captures/.
_TOOLTIP_S_MAX = 100
_TOOLTIP_V_MIN = 0
_TOOLTIP_V_MAX = 150


def _has_tooltip_background(hsv: np.ndarray, bbox) -> bool:
    """True when the pixels surrounding an OCR text bbox look like an EFT
    tooltip background (low-saturation dark grey). Used to drop OCR text
    that's actually painted onto an inventory item icon — e.g. "RatCola"
    on a green soda-can icon next to the hovered item.

    bbox is EasyOCR's 4-corner format: [[x0,y0],[x1,y1],[x2,y2],[x3,y3]].
    Samples 4 thin strips just outside the bbox (skipping the immediate
    1–2 pixel halo where text anti-aliasing bleeds into the background).
    """
    h, w = hsv.shape[:2]
    xs = [int(p[0]) for p in bbox]
    ys = [int(p[1]) for p in bbox]
    x0 = max(0, min(xs))
    x1 = min(w - 1, max(xs))
    y0 = max(0, min(ys))
    y1 = min(h - 1, max(ys))
    PAD = 4
    SKIP = 2
    strips = []
    if y0 - SKIP > 0:
        strips.append(hsv[max(0, y0 - SKIP - PAD):max(0, y0 - SKIP), x0:x1 + 1])
    if y1 + SKIP < h:
        strips.append(hsv[min(h, y1 + SKIP):min(h, y1 + SKIP + PAD), x0:x1 + 1])
    if x0 - SKIP > 0:
        strips.append(hsv[y0:y1 + 1, max(0, x0 - SKIP - PAD):max(0, x0 - SKIP)])
    if x1 + SKIP < w:
        strips.append(hsv[y0:y1 + 1, min(w, x1 + SKIP):min(w, x1 + SKIP + PAD)])
    pixels = [s.reshape(-1, 3) for s in strips if s.size > 0]
    if not pixels:
        # Bbox is flush with the image edge — no surroundings to sample.
        # Keep it conservatively (assume tooltip) so we don't drop edge
        # text that might legitimately be the item name.
        return True
    all_pixels = np.concatenate(pixels)
    median_s = float(np.median(all_pixels[:, 1]))
    median_v = float(np.median(all_pixels[:, 2]))
    return (
        median_s < _TOOLTIP_S_MAX
        and _TOOLTIP_V_MIN <= median_v <= _TOOLTIP_V_MAX
    )


# Trade-screen noise detection. In the Trading menu the capture box often
# catches the price label under the item name ("98,000₽", "₽ 123", masked
# "#####₽") or a trader status line ("The trader cannot buy this item",
# Russian "Пусто"/"Недостаточно..."). Joined with the name they sink the
# fuzzy match, and as retry candidates they can fuzzy-map to the wrong
# item. No single regex covers all the formats, so this is a pattern list
# — any hit marks the fragment as price/status noise.
# 가격 숫자 자리에 OCR 이 흔히 넣는 비슷한 글자(1→i·I·l·|, 2→z·Z, 5→s·S, 9→g, 0→o·O). 첫 자리는 0 이 아니라 o·O 는 뺀다.
_DIGITISH_FIRST = r"[\dzZsSgiIl|]"
_DIGITISH = r"[\dzZsSgiIlOo|]"
_PRICE_STATUS_PATTERNS = [
    re.compile(r"^\d[\d,\.\s]*\s*[₽$€]$"),  # "98,000₽", "123 $"
    re.compile(r"^[₽$€]\s*\d"),  # "₽ 123"
    # 끝 고정($): '#' 으로 시작하는 이름('#FireKlean 총기 윤활유'·'#11SR' 등)을 가격으로 보지 않게 가림 글자만일 때
    re.compile(r"^#+\s*[₽$€]?$"),  # "#####₽" (price masked by EFT)
    # EFT's ₽ glyph very often OCRs as a Latin "P", so a trade price like
    # "₽27 356" comes back as "P27 356" and slips past the currency patterns
    # above. Catch P/₽/$/€ + a multi-digit run (≥4 digits with an internal
    # separator). The ≥4-digit floor keeps real short names like "P226" /
    # "PB" safe, and the per-call guard (drops only when SOME fragments
    # survive) protects a lone price-shaped name anyway.
    # 'P90 5.56' 같은 이름 조각이 맞지 않게 세 자리 묶음이 있거나 숫자 4개 이상이 붙어 있을 때만
    re.compile(r"^[P₽$€]\s?(\d{1,3}([\s,\.]\d{3})+|\d{4,})$"),  # "P27 356", "P12,345"
    # 거래 화면 툴팁 '₽15 736' 이 'P1s 736' 으로 읽히면(5→s) 위 패턴을 빠져나가 이름 뒤에 붙고,
    # 'ADAR 2-15 556x45 카반 P1s 736' 이 글자 수가 비슷한 'ADAR 2-15 5.56x45 카빈 PK-06'(프리셋)으로 퍼지 일치한다.
    # 숫자 자리에 OCR 이 흔히 헷갈리는 s/S/l/I/O/o 가 섞인 가격도 — 단 끝은 세 자리 숫자 묶음이어야 한다(이름 오인 방지).
    # 같은 가격이 'Pis 736'(1→i)으로도 읽힌다. 실제로 나오는 꼴 —
    # 'Pz 210'·'Pzo 137'(2→z·0→o) · 'Psg 605'·'Pig 811'(9→g) · 'Pis 736'·'Pi4 688'·'Pii 045'(1→i) · 'Pso 675' — 첫 자리도 헷갈리는 글자를 받는다.
    re.compile(r"^[P₽$€]\s?" + _DIGITISH_FIRST + _DIGITISH + r"{0,2}[\s,\.]\d{3}([\s,\.]\d{3})*$"),  # "P1s 736", "Pis 736", "Pzo 137"
    re.compile(r"The trader", re.IGNORECASE),  # "The trader cannot buy…"
    re.compile(r"(Пусто|Недостаточ)"),  # Russian trader status copy
    # Korean trader status copy (the reported case: Korean game language).
    # "이 아이템을 구매/판매할 수 없습니다", "거래 불가", "상인이 취급하지 않는".
    re.compile(r"(구매할 수 없|판매할 수 없|거래\s*불가|취급하지\s*않)"),
    # 거래 화면 버튼 안내 "SPACE | 거래하기 | ₽1 141": 조각 'SPACE' 가 PACA 방탄복으로
    # 퍼지 매칭되는 거짓 양성을 막는다. 키 이름·버튼 문구만 단독 조각으로 왔을 때 노이즈로 본다(ru 문구는 미확인이라 안 넣음).
    re.compile(r"^\s*(SPACE|TRADE)\s*$", re.IGNORECASE),
    re.compile(r"^\s*거래하기\s*$"),
]


def is_price_or_status_line(text: str) -> bool:
    """True when an OCR fragment looks like a trade-screen price label or
    trader status line rather than an item name. Content-based on purpose:
    in the trade grid a price can sit on the same row as a name, so bbox
    position alone can't separate them."""
    t = (text or "").strip()
    # 러시아어 'Недостаточно места (X)' 공간 부족 띠가 상인 상태 줄(Недостаточ…)로 지워져 이름까지 사라졌다 — 띠는 남긴다
    if unwrap_nospace_item(t):
        return False
    return any(p.search(t) for p in _PRICE_STATUS_PATTERNS)


# 가격 줄이 이름과 한 조각으로 붙거나('… 카반 P1s 736') 'P1s' · '736' 두 조각으로 갈라지면 조각 필터로는 못 뗀다.
# 이어 붙인 글자 끝의 '₽/P + 1~3자리(헷갈리는 글자 포함) + 세 자리 묶음' 꼬리를 떼어 낸다. 아이템 이름은 이런 꼬리로
# 끝나지 않는다(전체 목록 ko/en/ru 로 확인 — test_catalog.py).
_PRICE_TAIL = re.compile(r"\s+[P₽$€]\s?" + _DIGITISH_FIRST + _DIGITISH + r"{0,2}(?:[\s,\.]\d{3})+\s*$")


def strip_price_tail(text: str) -> str:
    """'<이름> P1s 736' → '<이름>'. 떼고 남는 게 없으면 원문 그대로."""
    t = (text or "").strip()
    cut = _PRICE_TAIL.sub("", t).strip()
    return cut or t


# Inventory-full pickup tooltip. When your bag is full and you look at a
# ground/container item, EFT shows a centered "<no-space> (ItemName)" label
# instead of the normal name tooltip — reported KO case: "공간 부족 (프로피탈)".
# The item name is wrapped in parens after a status prefix, so the raw OCR
# fuzzy-fails. We strip the prefix + brackets to recover the name. Unlike the
# price/status filter above (which DROPS noise fragments), here the name lives
# INSIDE the noise, so dropping would leave nothing — we EXTRACT instead.
#
# Gated on a known no-space prefix so it can't fire on legitimate parenthesized
# catalog names (e.g. ammo packs "... ammo pack (50 pcs)"), which have no such
# prefix. The caller further guards by only using the result if it resolves to
# a real item. KO is confirmed from a user screenshot; EN/RU cover BSG's
# standard localizations (best-effort — refine if a client uses other copy).
# 러시아어 띠는 대문자라 ru+en OCR 이 생김새가 같은 라틴 글자로 읽는 일이 잦다("HET MECTA") → 앞머리만 키릴로 접어 다시 본다.
# 앞이 잘려 'МЕСТА (X)'만 읽힌 경우도 괄호가 바로 따라올 때만 받는다. 한국어는 '공간 없음' 표기도 받는다(게임 문구가 바뀌어도 걸리게).
# (중국어 앞머리는 앱 OCR 이 중국어를 못 읽어 넣지 않음)
_LAT_TO_CYR_PREFIX = str.maketrans({
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х", "y": "у",
})
_NOSPACE_PREFIX = re.compile(
    r"^\s*(?:"
    r"공간\s*[이가]?\s*(?:부족|없음)"  # KO (confirmed): "공간 부족" / "공간이 부족" (+ "공간 없음")
    r"|not\s*enough\s*(?:free\s*)?space|no\s*(?:free\s*)?space|insufficient\s*space|no\s*room"  # EN
    r"|недостаточно\s*(?:свободного\s*)?места|нет\s*места|не\s*хватает\s*места|места(?=\s*[(\[（{<])"  # RU
    r")\s*",
    re.IGNORECASE,
)


def unwrap_nospace_item(text: str) -> str | None:
    """If `text` is the inventory-full pickup tooltip '<no-space> (ItemName)',
    return the ItemName, else None. Tolerant of OCR dropping/mangling the
    brackets around the name."""
    t = (text or "").strip()
    if not t:
        return None
    m = _NOSPACE_PREFIX.match(t)
    if not m:
        m = _NOSPACE_PREFIX.match(t.translate(_LAT_TO_CYR_PREFIX))  # 길이가 같아 m.end() 를 원문에 그대로 쓴다
    if not m:
        return None
    inner = t[m.end():].strip().strip("()[]{}<>（）ㅁ|/\\ ").strip()
    return inner or None


def recognize_text_fragments(
    image: np.ndarray,
    langs: tuple[str, ...] = ("ko", "en"),
    skip_bg_filter: bool = False,
    mag_ratio: float = 1.5,
) -> list[str]:
    """Return OCR text fragments, filtered to keep only text that sits on
    an EFT tooltip background. Drops text painted onto neighboring
    inventory item icons (RatCola, etc.) that polluted the joined OCR
    string and was causing false-positive matches.

    EasyOCR returns fragments in detection order (top-to-bottom, left-to-
    right), which matches EFT tooltip layout (item name at the top).
    Falls back to unfiltered fragments when the filter rejects everything
    so we never break tooltips with unusual backgrounds (e.g. raid menus,
    different game UI themes).

    skip_bg_filter: set True for GROUND-loot captures. The tooltip-background
    heuristic is tuned for the inventory tooltip's dark-grey panel; ground
    item labels are light text painted directly on the game world (grass,
    concrete, sky), so the filter would reject the real label as "not a
    tooltip". For ground we keep every non-empty fragment and let the
    length-based candidate scoring downstream pick the item name."""
    reader = _get_reader(langs)
    gray = _to_gray(image)
    # detail=1 returns (bbox, text, confidence) so we can sample the
    # surrounding pixels per text region. paragraph=False keeps each
    # detection separate so we can filter individually.
    # mag_ratio=1.5: game tooltip text is small (~12-16px); upscaling the
    # detector input reads it more accurately (synthetic bench: 75→78/80
    # names read correctly, +23ms on a tooltip-sized box — see bench_ocr.py).
    # 4K 화면(글자가 이미 1440p 의 1.5배)은 호출부가 1.0 을 넘긴다 — 그 크기 글자는 1.0 이어도
    # 정확도가 같고(98.7% vs 98.0%) OCR 이 빠르다(965→552ms). 1440p 크기 글자엔 1.0 이 손해(99.3→97.3%)라 기본값은 그대로 1.5.
    results = reader.readtext(gray, detail=1, paragraph=False, mag_ratio=mag_ratio)
    if not results:
        return []
    # Ground loot: no tooltip background to test against — keep all text.
    if skip_bg_filter:
        return [t.strip() for _bbox, t, _conf in results if (t or "").strip()]
    # Convert to HSV once for background sampling. mss captures BGRA; cv2
    # has no direct BGRA→HSV so we bridge through BGR first.
    hsv = None
    if image.ndim == 3:
        if image.shape[-1] == 4:
            bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        else:
            bgr = image
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    kept: list[str] = []
    rejected: list[str] = []
    for bbox, text, _conf in results:
        text = (text or "").strip()
        if not text:
            continue
        if hsv is not None and not _has_tooltip_background(hsv, bbox):
            rejected.append(text)
        else:
            kept.append(text)
    if rejected:
        print(f"[ocr] dropped non-tooltip fragments: {rejected!r}")
    if not kept and rejected:
        # Filter ate everything — fall back to unfiltered. Better to OCR
        # against possible noise than to return zero fragments.
        # ASCII-only log text: this line once crashed the whole request with
        # UnicodeEncodeError on a cp949 console (em-dash isn't cp949).
        print("[ocr] filter rejected all fragments - falling back unfiltered")
        return rejected
    return kept


def recognize_text(image: np.ndarray, langs: tuple[str, ...] = ("ko", "en")) -> str:
    return " ".join(recognize_text_fragments(image, langs)).strip()
