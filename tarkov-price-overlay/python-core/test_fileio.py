"""12-19 주말 점검 app-077 — 원자적 쓰기·BOM 읽기 시험. 실행: .venv/Scripts/python.exe -X utf8 test_fileio.py"""
import json
import tempfile
from pathlib import Path

import fileio

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n     got  {got!r}\n     want {want!r}"))


d = Path(tempfile.mkdtemp())
p = d / "sub" / "app_mode.json"
fileio.atomic_write_text(p, json.dumps({"mode": "pve"}))
eq("없는 폴더도 만들어 씀", json.loads(p.read_text(encoding="utf-8")), {"mode": "pve"})
fileio.atomic_write_text(p, json.dumps({"mode": "regular"}))
eq("덮어쓰기", json.loads(p.read_text(encoding="utf-8")), {"mode": "regular"})
eq("임시 파일이 남지 않음", sorted(x.name for x in p.parent.iterdir()), ["app_mode.json"])


class Boom:
    def __len__(self):
        raise RuntimeError("쓰다 실패")


try:
    fileio.atomic_write_bytes(p, Boom())  # type: ignore[arg-type]
except Exception:
    pass
eq("쓰다 실패해도 원래 파일 그대로", json.loads(p.read_text(encoding="utf-8")), {"mode": "regular"})
eq("실패한 임시 파일도 지움", sorted(x.name for x in p.parent.iterdir()), ["app_mode.json"])

b = d / "bom.json"
b.write_bytes(b"\xef\xbb\xbf" + json.dumps({"on": False}).encode())
try:
    json.loads(b.read_text(encoding="utf-8")); plain = "읽힘"
except json.JSONDecodeError:
    plain = "실패"
eq("BOM 붙은 설정: utf-8 로는 실패(예전) · utf-8-sig 로는 읽힘", (plain, json.loads(b.read_text(encoding="utf-8-sig"))), ("실패", {"on": False}))

print("\n" + ("전부 통과" if not fails else f"실패 {fails}"))
raise SystemExit(1 if fails else 0)
