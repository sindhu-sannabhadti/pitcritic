"""Week-one data audit: which 2025 races have usable lap/tyre/pit/track-status data."""

import statistics
import sys
from collections import defaultdict

import pandas as pd

from pitcritic import openf1

WET = {"INTERMEDIATE", "WET"}


def neutralised_laps(race_control: list[dict], last_lap: int) -> tuple[set[int], set[int], int]:
    """Return (safety-car laps, VSC laps, red-flag count) from race-control messages.

    A period still open when the race ends (no "IN THIS LAP"/"ENDING" message) runs to `last_lap`.
    """
    sc, vsc, reds = set(), set(), 0
    sc_start = vsc_start = None
    for m in sorted(race_control, key=lambda m: m["date"]):
        msg, lap = (m["message"] or "").upper(), m["lap_number"]
        if m["flag"] == "RED" and m["scope"] == "Track":
            reds += 1
        if lap is None:
            continue
        if "VIRTUAL SAFETY CAR DEPLOYED" in msg:
            vsc_start = lap
        elif "VIRTUAL SAFETY CAR ENDING" in msg and vsc_start is not None:
            vsc.update(range(vsc_start, lap + 1))
            vsc_start = None
        elif "SAFETY CAR DEPLOYED" in msg and "VIRTUAL" not in msg:
            sc_start = lap
        elif "SAFETY CAR IN THIS LAP" in msg and sc_start is not None:
            sc.update(range(sc_start, lap + 1))
            sc_start = None
    if sc_start is not None:
        sc.update(range(sc_start, last_lap + 1))
    if vsc_start is not None:
        vsc.update(range(vsc_start, last_lap + 1))
    return sc, vsc, reds


def audit_race(sess: dict) -> dict:
    sk = sess["session_key"]
    data = {ep: openf1.load(sk, ep) for ep in openf1.ENDPOINTS}
    results = [r for r in data["session_result"] if r["duration"] is not None]
    n_laps = max((r["number_of_laps"] for r in results), default=0)

    sc, vsc, reds = neutralised_laps(data["race_control"], n_laps)
    neutral = sc | vsc

    laps_by_driver = defaultdict(dict)
    for lap in data["laps"]:
        laps_by_driver[lap["driver_number"]][lap["lap_number"]] = lap
    stints_by_driver = defaultdict(list)
    for s in data["stints"]:
        stints_by_driver[s["driver_number"]].append(s)

    diffs, null_laps, total_laps, stops, two_compound = [], 0, 0, [], 0
    for r in results:
        d, nl = r["driver_number"], r["number_of_laps"]
        durations = [laps_by_driver[d].get(i, {}).get("lap_duration") for i in range(1, nl + 1)]
        null_laps += sum(x is None for x in durations)
        total_laps += len(durations)
        if all(x is not None for x in durations):
            diffs.append(sum(durations) - r["duration"])
        stints = stints_by_driver[d]
        stops.append(len(stints) - 1)
        two_compound += len({s["compound"] for s in stints if s["compound"]}) >= 2

    all_stints = data["stints"]
    return {
        "rnd": sess["_rnd"],
        "event": sess["circuit_short_name"],
        "key": sk,
        "laps": n_laps,
        "fin": len(results),
        "sc": len(sc),
        "vsc": len(vsc),
        "neut%": round(100 * len(neutral) / n_laps) if n_laps else None,
        "red": reds,
        "wet_stints": sum(s["compound"] in WET for s in all_stints),
        "no_compound": sum(not s["compound"] or s["compound"] == "UNKNOWN" for s in all_stints),
        "null_lap%": round(100 * null_laps / max(1, total_laps), 1),
        "sum_vs_official_s": (
            f"{statistics.median(diffs):+.2f}/{max(abs(x) for x in diffs):.2f}" if diffs else None
        ),
        "n_checked": len(diffs),
        "med_stops": statistics.median(stops) if stops else None,
        "2cmpd/fin": f"{two_compound}/{len(results)}",
    }


def main() -> None:
    sessions = openf1.race_sessions(2025)
    for i, s in enumerate(sessions, 1):
        s["_rnd"] = i
    wanted = {int(a) for a in sys.argv[1:]} or {s["_rnd"] for s in sessions}
    rows = []
    for s in sessions:
        if s["_rnd"] in wanted:
            rows.append(audit_race(s))
            print(rows[-1], flush=True)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
