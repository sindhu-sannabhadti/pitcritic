import pytest

from pitcritic import openf1
from pitcritic.fit import _tidy
from pitcritic.model import Model, simulate_race
from pitcritic.official import official_results
from pitcritic.strategy import InconsistentStints, real_start_ages, real_strategies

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


def test_start_age_hand_check_against_raw_stints():
    # Raw OpenF1 stints, Monza (9912), driver 18: stint 1 HARD laps 1-49 with tyre_age_at_start = 1.
    raw = [s for s in openf1.load(MONZA, "stints") if s["driver_number"] == 18]
    first = min(raw, key=lambda s: s["stint_number"])
    assert (first["compound"], first["lap_start"], first["lap_end"], first["tyre_age_at_start"]) == ("HARD", 1, 49, 1)
    assert real_strategies(MONZA)["18"][0] == ("HARD", 49)
    assert real_start_ages(MONZA)["18"][0] == 1


def test_fit_and_simulator_share_the_age_convention():
    # Lap 1 of a stint that begins with 1 lap already on the tyres has age 2 in both places.
    df, _, _ = _tidy(MONZA)
    d18 = df[(df["driver"] == "18") & (df["lap"] <= 49)].sort_values("lap")
    assert list(d18["age"]) == list(range(2, 51))
    probe = Model(base={"HARD": 0.0}, deg={"HARD": 1.0}, fuel=0.0, pit_loss=0.0)
    assert simulate_race(probe, (("HARD", 49),), (1,)) == sum(range(2, 51))


def test_no_missing_start_ages_in_scoped_races():
    for key in (SUZUKA, MONZA, YAS, INTERLAGOS):
        assert all(a is not None for ages in real_start_ages(key).values() for a in ages)


def test_starting_grid_uses_the_race_weekend_qualifying_session():
    # Shanghai is a sprint weekend: the Sunday grid must come from Qualifying, not Sprint Qualifying.
    grid = openf1.starting_grid(9998)
    assert sorted(r["position"] for r in grid) == list(range(1, 21))
    assert min(grid, key=lambda r: r["position"])["driver_number"] == 81
