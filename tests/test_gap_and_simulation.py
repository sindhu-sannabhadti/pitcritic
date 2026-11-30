import pytest

from pitcritic.gap import stop_table
from pitcritic.model import Model, Rules, is_legal, simulate_race

MODEL = Model(base={"MEDIUM": 90.0, "HARD": 91.0}, deg={"MEDIUM": 0.1, "HARD": 0.05}, fuel=-0.05, pit_loss=22.0)


def test_simulate_race_applies_no_legal_rules():
    # Illegal under the placeholder rules in every way: 4-lap stint, 3 stops, one compound only.
    strategy = (("MEDIUM", 4), ("MEDIUM", 20), ("MEDIUM", 4), ("MEDIUM", 20))
    assert not is_legal(strategy, 48, Rules())
    expected, lap = 3 * 22.0, 0
    for compound, n in strategy:
        for age in range(1, n + 1):
            lap += 1
            expected += 90.0 + 0.1 * age - 0.05 * lap
    assert simulate_race(MODEL, strategy) == pytest.approx(expected)


def test_suzuka_stop_gap_matches_committed_measurement():
    g = stop_table(10006, min_stint=8)
    assert g["gap_2v1"] == pytest.approx(13.8, abs=0.05)
