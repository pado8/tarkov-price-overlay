"""12-18 주말 점검(map-026): 사용자가 찍은 보스 구역(boss_user.json)의 확률을 지금 모드 문서로 다시 계산하는지.
python test_boss_user_chance.py — 네트워크 없음(가짜 맵 문서·가짜 사용자 파일)."""
import sys

import radar

FAILS = 0


def check(name: str, cond: bool) -> None:
    global FAILS
    print(("OK  " if cond else "FAIL"), name)
    if not cond:
        FAILS += 1


USER = {"maps": {"customs": [
    {"kind": "boss", "zone": "ZoneDormitory", "shape": "hull", "pts": [[0, 0], [10, 0], [10, 10]], "mobs": [{"mob": "bossBully", "chance": 0.2}]},
    {"kind": "boss", "zone": "ZoneGasStation", "shape": "hull", "pts": [[50, 0], [60, 0], [60, 10]], "mobs": [{"mob": "bossBully", "chance": 0.2}]},
    {"kind": "boss", "zone": "ZoneCenter", "shape": "hull", "pts": [[90, 0], [99, 0], [99, 9]], "mobs": [{"mob": "bossKilla", "chance": 0.3}]},
    {"kind": "boss", "zone": "ZoneCenter", "shape": "hull", "pts": [[80, 0], [89, 0], [89, 9]], "mobs": [{"mob": "bossKilla", "chance": 0.15}]},
    {"kind": "boss", "zone": "ZoneMyOwn", "shape": "hull", "pts": [[200, 0], [210, 0], [210, 9]], "mobs": [{"mob": "bossBully", "chance": 0.33}]},
]}}
radar.boss_user_doc = lambda: USER


def doc(sc_bully: float, sc_killa: float) -> dict:
    return {"normalizedName": "customs", "bosses": [
        {"mob": "bossBully", "spawnChance": sc_bully, "spawnLocations": [
            {"spawnKey": "ZoneDormitory", "name": "Dorms", "chance": 0.5}, {"spawnKey": "ZoneGasStation", "name": "New Gas Station", "chance": 0.5}]},
        {"mob": "bossKilla", "spawnChance": sc_killa, "spawnLocations": [{"spawnKey": "ZoneCenter", "name": "Center", "chance": 0.4}]},
    ]}


def chances(m: dict) -> list:
    rows = radar._user_boss_zones(m, {}, None, False)
    return [b["chance"] for r in rows for b in r["bosses"]]


pvp = chances(doc(0.4, 0.6))
pve = chances(doc(0.5, 0.75))
check(f"PvP 구역 확률 = spawnChance × 구역 chance {pvp[:2]}", pvp[:2] == [0.2, 0.2])
check(f"PvE 는 PvE 값으로(전: 저장값 0.2 그대로) {pve[:2]}", pve[:2] == [0.25, 0.25])
check(f"같은 보스·구역을 두 모양으로 찍으면 나눔 PvP {pvp[2:4]}", pvp[2:4] == [0.12, 0.12])
check(f"같은 구역 나눔 PvE {pve[2:4]}", pve[2:4] == [0.15, 0.15])
check(f"모드 문서에 없는 구역은 저장값 그대로 {pvp[4]}", pvp[4] == 0.33 and pve[4] == 0.33)
# 'Goons'(묶음 이름) = bossKnight · zone 이 빈 줄은 이름 있는 줄이 없을 때만 장소 1곳 값 / 돌아다니는 보스는 spawnChance
USER["maps"]["woods"] = [
    {"kind": "boss", "zone": "", "shape": "hull", "pts": [[0, 0], [9, 0], [9, 9]], "mobs": [{"mob": "Goons", "chance": 0.2}]},
    {"kind": "boss", "zone": "", "shape": "any", "pts": [], "mobs": [{"mob": "bossPartisan", "chance": 0.25}]},
]
USER["maps"]["lighthouse"] = [
    {"kind": "boss", "zone": "Zone_Chalet", "shape": "hull", "pts": [[0, 0], [9, 0], [9, 9]], "mobs": [{"mob": "Goons", "chance": 0.3}]},
    {"kind": "boss", "zone": "", "shape": "hull", "pts": [[50, 0], [59, 0], [59, 9]], "mobs": [{"mob": "Goons", "chance": 0.3}]},
]
knight = lambda name, sc: {"normalizedName": name, "bosses": [
    {"mob": "bossKnight", "spawnChance": sc, "spawnLocations": [{"spawnKey": "Zone_Chalet" if name == "lighthouse" else "ZoneScavBase2", "name": "X", "chance": 1}]},
    {"mob": "bossPartisan", "spawnChance": 0.4, "spawnLocations": []}]}
w = chances(knight("woods", 0.25))
check(f"'Goons' 별칭 + zone 빈 줄(장소 1곳) → 0.25 · 돌아다니는 파르티잔 → spawnChance 0.4 {w}", w == [0.25, 0.4])
lh = chances(knight("lighthouse", 0.2))
check(f"이름 있는 Chalet 줄이 있으면 zone 빈 줄은 저장값 {lh}", lh == [0.2, 0.3])
print("전부 통과" if not FAILS else f"실패 {FAILS}")
sys.exit(1 if FAILS else 0)
