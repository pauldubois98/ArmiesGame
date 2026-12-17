# Evaluation

Each scenario scores your Blue army's price (militia 1, pikeman 3, slinger 3, rider 5) if it wins, price + 100 for a draw, and 1000 for a loss.

An invalid army also scores 1000: more than 125 units, a unit outside Blue's zone (x 0–17, y 0–39) or on river or rocks, two units in the same cell, or a missing scenario.

Your score is the **sum over the scenarios, lower is better**; the public leaderboard uses 500 scenarios, the private one the other 500.

Score a submission locally, exactly as Kaggle does: `uv run python -m armiesgame.competition scenarios.csv submission.csv`.
