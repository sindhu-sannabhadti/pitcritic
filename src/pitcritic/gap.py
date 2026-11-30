"""Best k-stop strategies under the model fitted on all laps of a race, and the gaps between them.

Descriptive only: no held-out prediction is involved, so it is safe to use when setting the
backtest threshold. Run with `uv run python -m pitcritic.gap`.
"""

from itertools import combinations, pairwise

from pitcritic import openf1
from pitcritic.fit import fit_race
from pitcritic.model import Model, Rules, Strategy, simulate_race
from pitcritic.official import official_results
from pitcritic.optimize import dp_optimize


def _segment(model: Model, compound: str, start: int, n: int) -> float:
    """Time for n laps on a fresh tyre of `compound`, the first of them being race lap start+1."""
    return (
        n * (model.base[compound] + model.offset)
        + model.deg[compound] * n * (n + 1) / 2
        + model.fuel * (n * start + n * (n + 1) / 2)
    )


def best_by_stops(model: Model, n_laps: int, min_stint: int, max_stops: int) -> dict[int, tuple[float, Strategy]]:
    """Best two-compound strategy for each exact stop count 1..max_stops (stints are independent)."""
    comps = tuple(model.base)
    best: dict[int, tuple[float, Strategy]] = {}
    for stops in range(1, max_stops + 1):
        k = stops + 1
        for cut in combinations(range(min_stint, n_laps - min_stint + 1), stops):
            edges = (0, *cut, n_laps)
            lens = [b - a for a, b in pairwise(edges)]
            if min(lens) < min_stint:
                continue
            costs = [{c: _segment(model, c, edges[i], lens[i]) for c in comps} for i in range(k)]
            pick = [min(cs, key=cs.__getitem__) for cs in costs]
            total = sum(costs[i][pick[i]] for i in range(k))
            if len(set(pick)) < 2:
                # Changing one stint to another compound is enough to satisfy the two-compound rule.
                extra, i = min(
                    (min(v for c, v in costs[i].items() if c != pick[i]) - costs[i][pick[i]], i)
                    for i in range(k)
                )
                pick[i] = min((c for c in comps if c != pick[i]), key=costs[i].__getitem__)
                total += extra
            total += model.pit_loss * stops
            if stops not in best or total < best[stops][0]:
                best[stops] = (total, tuple(zip(pick, lens, strict=True)))
    return best


def stop_table(session_key: int, min_stint: int, max_stops: int = 3) -> dict:
    model = fit_race(session_key).model
    n_laps = max(o.laps for o in official_results(session_key))
    best = best_by_stops(model, n_laps, min_stint, max_stops)
    for t, plan in best.values():
        assert abs(simulate_race(model, plan) - t) < 1e-6, "closed-form cost disagrees with simulator"
    rules = Rules(compounds=tuple(model.base), min_stint=min_stint, max_stops=max_stops)
    dp_cost, dp_plan = dp_optimize(model, n_laps, rules)
    assert abs(dp_cost - min(t for t, _ in best.values())) < 1e-6, "enumeration disagrees with the DP"
    return {
        "laps": n_laps,
        "best": best,
        "gap_2v1": best[2][0] - best[1][0],
        "gap_3v2": best[3][0] - best[2][0],
        "optimum_stops_cap3": len(dp_plan) - 1,
        "optimum_stops_cap2": min((1, 2), key=lambda s: best[s][0]),
    }


if __name__ == "__main__":
    sessions = {s["circuit_short_name"]: s["session_key"] for s in openf1.race_sessions(2025)}
    print("race       min_stint | 2-stop minus 1-stop | 3-stop minus 2-stop | optimum stops cap2 / cap3")
    for name in ("Suzuka", "Monza", "Yas Marina Circuit", "Interlagos"):
        for m in (5, 8, 10):
            g = stop_table(sessions[name], m)
            print(
                f"{name[:10]:10s} {m:9d} | {g['gap_2v1']:+19.1f} | {g['gap_3v2']:+19.1f} | "
                f"{g['optimum_stops_cap2']} / {g['optimum_stops_cap3']}"
            )
