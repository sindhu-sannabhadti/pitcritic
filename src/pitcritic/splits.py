"""Clean-lap counts per compound over the seeded splits (lap counts only, no errors).

Run with `uv run python -m pitcritic.splits`.
"""

from pitcritic import openf1
from pitcritic.fit import DRY, MIN_COMPOUND_LAPS, clean_laps, fitted_compounds
from pitcritic.population import SEEDS, build_population, split
from pitcritic.strategy import real_strategies

RACES = ("Suzuka", "Monza", "Shanghai", "Singapore", "Hungaroring", "Yas Marina Circuit", "Interlagos")


def split_counts(session_key: int) -> dict:
    pop = build_population(session_key)
    strategies = real_strategies(session_key)
    min_train: dict[str, tuple[int, int]] = {}
    min_used: dict[str, tuple[int, int]] = {}
    problems = []
    for seed in SEEDS:
        train, test = split(pop.drivers, seed)
        counts = clean_laps(session_key, set(train))["compound"].value_counts()
        fitted = set(fitted_compounds(clean_laps(session_key, set(train))))
        used = {c for d in test for c, _ in strategies[d]}
        for c in DRY:
            n = int(counts.get(c, 0))
            if c not in min_train or n < min_train[c][0]:
                min_train[c] = (n, seed)
            if c in used and (c not in min_used or n < min_used[c][0]):
                min_used[c] = (n, seed)
        for c in sorted(used - fitted):
            problems.append((seed, c, int(counts.get(c, 0)), [d for d in test if c in {x for x, _ in strategies[d]}]))
    return {"pop": pop, "min_train": min_train, "min_used": min_used, "problems": problems}


if __name__ == "__main__":
    sessions = {s["circuit_short_name"]: s["session_key"] for s in openf1.race_sessions(2025)}
    print(f"MIN_COMPOUND_LAPS = {MIN_COMPOUND_LAPS}; {len(SEEDS)} seeded splits")
    for name in RACES:
        r = split_counts(sessions[name])
        p = r["pop"]
        print(f"== {name}: official={p.n_official} penalised={list(p.penalised)} "
              f"missing_start_age={list(p.missing_start_age)} no_fitted_curve={dict(p.no_fitted_curve)} "
              f"-> population={len(p.drivers)}")
        print("   min training-half clean laps per compound (n, seed):", r["min_train"])
        print("   ... restricted to compounds a held-out driver used:", r["min_used"])
        print(f"   splits where a held-out driver's compound has NO fitted curve: {len(r['problems'])}", r["problems"][:6])
