"""시세 모드를 지금 하는 게임 모드(게임 로그)에 맞출지 정한다 — 네트워크·파일 없이 값만 보고 판정."""

# 시즌 시장이 이만큼 갱신되지 않았으면 닫혔거나 멈춘 것으로 본다(카드의 시즌 멈춤 안내와 같은 기준)
SEASON_MAX_MARKET_AGE_SEC = 48 * 3600
MODES = ("regular", "pve", "pvp-season")


def pick(setting: str, live: str | None, *, has_list: bool, market_age: float | None) -> tuple[str | None, bool]:
    """(바꿀 모드 또는 None, 시즌 목록을 미리 받아 둘지).

    로그에서 모드를 확실히 읽었고 설정과 다를 때만 바꾼다. 시즌으로 가는 것은 시즌 목록이 이미 있고
    시장이 살아 있을 때만 — 시즌 플리마켓이 닫혀 있으면 바꾸는 순간 플리 값이 사라진다.
    has_list·market_age 는 live 모드의 것."""
    if live not in MODES or setting not in MODES or live == setting:
        return None, False
    if live != "pvp-season":
        return live, False
    if not has_list:
        return None, True
    if market_age is None or market_age >= SEASON_MAX_MARKET_AGE_SEC:
        return None, False
    return live, False
