import numpy as np
from armiesgame.sim import (
    BLUE, HOLD, MARCH, RED, Battle, BattleConfig, Deployment, block, preset, random_deployment, validate,
)
from armiesgame.sim.units import BONUS, MILITIA, PIKEMAN, RIDER, SLINGER

C = BattleConfig()
MID = C.height / 2


def duel(a: int, b: int, n_a: int = 1, n_b: int = 1, **cfg) -> Battle:
    config = BattleConfig(**cfg)
    blue = block(a, n_a, 15, MID, cols=1)
    red = block(b, n_b, 15, MID, cols=1).mirrored(config.width)
    return Battle(blue, red, config=config)


def test_battle_is_deterministic():
    blue = preset("balanced")
    red = preset("skirmishers", RED)
    a, b = Battle(blue, red), Battle(blue, red)
    for _ in range(300):
        a.step(); b.step()
    assert a.state_hash() == b.state_hash()
    assert a.run() == b.run()


def test_mirror_match_stays_exactly_symmetric():
    """An army against its own mirror image stays a mirror image, bit for bit."""
    blue = preset("balanced")
    b = Battle(blue, blue.mirrored(C.width))
    n = len(blue)
    while not b.done:
        b.step()
        assert np.array_equal(b.cpos[:n, 0], -b.cpos[n:, 0]) and np.array_equal(b.cpos[:n, 1], b.cpos[n:, 1])
        assert np.array_equal(b.alive[:n], b.alive[n:]) and np.array_equal(b.hp[:n], b.hp[n:])
    assert b.winner is None


def test_random_mirror_matches_always_draw():
    rng = np.random.default_rng(123)
    for _ in range(40):
        d = random_deployment(rng, 60, BLUE)
        assert Battle(d, d.mirrored(C.width)).run().winner is None


def test_units_on_the_same_spot_separate():
    stacked = Deployment.from_units([("pikeman", 10, MID), ("pikeman", 10, MID)])
    far = block(MILITIA, 1, 5, MID, 1, HOLD).mirrored(C.width)
    b = Battle(stacked, far, config=BattleConfig(stall_seconds=0))
    b.order[:2] = HOLD  # stay put so only separation moves them
    for _ in range(40):
        b.step()
    assert np.linalg.norm(b.pos[0] - b.pos[1]) > 0.5


def test_identical_duel_is_simultaneous_draw():
    r = duel(PIKEMAN, PIKEMAN).run()
    assert r.winner is None
    assert r.survivors == (0, 0)
    assert r.ticks < C.max_ticks


def test_bonus_matrix_shape():
    assert BONUS[PIKEMAN, RIDER] > 1 and BONUS[RIDER, SLINGER] > 1 and BONUS[SLINGER, PIKEMAN] > 1
    assert (BONUS[MILITIA] == 1).all() and (BONUS[:, MILITIA] == 1).all()


def test_slingers_shoot_projectiles():
    b = duel(SLINGER, MILITIA)
    shots = 0
    for _ in range(200):
        b.step()
        shots = max(shots, len(b.p_target))
    assert shots > 0


def test_hold_units_stay_near_post():
    config = BattleConfig(stall_seconds=0)  # stalemate breaker off: test HOLD on its own
    blue = block(PIKEMAN, 5, 10, MID, cols=1, order=HOLD)
    red = block(SLINGER, 5, 10, MID, cols=1, order=HOLD).mirrored(config.width)
    b = Battle(blue, red, config=config)
    start = b.pos.copy()
    for _ in range(400):
        b.step()
    moved = np.linalg.norm(b.pos - start, axis=1)
    assert moved.max() <= config.hold_leash + 0.1  # nobody wanders off: the armies are too far apart


def test_hold_vs_hold_out_of_range_times_out_without_breaker():
    config = BattleConfig(stall_seconds=0)
    r = Battle(block(PIKEMAN, 3, 5, MID, 1, HOLD), block(PIKEMAN, 3, 5, MID, 1, HOLD).mirrored(C.width),
               config=config).run()
    assert r.winner is None and r.ticks == C.max_ticks


def test_stalemate_breaker_makes_holding_armies_fight():
    b = Battle(preset("shield wall"), preset("shield wall", RED))
    r = b.run()
    assert b.stall_broken
    assert r.ticks < C.max_ticks  # resolved, not a timeout
    assert min(r.survivors) == 0


