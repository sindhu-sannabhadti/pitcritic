import subprocess

import pytest

from pitcritic import backtest, openf1
from pitcritic.backtest import driver_offset, summarise
from pitcritic.fit import _tidy, fit_race
from pitcritic.population import build_population, split
from pitcritic.prereg import FILE

ORIGINAL_LOAD = openf1.load
MONZA = 9912


def test_backtest_main_refuses_before_computing_anything(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(k, v)
    run = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    run("init", "-q")
    (tmp_path / FILE).write_text("a = 1\n")
    run("add", FILE)
    run("commit", "-q", "-m", "config")
    (tmp_path / FILE).write_text("a = 2\n")
    monkeypatch.setattr(backtest, "run_all", lambda *a, **k: pytest.fail("backtest ran with a modified toml"))
    with pytest.raises(SystemExit, match="differs from HEAD"):
        backtest.main([], repo=tmp_path)


def test_summarise_known_numbers():
    # Two splits. Split 0 errors (+1, -3): median |e| 2, worst 3. Split 1 errors (+10, +20): median 15, worst 20.
    rows = [
        {"seed": 0, "driver": "1", "method": m, "error": e}
        for m in backtest.METHODS
        for e in (1.0, -3.0)
    ] + [
        {"seed": 1, "driver": "2", "method": m, "error": e}
        for m in backtest.METHODS
        for e in (10.0, 20.0)
    ]
    s = summarise(rows, limit_s=9.0, worst_cap_s=25.0)["first_stint_median"]
    assert s["split_median_abs"] == [2.0, 15.0]
    assert s["split_worst_abs"] == [3.0, 20.0]
    assert s["median_of_split_medians"] == pytest.approx(8.5)
    assert s["median_of_split_worst"] == pytest.approx(11.5)
    assert s["passes_median"] and s["passes_worst"]
    assert not summarise(rows, limit_s=8.0, worst_cap_s=25.0)["first_stint_median"]["passes_median"]
    assert s["n_distinct_held_out"] == 2


def _offset_after(monkeypatch, driver, train, model, perturb):
    stints = [r for r in ORIGINAL_LOAD(MONZA, "stints") if r["driver_number"] == int(driver) and r["stint_number"] == 1]
    first_end = stints[0]["lap_end"]

    def load(session_key, endpoint):
        rows = ORIGINAL_LOAD(session_key, endpoint)
        if endpoint != "laps":
            return rows
        return [
            dict(r, lap_duration=r["lap_duration"] + 1.0) if (
                str(r["driver_number"]) == driver and r["lap_duration"] and perturb(r["lap_number"], first_end)
            ) else r
            for r in rows
        ]

    monkeypatch.setattr(openf1, "load", load)
    df, pits, neutral = _tidy(MONZA)
    return driver_offset(model, df, pits, neutral, train, driver, "first_stint_median")[0]


def test_offset_ignores_laps_after_the_first_stint_but_not_within_it(monkeypatch):
    train, test = split(build_population(MONZA).drivers, 0)
    model = fit_race(MONZA, set(train)).model
    d = test[0]
    base = _offset_after(monkeypatch, d, train, model, lambda lap, end: False)
    assert _offset_after(monkeypatch, d, train, model, lambda lap, end: lap > end) == base
    assert _offset_after(monkeypatch, d, train, model, lambda lap, end: 2 <= lap < end) != base


def test_v1_path_is_unchanged_by_the_lap1_option():
    import json
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((root / FILE).read_text())
    monza = next(r for r in config["gated_race"] if r["name"] == "Monza")
    committed = {
        (r["seed"], r["driver"], r["method"]): r["error"]
        for r in json.loads((root / "results" / "backtest.json").read_text())["races"]["Monza"]["rows"]
    }
    rows = backtest.run_race(monza, config["design"]["seeds"])
    assert {(r["seed"], r["driver"], r["method"]): r["error"] for r in rows} == pytest.approx(committed, abs=1e-9)
