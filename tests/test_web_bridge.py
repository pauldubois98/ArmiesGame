import json

from armiesgame.web_bridge import Session


def test_session_roundtrip():
    s = Session()
    info = json.loads(s.info())
    assert [u["name"] for u in info["units"]] == ["militia", "pikeman", "slinger", "rider"]
    blue = s.preset("balanced", 0)
    red = s.random_army(60, 1, seed=3)
    s.start(blue, red)
    n = len(json.loads(blue)) + len(json.loads(red))
    assert s.snapshot().shape == (n * 9,)
    s.step(100)
    st = json.loads(s.status())
    assert st["tick"] == 100
    assert s.projectiles().shape[0] % 3 == 0


def test_js_style_units_accepted():
    s = Session()
    s.start(json.dumps([{"type": 1, "x": 10, "y": 20, "order": "hold"}]),
            json.dumps([{"type": 3, "x": 50, "y": 20, "order": "march"}]))
    assert s.battle.order.tolist() == [1, 0]


def test_info_has_stats_panel_fields():
    info = json.loads(Session().info())
    assert len(info["bonus"]) == 4 and all(len(r) == 4 for r in info["bonus"])
    assert info["bonus"][1][3] == 1.5  # pikeman vs rider
    assert info["stall_seconds"] > 0 and "projectile_speed" in info["units"][2]


def test_terrain_through_the_bridge():
    s = Session()
    info = json.loads(s.info())
    assert [t["name"] for t in info["terrains"]] == ["plain", "forest", "river", "bridge", "rocks"]
    rows = json.loads(s.map("river crossing"))
    assert len(rows) == info["height"] and len(rows[0]) == info["width"]
    s.start(s.preset("balanced", 0), s.preset("horde", 1), json.dumps(rows))
    s.step(50)
    assert not s.battle.terrain.is_plain


def test_run_chunk_packs_every_tick():
    s = Session()
    s.start(s.preset("balanced", 0), s.preset("skirmishers", 1))
    n = s.battle.n
    data = s.run_chunk(60)
    ticks, k = [], 0
    while k < len(data):
        ticks.append(int(data[k]))
        p = int(data[k + 1])
        k += 2 + n * 9 + p * 3
    assert k == len(data) and ticks == list(range(2, 61, 2)) and s.battle.tick == 60
    assert set(json.loads(s.presets())) == set(json.loads(s.info())["presets"])
    assert "river crossing" in json.loads(s.maps())
