"""Backtest population: which drivers' laps and results may be used, by written rules.

A driver is in the population only if, in order:
  1. lead-lap finisher with an official duration and a complete set of lap times,
  2. not flagged penalised (official time = lap sum within PENALTY_GAP_S),
  3. every stint has a tyre_age_at_start value,
  4. at least MIN_CALIBRATION_LAPS structurally clean first-stint laps (lap 1, in/out and neutralised laps
     and non-dry compounds excluded), so a held-out driver's pace can be calibrated from the first stint,
  5. every compound in their real strategy has a fitted curve. A compound has one only if it has at
     least MIN_COMPOUND_LAPS clean laps in the training half of EVERY seeded split of the remaining
     drivers. Removing a driver changes the splits, so this is repeated to a fixed point.
Laps of drivers outside the population are used in neither fit nor test.
"""

from dataclasses import dataclass
from math import ceil

import numpy as np

from pitcritic.fit import DRY, _tidy, clean_laps, first_stint_laps, fitted_compounds
from pitcritic.official import official_results
from pitcritic.strategy import real_start_ages, real_strategies

SEEDS = tuple(range(20))
MIN_CALIBRATION_LAPS = 5


@dataclass(frozen=True)
class Population:
    drivers: tuple[str, ...]
    penalised: tuple[str, ...]
    missing_start_age: tuple[str, ...]
    few_calibration_laps: tuple[str, ...]
    no_fitted_curve: dict[str, tuple[str, ...]]  # driver -> compounds without a curve
    n_official: int


def build_population(session_key: int) -> Population:
    official = official_results(session_key)
    strategies, ages = real_strategies(session_key), real_start_ages(session_key)

    penalised = tuple(sorted((o.driver for o in official if o.penalised), key=int))
    pool = [o.driver for o in official if not o.penalised]
    missing = tuple(sorted((d for d in pool if any(a is None for a in ages[d])), key=int))
    pool = [d for d in pool if d not in missing]
    df, pits, neutral = _tidy(session_key)
    few = tuple(sorted((d for d in pool if len(first_stint_laps(df, pits, neutral, d)) < MIN_CALIBRATION_LAPS), key=int))
    pool = [d for d in pool if d not in few]

    no_curve: dict[str, tuple[str, ...]] = {}
    while True:
        comps = set(DRY)
        for seed in SEEDS:
            train, _ = split(tuple(pool), seed)
            comps &= set(fitted_compounds(clean_laps(session_key, set(train))))
        dropped = {d: tuple(sorted({c for c, _ in strategies[d]} - comps)) for d in pool}
        dropped = {d: cs for d, cs in dropped.items() if cs}
        if not dropped:
            break
        no_curve |= dropped
        pool = [d for d in pool if d not in dropped]
    return Population(
        drivers=tuple(sorted(pool, key=int)),
        penalised=penalised,
        missing_start_age=missing,
        few_calibration_laps=few,
        no_fitted_curve=dict(sorted(no_curve.items(), key=lambda kv: int(kv[0]))),
        n_official=len(official),
    )


def split(drivers: tuple[str, ...], seed: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Seeded split: ceil(n/2) random training drivers, the rest held out. Drivers sorted by number."""
    ordered = sorted(drivers, key=int)
    order = np.random.default_rng(seed).permutation(len(ordered))
    k = ceil(len(ordered) / 2)
    train = tuple(sorted((ordered[i] for i in order[:k]), key=int))
    test = tuple(sorted((ordered[i] for i in order[k:]), key=int))
    return train, test
