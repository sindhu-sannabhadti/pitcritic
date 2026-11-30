"""Post-hoc diagnostics on the v1 backtest. Nothing here changes the model or re-scores it.

Splits each stored v1 error (predicted - official, first_stint_median) into components and checks
that they sum back to the stored error. Run with `uv run python -m pitcritic.diagnostics`.
"""

import json
import statistics
from collections import defaultdict
from dataclasses import replace

import numpy as np

from pitcritic import openf1
from pitcritic.backtest import driver_offset
from pitcritic.fit import _tidy, first_stint_laps, fit_race, lap1_penalty
from pitcritic.official import official_results
from pitcritic.population import SEEDS, build_population, split
from pitcritic.prereg import REPO

GATED = {"Suzuka": 10006, "Monza": 9912, "Shanghai": 9998}


def grid_analysis(session_key: int) -> dict:
    """Does lap-1 excess (lap 1 minus the driver's median clean first-stint lap) depend on grid slot?"""
    grid = {str(r["driver_number"]): r["position"] for r in openf1.starting_grid(session_key)}
    df, pits, neutral = _tidy(session_key)
    xs, ys = [], []
    for d in build_population(session_key).drivers:
        lap1 = df[(df["driver"] == d) & (df["lap"] == 1)]["time"]
        first = first_stint_laps(df, pits, neutral, d)["time"]
        if d in grid and len(lap1) and len(first):
            xs.append(grid[d])
            ys.append(float(lap1.iloc[0] - first.median()))
    x, y = np.array(xs), np.array(ys)
    slope, intercept = np.polyfit(x, y, 1)
    front, back = y[x <= np.median(x)], y[x > np.median(x)]
    return {
        "n": len(x), "slope": float(slope), "r": float(np.corrcoef(x, y)[0, 1]),
        "front_median": float(np.median(front)), "back_median": float(np.median(back)),
        "sd": float(y.std()), "resid_sd": float((y - (slope * x + intercept)).std()),
    }


def decompose(name: str, session_key: int, v1_rows: list[dict]) -> dict:
    pop = build_population(session_key)
    df, pits, neutral = _tidy(session_key)
    official = {o.driver: o.time for o in official_results(session_key)}
    stored = {(r["seed"], r["driver"]): r["error"] for r in v1_rows if r["method"] == "first_stint_median"}
    pit_laps = defaultdict(set)
    for p in pits:
        pit_laps[str(p["driver_number"])].add(p["lap_number"])
    comp = defaultdict(list)
    estimates, fitted_pit_loss, realised_minus_constant = [], [], []
    for seed in SEEDS:
        train, test = split(pop.drivers, seed)
        model = fit_race(session_key, set(train)).model
        estimates.append(lap1_penalty(df, pits, neutral, set(train)))
        fitted_pit_loss.append(model.pit_loss)
        for d in test:
            offset, _ = driver_offset(model, df, pits, neutral, train, d, "first_stint_median")
            m = replace(model, offset=offset)
            laps = df[df["driver"] == d].sort_values("lap")
            res = {
                int(lap): float(t - m.lap_time(int(lap), c, int(a)))
                for lap, t, c, a in zip(laps["lap"], laps["time"], laps["compound"], laps["age"], strict=True)
            }
            stops = pit_laps[d]
            inout = ((stops | {lap + 1 for lap in stops}) - {1}) & res.keys()
            parts = {
                "lap 1 not modelled": -res[1],
                "in/out laps vs model + pit-loss constant": -sum(res[lap] for lap in inout) + model.pit_loss * len(stops),
                "all other laps": -sum(v for lap, v in res.items() if lap != 1 and lap not in inout),
                "official time vs lap sum": float(laps["time"].sum() - official[d]),
            }
            assert abs(sum(parts.values()) - stored[(seed, d)]) < 1e-6, (name, seed, d)
            for k, v in parts.items():
                comp[k].append(v)
            comp["total (= stored v1 error)"].append(stored[(seed, d)])
            comp["lap-1 residual vs model (obs - model)"].append(res[1])
            for lap in stops:
                if lap in res and lap + 1 in res:
                    realised_minus_constant.append(res[lap] + res[lap + 1] - model.pit_loss)
    lane = [p["lane_duration"] for p in pits if str(p["driver_number"]) in pop.drivers and p["lane_duration"]]
    return {
        "components": {k: (float(np.median(v)), float(np.mean(v))) for k, v in comp.items()},
        "lap1_estimate": (float(np.median(estimates)), min(estimates), max(estimates)),
        "pit_loss_fitted": (float(np.median(fitted_pit_loss)), min(fitted_pit_loss), max(fitted_pit_loss)),
        "stop_realised_minus_constant": (statistics.median(realised_minus_constant), len(realised_minus_constant)),
        "lane_duration_median": statistics.median(lane),
    }


if __name__ == "__main__":
    v1 = json.loads((REPO / "results" / "backtest.json").read_text())
    for name, sk in GATED.items():
        g, d = grid_analysis(sk), decompose(name, sk, v1["races"][name]["rows"])
        print(f"\n== {name}")
        print(f"grid: n={g['n']}  slope {g['slope']:+.3f} s per grid place  r={g['r']:+.2f}  "
              f"front-half median {g['front_median']:.1f} s, back-half {g['back_median']:.1f} s  "
              f"sd of lap-1 excess {g['sd']:.2f} s, after removing grid {g['resid_sd']:.2f} s")
        e = d["lap1_estimate"]
        print(f"lap-1 penalty estimate from training drivers: median over 20 splits {e[0]:.2f} s (range {e[1]:.2f} to {e[2]:.2f})")
        print("v1 error components, median / mean over split-driver pairs (error = predicted - official, s):")
        for k, (med, mean) in d["components"].items():
            print(f"   {k:45s} {med:+7.2f} / {mean:+7.2f}")
        p = d["pit_loss_fitted"]
        print(f"pit loss: fitted constant median {p[0]:.2f} s (range {p[1]:.2f} to {p[2]:.2f}); "
              f"realised in+out excess minus constant, median per stop {d['stop_realised_minus_constant'][0]:+.2f} s "
              f"(n={d['stop_realised_minus_constant'][1]} stops); pit-lane time median {d['lane_duration_median']:.1f} s")
