"""Race eligibility and rule-conformance report. Run with `uv run python -m pitcritic.scope`."""

from collections import defaultdict

import numpy as np

from pitcritic import openf1
from pitcritic.audit import WET, neutralised_laps
from pitcritic.model import Strategy
from pitcritic.official import official_results
from pitcritic.strategy import InconsistentStints, real_strategies

MAX_NEUTRAL_FRACTION = 0.10
MIN_UNPENALISED_FINISHERS = 11
SLOW_LAP_FACTOR = 1.12


def unflagged_slow_laps(session_key: int, last_lap: int, neutral: set[int]) -> list[int]:
    """Laps where the median driver was >=12% off the race's typical lap but none was flagged."""
    by_lap = defaultdict(list)
    for lap in openf1.load(session_key, "laps"):
        if lap["lap_duration"]:
            by_lap[lap["lap_number"]].append(lap["lap_duration"])
    med = {k: float(np.median(v)) for k, v in by_lap.items() if len(v) >= 8 and 1 < k <= last_lap}
    typical = float(np.median(list(med.values())))
    return sorted(
        k for k, v in med.items() if v >= SLOW_LAP_FACTOR * typical and k not in neutral and k - 1 not in neutral
    )


def race_profile(sess: dict) -> dict:
    sk = sess["session_key"]
    results = official_results(sk)
    last_lap = max((r["number_of_laps"] or 0 for r in openf1.load(sk, "session_result")), default=0)
    sc, vsc, reds = neutralised_laps(openf1.load(sk, "race_control"), last_lap)
    try:
        real_strategies(sk)
        consistent = True
    except InconsistentStints:
        consistent = False
    profile = {
        "session_key": sk,
        "name": sess["circuit_short_name"],
        "laps": last_lap,
        "unpenalised": sum(not r.penalised for r in results),
        "wet": any(s["compound"] in WET for s in openf1.load(sk, "stints")),
        "red": reds,
        "neutral_frac": len(sc | vsc) / last_lap if last_lap else 1.0,
        "consistent": consistent,
        "slow_unflagged": unflagged_slow_laps(sk, last_lap, sc | vsc),
    }
    profile["eligible"] = (
        not profile["wet"]
        and profile["red"] == 0
        and profile["neutral_frac"] <= MAX_NEUTRAL_FRACTION
        and profile["unpenalised"] >= MIN_UNPENALISED_FINISHERS
        and profile["consistent"]
        and not profile["slow_unflagged"]
    )
    return profile


def rule_breaks(strategy: Strategy) -> list[str]:
    """Which placeholder-rule candidates a real strategy violates."""
    stops, shortest = len(strategy) - 1, min(n for _, n in strategy)
    out = [f"stint<{m}" for m in (5, 8, 10) if shortest < m]
    out += [f"stops>{c}" for c in (2, 3) if stops > c]
    if len({c for c, _ in strategy}) < 2:
        out.append("one-compound")
    return out


def conformance(session_key: int) -> dict[str, dict]:
    used = defaultdict(list)
    for s in openf1.load(session_key, "stints"):
        used[str(s["driver_number"])].append(s["tyre_age_at_start"])
    penalised = {r.driver for r in official_results(session_key) if r.penalised}
    out = {}
    for r in official_results(session_key):
        strat = real_strategies(session_key)[r.driver]
        out[r.driver] = {
            "strategy": strat,
            "breaks": rule_breaks(strat),
            "used_tyres": any(a > 0 for a in used[r.driver]),
            "penalised": r.driver in penalised,
        }
    return out


if __name__ == "__main__":
    profiles = [race_profile(s) for s in openf1.race_sessions(2025)]
    print("rnd race          laps unpen wet red neutral% consistent slow-unflagged eligible")
    for i, p in enumerate(profiles, 1):
        print(
            f"{i:3d} {p['name'][:12]:12s} {p['laps']:4d} {p['unpenalised']:5d} {int(p['wet']):3d} {p['red']:3d} "
            f"{100 * p['neutral_frac']:7.0f} {p['consistent']!s:10s} {p['slow_unflagged']!s:14s} {p['eligible']}"
        )
