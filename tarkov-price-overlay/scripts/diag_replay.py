"""조회 규칙 회귀 측정 — 이 PC 진단 기록(실제 게임 화면 OCR)을 지금 코드로 다시 돌려 기록 당시 매칭과 비교한다(12-18 주말 점검).

진단 기록은 개발 PC 에만 있다(%LOCALAPPDATA%\\TarkovPriceOverlay\\diag\\log.jsonl — diag_capture.on 을 켠 동안 쌓임).
저장소에는 자료를 넣지 않고 이 스크립트만 둔다. 네트워크는 막고 디스크 스냅샷(카탈로그)만 쓴다.

  python-core/.venv/Scripts/python.exe scripts/diag_replay.py [--lang ko] [--json 출력.json] [--show 40]

결과: 고유 글자 수 · 같음 · 둘 다 못 찾음 · 잃음(기록 땐 찾았는데 지금 못 찾음) · 새로 찾음 · 바뀜.
'잃음'·'바뀜'은 맞고 틀림을 스스로 모른다 — 줄마다 진단 그림(file)을 열어 확인할 것. 기록 당시 매칭이 틀렸던 것도 많다
(12-18: '6L2D' → 6L23 이었는데 그림은 6L20).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python-core"))

import requests  # noqa: E402


def _blocked(*_a, **_k):
    raise RuntimeError("network blocked (diag_replay)")


requests.get = requests.post = _blocked
import tarkov_api as T  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--mode", default="regular")
    ap.add_argument("--json", default="")
    ap.add_argument("--show", type=int, default=30)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    log = Path(os.environ.get("LOCALAPPDATA", "")) / "TarkovPriceOverlay" / "diag" / "log.jsonl"
    if not log.exists():
        print(f"진단 기록 없음: {log}")
        return 1
    with contextlib.redirect_stdout(io.StringIO()):
        T.load_snapshots()
    if not T.has_price_cache(a.lang, a.mode):
        print(f"카탈로그 스냅샷 없음({a.lang}/{a.mode}) — 앱을 한 번 켜서 받아 둘 것")
        return 1
    seen: dict[str, list] = {}
    for line in log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        x = json.loads(line)
        t = (x.get("text") or "").strip()
        if not t or x.get("lang") not in (a.lang, None) or T._is_junk_ocr(t):
            continue
        r = seen.setdefault(t, [x.get("matched"), 0, x.get("file")])
        r[1] += 1
    res: dict = {"same": 0, "none_both": 0, "lost": [], "gained": [], "changed": []}
    for t, (old, n, f) in seen.items():
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                r = T._cache_lookup(t, a.lang, a.mode, None)
            except Exception:  # noqa: BLE001
                r = None
        new = (r or {}).get("name")
        if old == new:
            res["none_both" if old is None else "same"] += 1
        elif old and not new:
            res["lost"].append([n, t, old, f])
        elif new and not old:
            res["gained"].append([n, t, new, (r or {}).get("match_kind"), f])
        else:
            res["changed"].append([n, t, old, new, (r or {}).get("match_kind"), f])
    for k in ("lost", "gained", "changed"):
        res[k].sort(key=lambda z: -z[0])
    print(f"고유 글자 {len(seen)} · 같음 {res['same']} · 둘 다 못 찾음 {res['none_both']} · 잃음 {len(res['lost'])} · "
          f"새로 찾음 {len(res['gained'])} · 바뀜 {len(res['changed'])}")
    for k, label in (("lost", "잃음"), ("changed", "바뀜"), ("gained", "새로 찾음")):
        if res[k]:
            print(f"\n== {label} (횟수 · 읽은 글자 · 기록 → 지금 · 그림) ==")
            for z in res[k][: a.show]:
                print("  ", z)
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
