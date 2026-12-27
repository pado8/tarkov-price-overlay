"""스토리(메인 퀘스트) 진행 추정 — 게임 출력 로그의 경고 줄로.

게임은 스토리 단계를 알림 로그에 남기지 않는다. 대신 출력 로그(output_*.log)에 퀘스트 조건을 평가할 때마다
    <b>Quest.</b> Can't find condition for target <하위 퀘스트 id> quest id: <챕터 퀘스트 id>
가 찍힌다 — 챕터 퀘스트가 완료 조건으로 참조하는 하위 퀘스트 중 **아직 프로필에 없는 것** 전부. 로그에서 확인한 성질:
  · 챕터가 경고에 나오기 시작한 때 = 그 챕터를 시작한 때
  · 한 묶음에 적힌 그 챕터의 대상 = 그 시점에 아직 안 받은 하위 퀘스트 전체(그 챕터를 언급하는 묶음은 완전하다;
    1~4개짜리 작은 묶음은 다른 상인 퀘스트의 조건 평가)
  · 묶음은 프로필을 읽을 때(접속·레이드 끝)마다 찍힌다 → 레이드 직후 바뀐 것이 바로 보인다
  · 전에 있다가 사라진 것 = 그 뒤에 받은 것(진행 중이거나 완료 — 둘은 구분 못 함)
함정: 와이프·프레스티지·게임 패치(1.2.5→1.3.0) 뒤엔 하위 구성이 달라져 옛 세션과 비교하면 틀린다 → 같은 게임 버전(폴더 이름의 버전)
세션끼리만 비교하고, 받았다고 본 것이 다시 '안 받음'으로 나타나면(리셋) 그 챕터 기록을 비운다.

읽기만 한다. 폴더마다 한 번 훑어 묶음을 캐시(파일 크기 바뀐 최신 폴더만 다시).
"""
from __future__ import annotations

import json
from fileio import atomic_write_text  # 원자적 쓰기
import logging
import re
import time
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("story_progress")

_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\.\d+\|.*Can't find condition for target ([0-9a-f]{24}) quest id: ([0-9a-f]{24})")
_CACHE_V = 2  # 묶는 기준(앞 줄과 1초 안)이 바뀌면 올린다
_FOLDER = re.compile(r"^log_(\d{4})\.(\d{2})\.(\d{2})_(\d{1,2})-(\d{1,2})-(\d{1,2})_(\S+)")


