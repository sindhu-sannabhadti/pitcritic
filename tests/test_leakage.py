import pytest

from pitcritic import openf1
from pitcritic.fit import fit_race
from pitcritic.population import build_population, split

ORIGINAL_LOAD = openf1.load
SUZUKA, MONZA, SHANGHAI = 10006, 9912, 9998


def patch_drivers(monkeypatch, drivers: set[str]):
    """Rewrite lap times, stints and pit records of `drivers`; everything else is untouched."""

    def load(session_key, endpoint):
        rows = ORIGINAL_LOAD(session_key, endpoint)
        mine = lambda r: str(r["driver_number"]) in drivers
        if endpoint == "laps":
            return [dict(r, lap_duration=r["lap_duration"] * 1.4 + 7) if mine(r) and r["lap_duration"] else r for r in rows]
        if endpoint == "stints":
            return [dict(r, compound="HARD", tyre_age_at_start=r["tyre_age_at_start"] + 3) if mine(r) else r for r in rows]
        if endpoint == "pit":
            return [dict(r, lap_number=r["lap_number"] + 1) if mine(r) else r for r in rows]
        return rows

    monkeypatch.setattr(openf1, "load", load)


@pytest.mark.parametrize("key", [SUZUKA, MONZA, SHANGHAI])
@pytest.mark.parametrize("seed", [0, 3, 7])
def test_changing_held_out_laps_leaves_training_fit_unchanged(monkeypatch, key, seed):
    train, test = split(build_population(key).drivers, seed)
    before = fit_race(key, set(train))
    patch_drivers(monkeypatch, set(test))
    assert fit_race(key, set(train)) == before


def test_the_check_can_detect_a_change_in_a_training_driver(monkeypatch):
    train, _ = split(build_population(SUZUKA).drivers, 0)
    before = fit_race(SUZUKA, set(train))
    patch_drivers(monkeypatch, {train[0]})
    assert fit_race(SUZUKA, set(train)) != before


def _lap1_inputs():
    from pitcritic.fit import _tidy

    return _tidy(MONZA)


def _patch_lap1_only(monkeypatch, drivers: set[str], extra: float):
    def load(session_key, endpoint):
        rows = ORIGINAL_LOAD(session_key, endpoint)
        if endpoint != "laps":
            return rows
        return [
            dict(r, lap_duration=r["lap_duration"] + extra)
            if str(r["driver_number"]) in drivers and r["lap_number"] == 1 and r["lap_duration"] else r
            for r in rows
        ]

    monkeypatch.setattr(openf1, "load", load)


@pytest.mark.parametrize("key", [SUZUKA, MONZA, SHANGHAI])
@pytest.mark.parametrize("seed", [0, 3, 7])
def test_lap1_penalty_ignores_every_held_out_lap(monkeypatch, key, seed):
    from pitcritic.fit import _tidy, lap1_penalty

    train, test = split(build_population(key).drivers, seed)
    before = lap1_penalty(*_tidy(key), set(train))
    patch_drivers(monkeypatch, set(test))
    assert lap1_penalty(*_tidy(key), set(train)) == before


def test_lap1_penalty_check_can_detect_a_change_in_training_lap1(monkeypatch):
    from pitcritic.fit import _tidy, lap1_penalty

    train, _ = split(build_population(MONZA).drivers, 0)
    before = lap1_penalty(*_tidy(MONZA), set(train))
    _patch_lap1_only(monkeypatch, set(train), 5.0)
    assert lap1_penalty(*_tidy(MONZA), set(train)) == pytest.approx(before + 5.0)


def test_held_out_lap1_feeds_neither_the_penalty_nor_the_offset(monkeypatch):
    from pitcritic.backtest import driver_offset
    from pitcritic.fit import _tidy, lap1_penalty

    train, test = split(build_population(MONZA).drivers, 0)
    model = fit_race(MONZA, set(train)).model
    df, pits, neutral = _tidy(MONZA)
    penalty, offsets = lap1_penalty(df, pits, neutral, set(train)), {d: driver_offset(model, df, pits, neutral, train, d, "first_stint_median") for d in test}
    _patch_lap1_only(monkeypatch, set(test), 40.0)
    df, pits, neutral = _tidy(MONZA)
    assert lap1_penalty(df, pits, neutral, set(train)) == penalty
    assert {d: driver_offset(model, df, pits, neutral, train, d, "first_stint_median") for d in test} == offsets
