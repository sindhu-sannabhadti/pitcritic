"""Best 1-stop vs best 2-stop total time under the model fitted on all laps of a race.

Descriptive only: no held-out prediction is involved, so it is safe to use when setting the
backtest threshold. Run with `uv run python -m pitcritic.gap`.
"""

from pitcritic import openf1
from pitcritic.fit import fit_race
from pitcritic.model import Rules
from pitcritic.official import official_results
from pitcritic.optimize import brute_force


def stop_gap(session_key: int) -> dict:
    model = fit_race(session_key).model
    n_laps = max(o.laps for o in official_results(session_key))
    plans = brute_force(model, n_laps, Rules(compounds=tuple(model.base), min_stint=8, max_stops=2))
    best = {}
    for time, plan in plans:
        best.setdefault(len(plan) - 1, (time, plan))
    return {
        "laps": n_laps,
        "best_1stop": best[1],
        "best_2stop": best[2],
        "gap_s": best[2][0] - best[1][0],
    }


if __name__ == "__main__":
    sessions = {s["circuit_short_name"]: s["session_key"] for s in openf1.race_sessions(2025)}
    for name in ("Suzuka", "Monza", "Yas Marina Circuit", "Interlagos"):
        g = stop_gap(sessions[name])
        print(f"{name}: 2-stop minus 1-stop = {g['gap_s']:+.1f} s")
        print(f"   1-stop {g['best_1stop'][1]} {g['best_1stop'][0]:.1f}")
        print(f"   2-stop {g['best_2stop'][1]} {g['best_2stop'][0]:.1f}")
