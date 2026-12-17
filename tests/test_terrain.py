import numpy as np
import pytest

from armiesgame.sim import BLUE, HOLD, MAP_PRESETS, RED, Battle, BattleConfig, Terrain, block, map_preset, preset, random_deployment, validate
from armiesgame.sim.terrain import BRIDGE, FOREST, IMPASSABLE, RIVER, ROCKS
from armiesgame.sim.units import MILITIA, PIKEMAN, RIDER, SLINGER

C = BattleConfig()
W, H = int(C.width), int(C.height)
MID = C.height / 2


def wall(kind, x0=28, x1=32, gaps=()):
    t = Terrain.plain(W, H)
    t.grid[x0:x1, :] = kind
    for y0, y1 in gaps:
        t.grid[x0:x1, y0:y1] = BRIDGE
    return t


def test_rows_roundtrip_and_mirror():
    t = map_preset("rocky pass")
    assert Terrain.from_rows(t.to_rows()).grid.tolist() == t.grid.tolist()
    t.grid[3, 4] = FOREST
    assert not t.is_symmetric() and t.mirrored().grid[W - 4, 4] == FOREST


@pytest.mark.parametrize("name", MAP_PRESETS)
def test_preset_maps_are_symmetric_and_fair(name):
    t = map_preset(name)
    assert t.is_symmetric()
    rng = np.random.default_rng(1)
    for _ in range(5):
        d = random_deployment(rng, 60, BLUE)
        assert Battle(d, d.mirrored(C.width), terrain=t).run().winner is None


def test_units_never_enter_rivers_and_cross_at_the_bridge():
    t = wall(RIVER, gaps=[(18, 22)])
    b = Battle(block(RIDER, 6, 10, 5, 2), block(MILITIA, 6, 10, 35, 2).mirrored(C.width), terrain=t)
    crossed = False
    while not b.done:
        b.step()
        live = b.cpos[b.alive]
        assert not t.blocked(live).any()
        on_bridge = t.at(live) == BRIDGE
        crossed |= bool(on_bridge.any())
    assert crossed and b.result().winner is not None


def test_no_crossing_is_a_quick_draw():
    """Melee armies split by a river with no bridge can't fight: the battle ends as a draw."""
    t = wall(RIVER)
    r = Battle(block(PIKEMAN, 4, 10, MID, 2), block(PIKEMAN, 4, 10, MID, 2).mirrored(C.width), terrain=t).run()
    assert r.winner is None and r.ticks < C.max_ticks / 2 and r.survivors == (4, 4)


def test_slingers_shoot_over_rivers():
    t = wall(RIVER, 24, 36)
    r = Battle(block(SLINGER, 6, 16, MID, 2), block(PIKEMAN, 3, 16, MID, 1).mirrored(C.width), terrain=t).run()
    assert r.winner == BLUE


def test_forest_slows_riders_more_than_militia():
    t = Terrain.plain(W, H)
    t.grid[:, :] = FOREST
    far = block(MILITIA, 1, 2, MID, 1, HOLD).mirrored(C.width)
    dist = {}
    for kind in (MILITIA, RIDER):
        for terrain in (None, t):
            b = Battle(block(kind, 1, 5, MID, 1), far, terrain=terrain)
            x0 = b.pos[0, 0]
            for _ in range(20):
                b.step()
            dist[kind, terrain is None] = b.pos[0, 0] - x0
    assert dist[RIDER, False] / dist[RIDER, True] == pytest.approx(0.45, rel=1e-4)  # float32
    assert dist[MILITIA, False] / dist[MILITIA, True] == pytest.approx(0.8, rel=1e-4)


def test_forest_gives_cover_from_projectiles():
    t = Terrain.plain(W, H)
    t.grid[W - 20:, :] = FOREST  # the target stands in the woods
    blue = block(SLINGER, 1, 36, MID, 1, HOLD)
    red_open = block(PIKEMAN, 1, 45, MID, 1, HOLD)
    taken = {}
    for terrain in (None, t):
        b = Battle(blue, red_open, terrain=terrain, config=BattleConfig(stall_seconds=0))
        for _ in range(100):
            b.step()
        taken[terrain is None] = b.max_hp[1] - b.hp[1]
    assert taken[True] > 0 and taken[False] == pytest.approx(taken[True] / 2)


def test_validate_rejects_units_on_rocks():
    t = Terrain.plain(W, H)
    t.grid[5:8, :] = ROCKS
    errs = validate(block(MILITIA, 3, 6, MID, 1), BLUE, C, terrain=t)
    assert any("impassable" in e for e in errs)
    assert validate(block(MILITIA, 3, 10, MID, 1), BLUE, C, terrain=t) == []


@pytest.mark.parametrize("name", MAP_PRESETS)
def test_preset_maps_connect_the_zones_and_leave_them_free(name):
    t = map_preset(name)
    blocked = IMPASSABLE[t.grid]
    d = int(C.deploy_depth)
    assert blocked[:d].mean() < 0.1 and blocked[W - d:].mean() < 0.1  # zones mostly free
    blue_zone = np.zeros_like(blocked)
    blue_zone[:d] = True
    D = t.distance_field(blue_zone)
    assert np.isfinite(D[W - d:][~blocked[W - d:]]).all()  # every free red cell can reach blue