def _sec(ts: str) -> float:
    try:
        return time.mktime(time.strptime(ts, "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return 0.0


def parse_output_log(text: str) -> list[tuple[str, dict[str, set[str]]]]:
    """로그 본문 → [(묶음 시각, {챕터 id: {하위 id…}})…]. 조건 평가 한 번에 찍힌 줄이 한 묶음 — 앞 경고 줄과 1초 안이면 같은 묶음.
    한 번의 평가가 초 경계에 걸쳐 둘로 갈라질 수 있다(26개 + 다음 초 6개).
    같은 초만 묶으면 앞 조각을 '그새 받음', 뒤 조각을 '다시 안 받음(리셋)'으로 읽어 그 챕터 진행 기록이 지워진다."""
    blocks: list[tuple[str, dict[str, set[str]]]] = []
    last = -10.0
    for line in text.splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        ts, target, chapter = m.group(1), m.group(2), m.group(3)
        sec = _sec(ts)
        if not blocks or sec - last > 1.0:
            blocks.append((ts, {}))
        last = sec
        blocks[-1][1].setdefault(chapter, set()).add(target)
    return blocks


def folder_meta(name: str) -> tuple[str, str]:
    """log_2026.11.03_1-39-48_1.3.0.0.48484 → ('2026-11-03 01:39:48', '1.3.0.0.48484'). 모르는 이름은 (이름, '')."""
    m = _FOLDER.match(name)
    if not m:
        return name, ""
    y, mo, d, h, mi, s, ver = m.groups()
    return f"{y}-{mo}-{d} {int(h):02d}:{int(mi):02d}:{int(s):02d}", ver


class StoryProgress:
    """폴더별 묶음 목록을 캐시해 두고 챕터별 진행을 낸다."""

    def __init__(self, cache_path: Optional[Path] = None) -> None:
        self._cache_path = cache_path
        self._folders: dict[str, dict] = {}  # 폴더 이름 → {"size": int, "blocks": [[ts, {챕터: [하위…]}]…]}
        self._load()

    def _load(self) -> None:
        if not self._cache_path or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8-sig"))
            # 묶는 방식이 바뀐 판의 캐시는 버리고 다시 읽는다(크기가 같은 옛 폴더도 새 방식으로)
            self._folders = (data.get("folders") or {}) if data.get("v") == _CACHE_V else {}
        except Exception as e:  # noqa: BLE001
            log.warning(f"[story] 캐시 읽기 실패: {e}")
            self._folders = {}

    def _save(self) -> None:
        if not self._cache_path:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self._cache_path, json.dumps({"v": _CACHE_V, "folders": self._folders}, ensure_ascii=False))
        except Exception as e:  # noqa: BLE001
            log.warning(f"[story] 캐시 저장 실패: {e}")

    def scan(self, folders: list[Path]) -> None:
        """로그 폴더들을 훑어 캐시를 채운다. 파일 크기가 그대로면 다시 안 읽고, 늘었으면 늘어난 부분만 이어 읽는다.
        게임을 하는 동안 출력 로그는 계속 자라고 수백 MB 까지 간다 — 매번 처음부터 읽으면 지도가 1초마다 몇 초씩 멈춘다."""
        changed = False
        for fo in folders:
            files = sorted(fo.glob("*output_*.log"))
            if not files:
                continue
            sizes = {f.name: f.stat().st_size for f in files}
            size = sum(sizes.values())
            cur = self._folders.get(fo.name)
            if cur and cur.get("size") == size:
                continue
            offs = (cur or {}).get("files")
            # 이어 읽을 수 있는 경우: 지난번에 읽은 자리를 알고, 그 뒤로 파일이 줄거나 사라지지 않았다
            grow = bool(cur) and isinstance(offs, dict) and all(sizes.get(n, -1) >= o for n, o in offs.items())
            blocks: list = cur["blocks"] if grow else []
            offs = dict(offs) if grow else {}
            last = float(cur.get("last") or -10.0) if grow else -10.0
            n0 = len(blocks)
            for f in files:
                try:
                    with open(f, "rb") as fh:
                        fh.seek(offs.get(f.name, 0))
                        data = fh.read()
                    end = data.rfind(b"\n") + 1  # 쓰는 중인 마지막 줄은 다음에 읽는다
                    if end < len(data) and _LINE.match(data[end:].decode("utf-8", errors="replace")):
                        end = len(data)  # 줄바꿈 없이 끝났어도 다 쓰인 줄이면 읽는다
                    if end <= 0:
                        continue
                    offs[f.name] = offs.get(f.name, 0) + end
                    if b"Can't find condition for target" not in data[:end]:
                        continue
                    for ts, sets in parse_output_log(data[:end].decode("utf-8", errors="replace")):
                        sec = _sec(ts)
                        if blocks and sec - last <= 1.0:  # 지난번에 읽다 끊긴 묶음의 나머지
                            for k, v in sets.items():
                                blocks[-1][1][k] = sorted(set(blocks[-1][1].get(k) or []) | v)
                        else:
                            blocks.append([ts, {k: sorted(v) for k, v in sets.items()}])
                        last = sec
                except Exception as e:  # noqa: BLE001
                    log.warning(f"[story] 로그 읽기 실패 {f.name}: {e}")
            self._folders[fo.name] = {"size": size, "blocks": blocks, "files": offs, "last": last}
            changed = changed or not grow or len(blocks) != n0
        if changed:
            self._save()

    def progress(self, chapter_ids: dict[str, str], keep: Optional[Callable[[str, str], bool]] = None) -> dict[str, dict]:
        """chapter_ids = {챕터 퀘스트 id: 챕터 slug} → {slug: {"all": [...], "missing": [...], "entered": [{"id", "at"}…](받은 순), "since": 시작 시각}}.
        모든 세션을 묶음 순서대로 본다(게임 버전이 바뀐 뒤 구성이 달라진 챕터만 다시 셈 — 아래). 경고가 한 번도 없는 챕터(시작 안 함)는 빼놓는다."""
        metas = {n: folder_meta(n) for n in self._folders}
        # keep(폴더 이름, 묶음 시각) = 이 묶음을 셀지 — 게임 모드마다 진행이 따로라 다른 모드로 한 세션의 묶음은 뺀다
        blocks_of = {n: [b for b in self._folders[n].get("blocks", []) if keep is None or keep(n, b[0])] for n in self._folders}
        names = sorted(self._folders, key=lambda n: metas[n][0])
        if not names:
            return {}
        want = set(chapter_ids)
        ever: dict[str, set[str]] = {}
        entered_at: dict[str, dict[str, str]] = {}
        since: dict[str, str] = {}
        prev: dict[str, set[str]] = {}
        # 게임 버전이 바뀌어도 이어서 본다 — 가장 새 버전 세션만 보면 패치 전에 받은 하위 퀘스트가 사라진다.
        # 대신 버전이 바뀐 뒤 그 챕터의
        # 첫 묶음에 전에 없던 하위가 나오면(패치로 구성이 달라졌거나 받은 것이 되살아남) 그 챕터만 처음부터 다시 센다.
        ver_changed: set[str] = set()
        cur_ver = None
        # 경고가 한 번이라도 있는 가장 새 게임 버전 세션에 나온 챕터만 낸다(와이프 전처럼 오래전에만 나오고 끊긴 챕터는 끝냈거나
        # 지난 기록이다 — 이어서 세면 그런 챕터가 '진행 중'으로 되살아난다). '경고가 있는' 버전으로 보는 것은
        # 패치 뒤 첫 접속은 경고가 1분 반쯤 뒤에 찍혀 그 사이 추정이 통째로 비기 때문
        latest_ver = next((metas[n][1] for n in reversed(names)
                           if any(ch in want for _ts, sets in blocks_of[n] for ch in sets)), metas[names[-1]][1])
        seen_latest: set[str] = set()
        last_seen: dict[str, str] = {}  # 챕터가 마지막으로 경고에 나온 묶음 시각
        block_ts: list[str] = []  # 챕터 경고가 하나라도 든 묶음 시각(시간순)
        for n in names:
            if metas[n][1] != cur_ver:
                if cur_ver is not None:
                    ver_changed = set(prev)
                cur_ver = metas[n][1]
            for ts, sets in blocks_of[n]:
                if any(ch in want for ch in sets):
                    block_ts.append(ts)
                for ch, lst in sets.items():
                    if ch not in want:
                        continue
                    s = set(lst)
                    last_seen[ch] = ts
                    if cur_ver == latest_ver:
                        seen_latest.add(ch)
                    if ch in ver_changed:
                        ver_changed.discard(ch)
                        if s - prev[ch]:
                            entered_at[ch] = {}
                            ever[ch] = set()
                            since[ch] = ts
                            del prev[ch]
                    if ch in prev:
                        if (s - prev[ch]) & set(entered_at.get(ch, {})):
                            # 받았다고 본 것이 다시 '안 받음'으로 → 리셋(와이프·프레스티지). 그 챕터 기록을 비운다
                            entered_at[ch] = {}
                            ever[ch] = set()
                            since[ch] = ts
                        for gone in sorted(prev[ch] - s):
                            entered_at.setdefault(ch, {}).setdefault(gone, ts)
                    else:
                        since.setdefault(ch, ts)
                    ever.setdefault(ch, set()).update(s)
                    prev[ch] = s
        out: dict[str, dict] = {}
        for qid, slug in chapter_ids.items():
            if qid not in ever:
                continue
            missing = set(prev.get(qid, set()))
            all_received = False
            if qid not in seen_latest:
                # 하위를 다 받으면 그 챕터는 더 경고에 안 나온다(안 받은 게 없으니). 그래서 '남은 것이
                # 1개 이하로 줄고 나서 끊겼고, 그 뒤에도 다른 챕터 경고는 계속 찍힘' = 마지막 하위까지 받음 → 진행 중으로 낸다.
                # 남은 게 많은 채 끊긴 챕터는 지난 기록이라 그대로 뺀다.
                # 한계: 마지막 하위까지 끝내 챕터를 완료했는지는 로그로 알 수 없어 완료 뒤에도 진행 중으로 남는다.
                after = next((t for t in block_ts if t > last_seen.get(qid, "")), None)
                if len(missing) > 1 or after is None:
                    continue
                inferred = set(missing) - set(entered_at.get(qid, {}))
                for i in sorted(missing):
                    entered_at.setdefault(qid, {}).setdefault(i, after)
                missing = set()
                all_received = True
            else:
                inferred = set()
            ent = [{"id": i, "at": t, **({"inferred": True} if i in inferred else {})}
                   for i, t in sorted(entered_at.get(qid, {}).items(), key=lambda x: (x[1], x[0]))]
            out[slug] = {"all": sorted(ever[qid]), "missing": sorted(missing), "entered": ent, "since": since.get(qid),
                         "all_received": all_received}
        return out


_svc: Optional[StoryProgress] = None


def get_progress(folders: list[Path], chapter_ids: dict[str, str], cache_path: Optional[Path] = None,
                 keep: Optional[Callable[[str, str], bool]] = None) -> dict[str, dict]:
    """편의 함수 — 한 프로세스에 하나. 호출마다 폴더를 다시 보되 크기가 같으면 안 읽는다."""
    global _svc
    if _svc is None:
        _svc = StoryProgress(cache_path)
    _svc.scan(folders)
    return _svc.progress(chapter_ids, keep)


def stale_chapters(progress: dict[str, dict], has_marks: set[str]) -> set[str]:
    """지도 자동이 '가장 최근에 받은 하위'의 목표 자료가 없어 그 앞 단계 목표로 내려간 챕터들.
    최근 하위가 목표 자료에 없으면 앞 단계 목표가 나온다 —
    지금 단계가 아닐 수 있으니 화면이 흐리게·'이전 단계일 수 있음'으로 낸다."""
    # 같은 시각에 함께 받은 단계(목표 있는 단계 + 대화·건네주기 단계)는 순서를 모르니 내려간 것으로 보지 않는다.
    # '다 받음'으로 추정해 넣은 마지막 하위(inferred)는 받은 시각을 모르니 근거로 쓰지 않는다.
    # 마지막 하위까지 다 받은 챕터(all_received)는 빼놓는다 — 목표 있는 단계 뒤에 목표 없는 마무리 단계(대화·건네주기)를 받아도
    # 화면 목표는 목표 있는 단계와 맞기 때문이다. 스토리 자료엔 챕터별 하위 목록이 없어
    # '원래 목표가 없는 단계'와 '자료가 빠진 단계'를 구별할 수 없다 — 어림 규칙.
    out: set[str] = set()
    for slug, p in progress.items():
        if p.get("all_received"):
            continue
        ent = [e for e in p.get("entered") or [] if not e.get("inferred")]
        marked = [e["at"] for e in ent if e["id"] in has_marks]
        if not marked:
            continue
        last = max(marked)
        # 목표 없는 단계 둘 이상이 목표 있는 단계와 한꺼번에 '받음'이 되면(레이드 안에서 그 단계를 끝내고 다음 단계들을 이어 받은 뒤
        # 레이드가 끝나고서야 로그에 한 묶음으로 찍힌다) 목표 있는 단계는 이미 끝났을 수 있다 → 지우지 않고 흐리게.
        # 챕터를 막 시작해 첫 단계들을 한꺼번에 받은 묶음은 해당 없음(그 앞에 받은 단계가 있을 때만).
        bulk = any(e["at"] < last for e in ent) and sum(1 for e in ent if e["at"] == last and e["id"] not in has_marks) >= 2
        if bulk or any(e["at"] > last and e["id"] not in has_marks for e in ent):
            out.add(slug)
    return out


def pick_auto(progress: dict[str, dict], recent: int = 1, has_marks: Optional[set[str]] = None,
              chapter_marks: Optional[dict[str, set[str]]] = None) -> dict[str, list[str]]:
    """'자동' 모드가 지도에 낼 (챕터 slug → 하위 퀘스트 id 목록). 시작했고(경고 있음) 아직 안 받은 것이 남은 챕터와 마지막 하위까지 받은
    챕터(all_received)만(진행 중), 받은 것 중 최근 recent 개 — 완료/진행 중을 구분 못 하므로 최근 것이 진행 중일 가능성이 가장 높다.
    2개를 내면 끝낸 앞 단계가 지금 단계와 같이 나올 수 있어 기본 1개.
    has_marks 를 주면 지도 목표가 있는 하위 퀘스트만 센다(대화·건네주기 단계는 지도에 낼 게 없어 건너뛴다).
    받은 것이 없는 챕터(방금 시작)는 빈 목록으로 넣어 '시작함'은 알린다.
    chapter_marks(챕터 slug → 지도 목표가 있는 하위 id 들)를 주면, 받은 것 중 지도에 낼 것이 없는 챕터는 '경고에 한 번도
    안 나온' 하위를 낸다 — 챕터가 로그에 처음 나올 때 이미 받은 첫 단계라 '안 받음 → 받음'으로 잡히지 않는 것."""
    out: dict[str, list[str]] = {}
    for slug, p in progress.items():
        if not p["missing"] and not p.get("all_received"):
            continue
        ids = [e["id"] for e in p["entered"]]
        if has_marks is not None:
            ids = [i for i in ids if i in has_marks]
        if not ids and chapter_marks:
            out[slug] = sorted(set(chapter_marks.get(slug) or ()) - set(p.get("all") or ()) - {e["id"] for e in p["entered"]})
            continue
        out[slug] = ids[-recent:]
    return out
