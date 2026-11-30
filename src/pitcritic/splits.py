"""Clean-lap counts over the seeded splits (counts only, no errors).

Run with `uv run python -m pitcritic.splits`.
"""

from pitcritic import openf1
from pitcritic.fit import (
    DRY,
    MIN_COMPOUND_LAPS,
    _tidy,
    calibration_laps,
    clean_laps,
    fitted_compounds,
)
from pitcritic.population import MIN_CALIBRATION_LAPS, SEEDS, build_population, split
from pitcritic.strategy import real_strategies

RACES = ("Suzuka", "Monza", "Shanghai", "Singapore", "Hungaroring", "Yas Marina Circuit", "Interlagos")


def split_counts(session_key: int) -> dict:
    pop = build_population(session_key)
    strategies = real_strategies(session_key)
    df, pits, neutral = _tidy(session_key)
    used_by_population = {c for d in pop.drivers for c, _ in strategies[d]}
    min_train: dict[str, tuple[int, int]] = {}
    min_calibration = (10**6, -1, "")
    below = []
    for seed in SEEDS:
        train, test = split(pop.drivers, seed)
        clean = clean_laps(session_key, set(train))
        counts = clean["compound"].value_counts()
        for c in DRY:
            n = int(counts.get(c, 0))
            if c in used_by_population and (c not in min_train or n < min_train[c][0]):
                min_train[c] = (n, seed)
        if (c := next((c for c in used_by_population if c not in set(fitted_compounds(clean))), None)) is not None:
            below.append((seed, c))
        for d in test:
            n = len(calibration_laps(df, pits, neutral, set(train), d))
            if n < min_calibration[0]:
                min_calibration = (n, seed, d)
    return {"pop": pop, "min_train": min_train, "min_calibration": min_calibration, "below": below}


if __name__ == "__main__":
    sessions = {s["circuit_short_name"]: s["session_key"] for s in openf1.race_sessions(2025)}
    print(f"MIN_COMPOUND_LAPS = {MIN_COMPOUND_LAPS}, MIN_CALIBRATION_LAPS = {MIN_CALIBRATION_LAPS}; {len(SEEDS)} splits")
    for name in RACES:
        r = split_counts(sessions[name])
        print(f"== {name}: population={len(r['pop'].drivers)}")
        print("   min training-half clean laps per compound used by the population (n, seed):", r["min_train"])
        print(f"   splits with a used compound below {MIN_COMPOUND_LAPS}: {len(r['below'])} {r['below']}")
        n, seed, d = r["min_calibration"]
        print(f"   fewest slow-filtered first-stint laps for any held-out driver: {n} (seed {seed}, driver {d})")
