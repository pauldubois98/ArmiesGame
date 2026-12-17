# Overview
This competition is a deterministic auto-battler: militia, pikemen, slingers and riders fight on maps with forests, rivers, bridges and rocks, following simple march and hold orders.

Each of the 1000 scenarios gives you a map and an enemy army.
The goal is to beat the other army with the cheapest army possible.
A win costs your army's price, a draw costs it plus 100, a loss costs 1000.

Your score is the sum over the scenarios, lower is better; the public leaderboard uses 500 scenarios, the private one the other 500.
Score a submission locally, exactly as Kaggle does: `uv run python -m armiesgame.competition scenarios.csv submission.csv`.

The simulator is open source, so you can test every army locally before you submit: [https://github.com/pauldubois98/ArmiesGame](https://github.com/pauldubois98/ArmiesGame).
Try the game in your browser first: [https://pauldubois98.github.io/ArmiesGame/](https://pauldubois98.github.io/ArmiesGame/).