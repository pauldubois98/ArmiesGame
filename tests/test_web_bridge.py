import json

from armiesgame.web_bridge import Session


def test_session_roundtrip():
    s = Session()
    info = json.loads(s.info())
    assert [u["name"] for u in info["units"]] == ["militia", "pikeman", "slinger", "rider"]
    blue = s.preset("balanced", 0)
    red = s.random_army(60, 1, seed=3)
    s.start(blue, red, 5)
    n = len(json.loads(blue)) + len(json.loads(red))
    assert s.snapshot().shape == (n * 9,)
    s.step(100)
    st = json.loads(s.status())
    assert st["tick"] == 100
    assert s.projectiles().shape[0] % 3 == 0


def test_js_style_units_accepted():
    s = Session()
    s.start(json.dumps([{"type": 1, "x": 10, "y": 20, "order": "hold"}]),
            json.dumps([{"type": 3, "x": 50, "y": 20, "order": "march"}]), 0)
    assert s.battle.order.tolist() == [1, 0]


def test_info_has_stats_panel_fields():
    info = json.loads(Session().info())
    assert len(info["bonus"]) == 4 and all(len(r) == 4 for r in info["bonus"])
    assert info["bonus"][1][3] == 1.5  # pikeman vs rider
    assert info["stall_seconds"] > 0 and "projectile_speed" in info["units"][2]
