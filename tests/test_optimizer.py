import numpy as np
import pytest

from pitcritic.model import Model, Rules, is_legal, simulate_race
from pitcritic.optimize import brute_force, dp_optimize

N = 20
COMPS = ("SOFT", "MEDIUM", "HARD")


class TableModel:
    """Arbitrary lap times, so the DP is not only tested on well-behaved linear tyres."""

    def __init__(self, seed: int, n: int = N, comps=COMPS):
        rng = np.random.default_rng(seed)
        self.table = {c: rng.uniform(80, 100, size=(n + 1, n + 2)) for c in comps}
        self.pit_loss = float(rng.uniform(5, 30))

    def lap_time(self, lap, compound, age):
        return float(self.table[compound][lap, age])


def linear_model(seed: int) -> Model:
    rng = np.random.default_rng(seed)
    return Model(
        base={c: float(rng.uniform(88, 92)) for c in COMPS},
        deg={c: float(rng.uniform(0.0, 0.4)) for c in COMPS},
        fuel=float(rng.uniform(-0.08, 0.0)),
        pit_loss=float(rng.uniform(15, 25)),
    )


RULE_SETS = [
    Rules(min_stint=3),
    Rules(min_stint=1, max_stops=2, require_two_compounds=False),
    Rules(min_stint=2, max_stops=3, max_stint=12),
    Rules(compounds=("MEDIUM", "HARD"), min_stint=4, max_stops=2),
    Rules(min_stint=6, max_stops=1),
]


@pytest.mark.parametrize("rules", RULE_SETS)
@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("kind", ["linear", "table"])
def test_dp_matches_brute_force(kind, seed, rules):
    model = linear_model(seed) if kind == "linear" else TableModel(seed)
    brute = brute_force(model, N, rules)
    cost, plan = dp_optimize(model, N, rules)

    assert cost == pytest.approx(brute[0][0], rel=1e-12)
    assert is_legal(plan, N, rules)
    assert simulate_race(model, plan) == pytest.approx(cost, rel=1e-12)
    ties = [s for t, s in brute if t == pytest.approx(brute[0][0], rel=1e-12)]
    assert plan in ties


def test_hand_computed_case():
    # MEDIUM 90 s, HARD 91 s, flat tyres, 20 s stop, two compounds required, min stint 1.
    # Cheapest legal plan: 5 laps MEDIUM + 1 lap HARD = 5*90 + 91 + 20 = 561 (HARD first is worse).
    model = Model(base={"MEDIUM": 90.0, "HARD": 91.0}, deg={"MEDIUM": 0.0, "HARD": 0.0},
                  fuel=0.0, pit_loss=20.0)
    rules = Rules(compounds=("MEDIUM", "HARD"), min_stint=1, max_stops=1)
    cost, plan = dp_optimize(model, 6, rules)
    assert cost == pytest.approx(561.0)
    assert plan == (("MEDIUM", 5), ("HARD", 1))


def test_infeasible_rules_raise():
    with pytest.raises(ValueError):
        dp_optimize(linear_model(0), 4, Rules(min_stint=5))


def test_oracle_detects_age_off_by_one():
    class Shifted:
        def __init__(self, m):
            self.m, self.pit_loss = m, m.pit_loss

        def lap_time(self, lap, compound, age):
            return self.m.lap_time(lap, compound, age + 1)

    rules = Rules(min_stint=3)
    caught = 0
    for seed in range(10):
        model = TableModel(seed)
        wrong_cost, _ = dp_optimize(Shifted(model), N, rules)
        caught += wrong_cost != pytest.approx(brute_force(model, N, rules)[0][0], rel=1e-9)
    assert caught > 0
