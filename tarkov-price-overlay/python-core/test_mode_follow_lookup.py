# 조회가 게임 로그 모드에 맞춰 모드를 바꾸는지(main._follow_live_mode) — 네트워크 없이.
#   python test_mode_follow_lookup.py
import main as M

fails = 0


def eq(name, got, want):
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(("OK  " if ok else "FAIL"), name, "" if ok else f"→ {got!r} (원했던 값 {want!r})")


def run(setting, live, has_list, age):
    warmed = []
    M._live_game_mode = lambda: live
    M.has_price_cache = lambda lang, mode: has_list
    M._market_age = lambda lang, mode: age
    import tarkov_api

    tarkov_api.mark_active = lambda lang, mode, announced=False: warmed.append((lang, mode))
    req = M.CaptureRequest(x=0, y=0, width=1, height=1, lang="ko", game_mode=setting, follow_live_mode=True)
    prev = M._follow_live_mode(req)
    return prev, req.game_mode, warmed


eq("PVP 설정 · PVE 게임 → PVE 로 조회", run("regular", "pve", False, None), ("regular", "pve", []))
eq("게임 모드 모름 → 그대로", run("regular", None, True, 0), (None, "regular", []))
eq("같은 모드 → 그대로", run("pve", "pve", True, 0), (None, "pve", []))
M._season_warm_at.clear()
eq("시즌 게임 · 목록 없음 → 그대로, 목록 받기 한 번", run("regular", "pvp-season", False, None), (None, "regular", [("ko", "pvp-season")]))
eq("한 시간 안에는 다시 받지 않음", run("regular", "pvp-season", False, None), (None, "regular", []))
eq("시즌 게임 · 시장 멈춤 → 그대로", run("regular", "pvp-season", True, 60 * 3600), (None, "regular", []))
eq("시즌 게임 · 시장 살아 있음 → 시즌으로 조회", run("regular", "pvp-season", True, 600), ("regular", "pvp-season", []))
eq("요청 기본값은 끔", M.CaptureRequest(x=0, y=0, width=1, height=1).follow_live_mode, False)
eq("응답 기본값은 없음", M.LookupResponse(raw_text="", item_name=None, flea_price=None, trader_price=None).mode_followed_from, None)
print("전부 통과" if not fails else f"실패 {fails}")
raise SystemExit(1 if fails else 0)
