# ArmiesGame

A 2D auto-battler: buy units (militia, pikemen, slingers, riders), place them
on your side of a map with forests, rivers, bridges and rocks, give each one
a march or hold order, then watch the battle play out. Battles are fully
deterministic, and the same Rust simulation runs in the browser
(WebAssembly) and in Python, for tools and AI. Play it online at
https://pauldubois98.github.io/ArmiesGame/.

## Run battles from Python

**How it works.** The battle rules are written in Rust in `rust/core`.
PyO3 turns them into a Python module, `armiesgame._core`, and maturin compiles it.
You never call Rust yourself: you use `armiesgame.sim.Battle` like any Python class, and each `run()` or `step()` executes in compiled Rust.

### Setup (one time)

```bash
curl https://sh.rustup.rs -sSf | sh   # install Rust
uv sync                               # compiles the Rust module and installs the package
```

After you change any `.rs` file, the next `uv run` rebuilds it automatically.

### Example

Save as `example.py` and run with `uv run python example.py`:

```python
"""Run ArmiesGame battles from Python. The simulation itself is Rust."""
from armiesgame.sim import Battle, Deployment, map_preset

terrain = map_preset("river crossing")

# Army from string: one T:x:y:O per unit, x and y are integer cells.
red = Deployment.from_string("P:44:20:M;S:47:18:H30")
blue = Deployment.from_string("R:14:10:M;S:8:14:H10")

# Army from a list: (type, x, y, order, hold seconds; None = hold forever).
# Here x, y are arena positions: a cell's centre is cell + 0.5.
blue = Deployment.from_units([
    ("rider", 14.5, 10.5, "march"),
    ("slinger", 8.5, 14.5, "hold", 10),
])
print(blue.to_string())  # R:14:10:M;S:8:14:H10

# Run the battle (all in Rust) and print the result as JSON.
result = Battle(blue, red, terrain=terrain).run()
print(result.to_json(indent=2))
```

Output:

```
R:14:10:M;S:8:14:H10
{
  "winner": null,
  "ticks": 622,
  "seconds": 31.1,
  "initial_value": {"blue": 8, "red": 6},
  "remaining_value": {"blue": 0, "red": 0},
  "survivors": {"blue": 0, "red": 0},
  "remaining_hp": {"blue": 0.0, "red": 0.0},
  "damage_dealt": {"blue": 42.0, "red": 52.5}
}
```

`winner` is `"blue"`, `"red"` or `null` for a draw (here both armies wiped
each other out). `result.to_dict()` gives the same as a Python dict.

**Parallel runs:** for several CPU cores, use `armiesgame.tools.runner.run_many`.
It runs the battles across worker processes.

Score a submission locally, exactly as Kaggle does:
`uv run python -m armiesgame.competition scenarios.csv submission.csv`.