def test_stalemate_breaker_waits_for_stall_seconds():
    b = Battle(block(PIKEMAN, 3, 5, MID, 1, HOLD), block(PIKEMAN, 3, 5, MID, 1, HOLD).mirrored(C.width))
    for _ in range(int(C.stall_seconds / C.dt) - 2):
        b.step()
    assert not b.stall_broken and (b.order == HOLD).all()
    for _ in range(5):
        b.step()
    assert b.stall_broken and (b.order == MARCH).all()


def test_marching_armies_never_trigger_breaker():
    b = Battle(preset("horde"), preset("balanced", RED))
    b.run()
    assert not b.stall_broken


def test_units_stay_inside_arena():
    b = Battle(preset("horde"), preset("cavalry charge", RED))
    while not b.done:
        b.step()
        assert (b.pos >= 0).all() and (b.pos[:, 0] <= C.width).all() and (b.pos[:, 1] <= C.height).all()


def test_units_do_not_pile_up():
    blue = block(MILITIA, 40, 15, MID, 4)
    red = block(MILITIA, 1, 2, MID, 1, HOLD).mirrored(C.width)
    b = Battle(blue, red)
    for _ in range(200):
        b.step()
    P = b.pos[b.alive]
    d = np.linalg.norm(P[:, None] - P[None], axis=-1) + np.eye(len(P)) * 99
    assert d.min() > 0.4  # radius 0.4 each: some squeeze allowed, no stacking


def test_empty_side_loses_immediately():
    b = Battle(preset("horde"), Deployment())
    assert b.done and b.winner == BLUE


def test_deployment_roundtrip_and_validation():
    dep = preset("balanced")
    again = Deployment.from_units(dep.to_units())
    assert np.allclose(dep.xy, again.xy) and (dep.types == again.types).all() and (dep.orders == again.orders).all()
    assert validate(dep, BLUE, C) == []
    assert validate(dep, RED, C)  # wrong side
    assert validate(dep.mirrored(C.width), RED, C) == []
    assert validate(dep, BLUE, C, budget=10)


def test_random_deployment_respects_budget_and_zone():
    rng = np.random.default_rng(0)
    for team in (BLUE, RED):
        for _ in range(20):
            dep = random_deployment(rng, 50, team)
            assert dep.cost() <= 50
            assert validate(dep, team, C) == []


def test_result_margin():
    r = duel(PIKEMAN, RIDER, 5, 3).run()
    assert r.winner == BLUE and r.margin(BLUE) > 0 and r.margin(RED) < 0


def test_timed_hold_switches_to_march_on_time():
    blue = block(PIKEMAN, 2, 5, MID, 1, HOLD, hold_time=5.0) + block(PIKEMAN, 2, 5, MID + 6, 1, HOLD)
    red = block(PIKEMAN, 2, 5, MID, 1, HOLD).mirrored(C.width)
    b = Battle(blue, red, config=BattleConfig(stall_seconds=0))
    for _ in range(99):  # 4.95 s
        b.step()
    assert (b.order == HOLD).all()
    b.step()  # tick at t = 5.0 s
    b.step()
    assert b.order[:2].tolist() == [MARCH, MARCH]  # timed block marches
    assert (b.order[2:] == HOLD).all()  # forever-hold units keep holding
    x0 = b.pos[0, 0]
    for _ in range(20):
        b.step()
    assert b.pos[0, 0] > x0 + 1  # and actually moves towards the enemy


def test_hold_time_snapshot_and_roundtrip():
    dep = block(SLINGER, 2, 10, MID, 1, HOLD, hold_time=8.0) + block(MILITIA, 1, 12, MID, 1, HOLD)
    units = dep.to_units()
    assert [u["hold_time"] for u in units] == [8.0, 8.0, None]  # null = forever
    again = Deployment.from_units(units)
    assert again.hold_times[0] == 8.0 and np.isinf(again.hold_times[2])
    b = Battle(again, block(MILITIA, 1, 10, MID, 1, HOLD).mirrored(C.width))
    for _ in range(20):  # 1 s
        b.step()
    left = b.snapshot()[:, 8]
    assert np.allclose(left[:2], 7.0) and left[2] == -1 and left[3] == -1


def test_negative_hold_time_rejected():
    import pytest
    with pytest.raises(ValueError):
        Deployment.from_units([("militia", 5, 5, "hold", -1)])
