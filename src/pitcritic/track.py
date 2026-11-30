"""Cache one clean lap of car positions per race, used to draw the circuit outline.

Run with `uv run python -m pitcritic.track` (needs network once; the UI reads only the cache).
"""

from pitcritic import openf1
from pitcritic.official import official_results
from pitcritic.strategy import InconsistentStints, real_strategies


def outline_lap(session_key: int) -> tuple[int, dict]:
    """The race winner's fastest lap that is not lap 1, an in/out lap, or a pit-related lap."""
    winner = min(official_results(session_key), key=lambda o: o.time).driver
    pits = {p["lap_number"] for p in openf1.load(session_key, "pit") if str(p["driver_number"]) == winner}
    skip = {1} | pits | {lap + 1 for lap in pits}
    laps = [
        lap for lap in openf1.load(session_key, "laps")
        if str(lap["driver_number"]) == winner and lap["lap_duration"] and lap["lap_number"] not in skip
        and not lap["is_pit_out_lap"] and lap["date_start"]
    ]
    return int(winner), min(laps, key=lambda lap: lap["lap_duration"])


def cache_all() -> None:
    for sess in openf1.race_sessions(2025):
        sk = sess["session_key"]
        try:
            real_strategies(sk)
            driver, lap = outline_lap(sk)
        except (InconsistentStints, ValueError):
            continue
        pts = openf1.track_outline(sk, driver, lap["date_start"], lap["lap_duration"])
        print(sess["circuit_short_name"], driver, lap["lap_number"], len(pts))


if __name__ == "__main__":
    cache_all()
