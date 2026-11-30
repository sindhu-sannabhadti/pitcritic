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
