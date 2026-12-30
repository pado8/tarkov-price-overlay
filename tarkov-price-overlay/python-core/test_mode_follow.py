# 시세 모드를 게임 로그 모드에 맞출지 판정.
#   python test_mode_follow.py
import mode_follow as M

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


H = 3600
eq("로그 모드를 모르면 그대로", M.pick("regular", None, has_list=True, market_age=0), (None, False))
eq("설정과 같으면 그대로", M.pick("pve", "pve", has_list=True, market_age=0), (None, False))
eq("모르는 이름표는 그대로", M.pick("regular", "arena", has_list=True, market_age=0), (None, False))
eq("PVP 설정 · PVE 게임 → PVE", M.pick("regular", "pve", has_list=False, market_age=None), ("pve", False))
eq("시즌 설정 · PVP 게임 → PVP", M.pick("pvp-season", "regular", has_list=False, market_age=None), ("regular", False))
eq("시즌 게임 · 목록 없음 → 그대로 두고 목록만 받아 둠", M.pick("regular", "pvp-season", has_list=False, market_age=None), (None, True))
eq("시즌 게임 · 시장 나이 모름 → 그대로", M.pick("regular", "pvp-season", has_list=True, market_age=None), (None, False))
eq("시즌 게임 · 시장 멈춤(48시간) → 그대로", M.pick("regular", "pvp-season", has_list=True, market_age=48 * H), (None, False))
eq("시즌 게임 · 시장 살아 있음(47시간 59분) → 시즌", M.pick("regular", "pvp-season", has_list=True, market_age=48 * H - 60), ("pvp-season", False))
eq("시즌 게임 · 방금 갱신 → 시즌", M.pick("pve", "pvp-season", has_list=True, market_age=0), ("pvp-season", False))
print("전부 통과" if not fails else f"실패 {fails}")
raise SystemExit(1 if fails else 0)
