import subprocess
import tomllib
from pathlib import Path

import pytest

from pitcritic.gap import stop_table
from pitcritic.population import SEEDS, build_population

CONFIG = tomllib.loads((Path(__file__).resolve().parents[1] / "backtest_threshold.toml").read_text())
RACES = CONFIG["gated_race"] + CONFIG["reported_race"] + CONFIG["expected_failure"]


def test_seeds_and_rules_match_code():
    assert tuple(CONFIG["design"]["seeds"]) == SEEDS
    assert CONFIG["optimizer_rules"] == {"min_stint": 5, "max_stops": 3, "require_two_compounds": True}


@pytest.mark.parametrize("race", RACES, ids=lambda r: r["name"])
def test_population_and_exclusions_match_code(race):
    pop = build_population(race["session_key"])
    assert tuple(race["population"]) == pop.drivers
    assert tuple(race["excluded_penalised"]) == pop.penalised
    assert tuple(race["excluded_missing_start_age"]) == pop.missing_start_age
    assert {d: tuple(c) for d, c in race["excluded_no_fitted_curve"].items()} == pop.no_fitted_curve


@pytest.mark.parametrize("race", RACES, ids=lambda r: r["name"])
def test_frozen_gap_and_limit(race):
    gap = stop_table(race["session_key"], min_stint=5)["gap_2v1"]
    assert race["stop_gap_s"] == pytest.approx(gap, abs=0.0006)
    assert race["limit_s"] == pytest.approx(min(CONFIG["pass_rule"]["median_cap_s"], abs(race["stop_gap_s"])))


def test_gated_scope_matches_pre_registration():
    assert [r["name"] for r in CONFIG["gated_race"]] == CONFIG["scope"]["gated"] == ["Suzuka", "Monza", "Shanghai"]
    assert CONFIG["pass_rule"]["worst_driver_s"] == 25.0


def test_measurement_commit_is_an_ancestor_of_head():
    sha = CONFIG["provenance"]["gaps_measured_at_commit"]
    assert subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], check=False).returncode == 0
