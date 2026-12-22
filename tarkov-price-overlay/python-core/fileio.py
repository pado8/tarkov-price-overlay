"""작은 설정·사본 파일 쓰기.

path.write_text 로 바로 쓰면, 쓰는 도중 앱이 꺼지거나 PC 가 꺼질 때 반쯤 잘린 파일이 남는다 — 읽기는 다 기본값으로
돌아가므로 앱은 켜지지만 그 설정(은신처 단계·모드·진영·프로모·지도 폴더 등)이 말없이 사라진다.
같은 폴더 임시 파일에 다 쓴 뒤 os.replace 로 바꿔 끼운다(같은 볼륨이면 원자적). 윈도우에서 백신·색인기가 대상 파일을 잠깐
잡고 있으면 os.replace 가 PermissionError 를 내므로 짧게 몇 번 다시 한다.
읽기 쪽(사용자 폴더 설정)은 encoding="utf-8-sig" — 메모장으로 고쳐 BOM 이 붙은 설정도 읽힌다."""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path


def atomic_write_bytes(path, data: bytes) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for i in range(5):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                if i == 4:
                    raise
                time.sleep(0.05 * (i + 1))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_text(path, text: str, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))
