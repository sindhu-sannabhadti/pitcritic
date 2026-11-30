import numpy as np
import pytest

from pitcritic.gap import stop_table
from pitcritic.model import Model, Rules, is_legal, simulate_race

MODEL = Model(base={"MEDIUM": 90.0, "HARD": 91.0}, deg={"MEDIUM": 0.1, "HARD": 0.05}, fuel=-0.05, pit_loss=22.0)


def test_simulate_race_applies_no_legal_rules():
    # Illegal under the placeholder rules in every way: 4-lap stint, 3 stops, one compound only.
    strategy = (("MEDIUM", 4), ("MEDIUM", 20), ("MEDIUM", 4), ("MEDIUM", 20))
    assert not is_legal(strategy, 48, Rules())
    expected, lap = 3 * 22.0, 0
    for _, n in strategy:
        for age in range(1, n + 1):
            lap += 1
            expected += 90.0 + 0.1 * age - 0.05 * lap
    assert simulate_race(MODEL, strategy) == pytest.approx(expected)


def test_suzuka_stop_gap_matches_committed_measurement():
    g = stop_table(10006, min_stint=8)
    assert g["gap_2v1"] == pytest.approx(13.8, abs=0.05)


def test_start_age_zero_reproduces_fresh_results_exactly():
    rng = np.random.default_rng(0)
    for _ in range(50):
        k = int(rng.integers(1, 5))
        strategy = tuple((str(rng.choice(["MEDIUM", "HARD"])), int(rng.integers(1, 30))) for _ in range(k))
        assert simulate_race(MODEL, strategy, (0,) * k) == simulate_race(MODEL, strategy)


def test_used_start_stint_matches_hand_calculation():
    # MEDIUM x3 fresh: laps 1-3 -> 90 + 0.1*age - 0.05*lap = 90.05, 90.10, 90.15 = 270.30
    # HARD x2 starting with 4 laps already on the set: ages 5, 6 on laps 4, 5
    #   91 + 0.05*5 - 0.05*4 = 91.05 ; 91 + 0.05*6 - 0.05*5 = 91.05 -> 182.10 ; one stop = 22.0
    strategy = (("MEDIUM", 3), ("HARD", 2))
    assert simulate_race(MODEL, strategy, (0, 4)) == pytest.approx(270.30 + 182.10 + 22.0)


def test_start_ages_length_is_checked():
    with pytest.raises(ValueError):
        simulate_race(MODEL, (("MEDIUM", 3), ("HARD", 2)), (0,))


def test_lap1_penalty_zero_reproduces_old_results_and_nonzero_adds_it_once():
    from dataclasses import replace

    rng = np.random.default_rng(1)
    for _ in range(50):
        k = int(rng.integers(1, 5))
        strategy = tuple((str(rng.choice(["MEDIUM", "HARD"])), int(rng.integers(1, 30))) for _ in range(k))
        assert simulate_race(replace(MODEL, lap1_penalty=0.0), strategy) == simulate_race(MODEL, strategy)
        assert simulate_race(replace(MODEL, lap1_penalty=7.0), strategy) == pytest.approx(simulate_race(MODEL, strategy) + 7.0)


def test_lap1_penalty_hand_calculation_with_a_used_start_stint():
    from dataclasses import replace

    strategy = (("MEDIUM", 3), ("HARD", 2))
    assert simulate_race(replace(MODEL, lap1_penalty=6.5), strategy, (0, 4)) == pytest.approx(270.30 + 182.10 + 22.0 + 6.5)


def test_optimizer_plan_is_unchanged_by_the_lap1_penalty():
    from dataclasses import replace

    from pitcritic.optimize import dp_optimize

    rules = Rules(compounds=("MEDIUM", "HARD"), min_stint=5, max_stops=2)
    base_cost, base_plan = dp_optimize(MODEL, 30, rules)
    cost, plan = dp_optimize(replace(MODEL, lap1_penalty=7.0), 30, rules)
    assert plan == base_plan and cost == base_cost
