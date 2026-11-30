import pytest

from pitcritic.official import official_results
from pitcritic.strategy import InconsistentStints, real_strategies

SUZUKA, MONZA, YAS, INTERLAGOS, MONTREAL = 10006, 9912, 9839, 9869, 9963


@pytest.mark.parametrize("key", [SUZUKA, MONZA, YAS, INTERLAGOS])
def test_strategies_cover_race_distance(key):
    results = {o.driver: o.laps for o in official_results(key)}
    strategies = real_strategies(key)
    for driver, laps in results.items():
        assert sum(n for _, n in strategies[driver]) == laps


def test_inconsistent_stints_are_rejected():
    with pytest.raises(InconsistentStints):
        real_strategies(MONTREAL)


def test_monza_penalised_drivers_are_flagged():
    # Audit found exactly two Monza finishers 4.6 s and 9.5 s off their official time.
    flagged = {o.driver for o in official_results(MONZA) if o.penalised}
    assert flagged == {"12", "87"}


def test_unpenalised_official_times_match_lap_sums():
    for o in official_results(SUZUKA):
        assert not o.penalised
        assert abs(o.lap_sum - o.time) < 1.0
