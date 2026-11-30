"""Real strategies from cached OpenF1 stints, cross-checked against pit-stop records."""

from collections import defaultdict

from pitcritic import openf1
from pitcritic.model import Strategy


class InconsistentStints(ValueError):
    pass


def real_strategies(session_key: int) -> dict[str, Strategy]:
    """driver number (str) -> ((compound, laps), ...). Raises if stints disagree with pit records."""
    stints, pits = defaultdict(list), defaultdict(set)
    for s in openf1.load(session_key, "stints"):
        stints[s["driver_number"]].append(s)
    for p in openf1.load(session_key, "pit"):
        pits[p["driver_number"]].add(p["lap_number"])

    out = {}
    for d, ss in stints.items():
        ss.sort(key=lambda s: s["stint_number"])
        boundaries = {s["lap_end"] for s in ss[:-1]}
        if boundaries != pits[d]:
            raise InconsistentStints(
                f"driver {d}: stint ends {sorted(boundaries)} != pit laps {sorted(pits[d])}"
            )
        out[str(d)] = tuple((s["compound"], s["lap_end"] - s["lap_start"] + 1) for s in ss)
    return out


def real_start_ages(session_key: int) -> dict[str, tuple[int | None, ...]]:
    """driver number (str) -> laps already on each stint's tyres, from OpenF1 `tyre_age_at_start`.

    An entry is None if OpenF1 has no value; the backtest population excludes such drivers.
    """
    stints = defaultdict(list)
    for s in openf1.load(session_key, "stints"):
        stints[str(s["driver_number"])].append(s)
    return {
        d: tuple(s["tyre_age_at_start"] for s in sorted(ss, key=lambda s: s["stint_number"]))
        for d, ss in stints.items()
    }
