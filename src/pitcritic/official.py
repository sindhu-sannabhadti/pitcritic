"""Official race results from OpenF1, used as backtest ground truth (never produced by our model)."""

from collections import defaultdict
from dataclasses import dataclass

from pitcritic import openf1

# Official time = sum of lap times for an unpenalised driver, to within ~0.6 s (audit: median +0.4 s).
# A larger gap means a time penalty was added to the official time after the race.
PENALTY_GAP_S = 2.0


@dataclass(frozen=True)
class Official:
    driver: str
    laps: int
    time: float
    lap_sum: float
    penalised: bool


def official_results(session_key: int) -> list[Official]:
    """Lead-lap finishers only: lapped cars have no official duration."""
    laps = defaultdict(dict)
    for lap in openf1.load(session_key, "laps"):
        laps[lap["driver_number"]][lap["lap_number"]] = lap["lap_duration"]

    out = []
    for r in openf1.load(session_key, "session_result"):
        if r["duration"] is None or r["dnf"] or r["dns"] or r["dsq"]:
            continue
        by_lap = laps[r["driver_number"]]
        times = [by_lap.get(i) for i in range(1, r["number_of_laps"] + 1)]
        complete = [t for t in times if t is not None]
        if len(complete) != len(times):
            continue
        lap_sum = sum(complete)
        out.append(Official(
            driver=str(r["driver_number"]),
            laps=r["number_of_laps"],
            time=r["duration"],
            lap_sum=lap_sum,
            penalised=abs(lap_sum - r["duration"]) > PENALTY_GAP_S,
        ))
    return out
