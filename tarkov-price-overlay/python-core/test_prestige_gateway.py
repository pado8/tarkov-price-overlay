# 11-30 피드백 #66 '프레스티지 했는데 그 전 퀘스트가 지도에 남는다' — 번호 붙은 게이트웨이(gw-pve-02)로 간 프레스티지 확정도 잡는지
#   python test_prestige_gateway.py
# 가짜 게임 로그 폴더(임시)를 만들어 QuestTracker 가 처음부터 읽게 한다. 상태 파일도 임시 폴더 — 사용자 기록은 안 건드린다.
import json
import tempfile
import time
from pathlib import Path

import quest_tracker as Q

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


eq("번호 붙은 PVE 게이트웨이", Q._classify_mode_word("pve-02"), "pve")
eq("번호 붙은 PVP 게이트웨이", Q._classify_mode_word("pvp-01"), "pvp")
eq("번호 없는 이름표는 그대로", (Q._classify_mode_word("Pve"), Q._classify_mode_word("PvpSeason")), ("pve", "season"))
eq("시즌 게이트웨이 번호", Q._classify_mode_word("pvp-season-2"), "season")
eq("옛 prod 서버는 여전히 모름", Q._classify_mode_word("prod-04"), "unknown")


def stamp(ts):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) + ".000"


def run(gateway):
    root = Path(tempfile.mkdtemp(prefix="prest_"))
    Q._state_dir = lambda: root / "state"
    (root / "state").mkdir()
    base = int(time.time()) - 3 * 86400
    name = "log_" + time.strftime("%Y.%m.%d_%H-%M-%S", time.localtime(base)) + "_1.3.5.1.48982"
    folder = root / "Logs" / name
    folder.mkdir(parents=True)
    (folder / f"{name[4:]} application_000.log").write_text(f"{stamp(base + 5)}|1.3.5.1|Info|application|Session mode: Pve\n", encoding="utf-8")
    pres = base + 3600
    (folder / f"{name[4:]} backend_000.log").write_text(
        f"{stamp(pres)}|1.3.5.1|Info|backend|<--- Response HTTPS, id [9]: URL: https://{gateway}.escapefromtarkov.com/client/prestige/obtain, DownloadSeconds: 0.6\n",
        encoding="utf-8")
    ev = lambda q, t, dt: json.dumps({"type": "new_message", "message": {"type": t, "templateId": f"{q} name", "dt": dt}})
    (folder / f"{name[4:]} push-notifications_000.log").write_text(
        "\n".join([ev("old_active", 10, base + 60), ev("old_done", 12, base + 120), ev("new_active", 10, pres + 600)]) + "\n",
        encoding="utf-8")
    t = Q.QuestTracker()
    t._install_path = str(root)
    t._enabled = True
    for _ in range(4):
        if not t.scan_once():
            break
    st = t.all_status("pve")
    return {q for q, s in st.items() if s == "started"}, t._prestige.get("pve", 0) > 0


for gw in ("gw-pve", "gw-pve-02"):
    active, detected = run(gw)
    eq(f"{gw}: 프레스티지 감지", detected, True)
    eq(f"{gw}: 프레스티지 전 퀘스트는 진행 중에서 빠짐", active, {"new_active"})

print(f"\n{'전부 통과' if not fails else str(fails) + '건 실패'}")
raise SystemExit(1 if fails else 0)
