"""Held-out backtest. Run once with `uv run python -m pitcritic.backtest`.

For each seeded split: fit the degradation model on the training drivers, calibrate each held-out
driver's pace from their own clean first-stint laps, simulate their ACTUAL strategy (no legality
filter) with its real start ages, and compare the total with the official race time.
Error = predicted - official, in seconds. Criteria come from the committed backtest_threshold.toml.
"""

import argparse
import json
import statistics
import sys
import tomllib
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from pitcritic.fit import (
    _tidy,
    calibration_laps,
    first_stint_offset,
    fit_race,
    lap1_penalty,
)
from pitcritic.model import simulate_race
from pitcritic.official import official_results
from pitcritic.population import MIN_CALIBRATION_LAPS, build_population, split
from pitcritic.prereg import FILE, REPO, PreregistrationError, check_preregistration
from pitcritic.strategy import real_start_ages, real_strategies

METHODS = ("first_stint_median", "first_stint_mean", "zero_offset")
GATED_METHOD = "first_stint_median"


def driver_offset(model, df, pits, neutral, train, driver, method) -> tuple[float, int]:
    """Pace offset for a held-out driver from their own first-stint laps only (and how many laps)."""
    laps = calibration_laps(df, pits, neutral, set(train), driver)
    if len(laps) < MIN_CALIBRATION_LAPS:
        raise RuntimeError(f"driver {driver}: only {len(laps)} clean first-stint laps")
    if method == "zero_offset":
        return 0.0, len(laps)
    return first_stint_offset(model, laps, "median" if method == "first_stint_median" else "mean"), len(laps)


def run_race(race: dict, seeds: list[int], lap1: bool = False) -> list[dict]:
    sk = race["session_key"]
    pop = build_population(sk)
    if tuple(race["population"]) != pop.drivers:
        raise RuntimeError(f"{race['name']}: population differs from the pre-registered list")
    strategies, ages = real_strategies(sk), real_start_ages(sk)
    official = {o.driver: o.time for o in official_results(sk)}
    df, pits, neutral = _tidy(sk)
    rows = []
    for seed in seeds:
        train, test = split(pop.drivers, seed)
        fit = fit_race(sk, set(train))
        penalty = lap1_penalty(df, pits, neutral, set(train)) if lap1 else 0.0
        for d in test:
            missing = {c for c, _ in strategies[d]} - set(fit.model.base)
            if missing:
                raise RuntimeError(f"{race['name']} seed {seed} driver {d}: no fitted curve for {sorted(missing)}")
            for method in METHODS:
                offset, n = driver_offset(fit.model, df, pits, neutral, train, d, method)
                predicted = simulate_race(replace(fit.model, offset=offset, lap1_penalty=penalty), strategies[d], ages[d])
                rows.append({
                    "race": race["name"], "seed": seed, "driver": d, "method": method, "n_calibration_laps": n, "lap1_penalty": penalty,
                    "predicted": predicted, "official": official[d], "error": predicted - official[d],
                })
    return rows


def summarise(rows: list[dict], limit_s: float, worst_cap_s: float) -> dict:
    out = {}
    for method in METHODS:
        by_seed, by_driver = defaultdict(list), defaultdict(list)
        for r in (r for r in rows if r["method"] == method):
            by_seed[r["seed"]].append(r["error"])
            by_driver[r["driver"]].append(r["error"])
        seeds = sorted(by_seed)
        medians = [float(np.median(np.abs(by_seed[s]))) for s in seeds]
        worsts = [float(np.max(np.abs(by_seed[s]))) for s in seeds]
        m, w = statistics.median(medians), statistics.median(worsts)
        out[method] = {
            "split_median_abs": medians,
            "split_worst_abs": worsts,
            "split_median_signed": [float(np.median(by_seed[s])) for s in seeds],
            "median_of_split_medians": m,
            "median_of_split_worst": w,
            "spread_of_split_medians": {
                "min": min(medians), "q25": float(np.percentile(medians, 25)),
                "q75": float(np.percentile(medians, 75)), "max": max(medians),
            },
            "passes_median": m <= limit_s,
            "passes_worst": w <= worst_cap_s,
            "n_distinct_held_out": len(by_driver),
            "per_driver": {
                d: {
                    "n_splits": len(e),
                    "median_abs": float(np.median(np.abs(e))),
                    "median_signed": float(np.median(e)),
                }
                for d, e in sorted(by_driver.items(), key=lambda kv: int(kv[0]))
            },
        }
    return out


def run_all(config: dict, lap1: bool = False) -> dict:
    seeds = config["design"]["seeds"]
    worst_cap = config["pass_rule"]["worst_driver_s"]
    races = {}
    for tier in ("gated_race", "reported_race", "expected_failure"):
        for race in config[tier]:
            rows = run_race(race, seeds, lap1)
            races[race["name"]] = {
                "tier": tier, "limit_s": race["limit_s"], "rows": rows,
                "summary": summarise(rows, race["limit_s"], worst_cap),
            }
    gated = [races[r["name"]]["summary"][GATED_METHOD] for r in config["gated_race"]]
    verdict = all(g["passes_median"] and g["passes_worst"] for g in gated)
    return {"races": races, "gated_verdict_pass": verdict}


def report(result: dict, config: dict) -> None:
    worst_cap = config["pass_rule"]["worst_driver_s"]
    for name, r in result["races"].items():
        s = r["summary"][GATED_METHOD]
        tag = {"gated_race": "GATED", "reported_race": "reported, not gated", "expected_failure": "EXPECTED FAILURE"}[r["tier"]]
        print(f"\n== {name} [{tag}]  limit {r['limit_s']:.3f} s, worst-driver cap {worst_cap:.0f} s")
        print(f"   median of per-split median |err| = {s['median_of_split_medians']:.2f} s -> {'PASS' if s['passes_median'] else 'FAIL'}")
        print(f"   median of per-split worst |err|  = {s['median_of_split_worst']:.2f} s -> {'PASS' if s['passes_worst'] else 'FAIL'}")
        sp = s["spread_of_split_medians"]
        print(f"   spread of per-split medians: min {sp['min']:.2f}  q25 {sp['q25']:.2f}  q75 {sp['q75']:.2f}  max {sp['max']:.2f}")
        print("   per-split median |err| (seeds 0-19):", [round(x, 1) for x in s["split_median_abs"]])
        print(f"   median signed error across splits (bias, predicted - official): {statistics.median(s['split_median_signed']):+.2f} s")
        print(f"   distinct held-out drivers: {s['n_distinct_held_out']}")
        print("   per driver (held-out count, median |err|, median signed err):")
        for d, v in s["per_driver"].items():
            print(f"     #{d:>2}: {v['n_splits']:2d}x  {v['median_abs']:7.2f}  {v['median_signed']:+8.2f}")
        for m in METHODS[1:]:
            x = r["summary"][m]
            print(f"   diagnostic {m}: median {x['median_of_split_medians']:.2f}, worst {x['median_of_split_worst']:.2f} (not gated)")
    print(f"\nGATED VERDICT (all three gated races pass both rules): {'PASS' if result['gated_verdict_pass'] else 'FAIL'}")


def compare_report(v1: dict, v2: dict) -> None:
    """v1 (pre-registered) beside v2 (post-hoc, not pre-registered). v2 carries no verdict."""
    print("\n#### v1 = pre-registered (verdict FAIL stands).  v2 = post-hoc, NOT pre-registered: lap-1 penalty added. ####")
    for name in v1["races"]:
        a, b = v1["races"][name]["summary"][GATED_METHOD], v2["races"][name]["summary"][GATED_METHOD]
        print(f"\n== {name} [{v1['races'][name]['tier']}]  limit {v1['races'][name]['limit_s']:.3f} s")
        print(f"   {'':34s}{'v1':>9s}{'v2':>9s}")
        rows = [
            ("median of per-split median |err|", a["median_of_split_medians"], b["median_of_split_medians"]),
            ("median of per-split worst |err|", a["median_of_split_worst"], b["median_of_split_worst"]),
            ("bias: median signed error", statistics.median(a["split_median_signed"]), statistics.median(b["split_median_signed"])),
        ] + [(f"spread of split medians: {k}", a["spread_of_split_medians"][k], b["spread_of_split_medians"][k]) for k in ("min", "q25", "q75", "max")]
        for label, x, y in rows:
            print(f"   {label:34s}{x:9.2f}{y:9.2f}")
        print("   v2 per-split median |err|:", [round(x, 1) for x in b["split_median_abs"]])
        if v1["races"][name]["tier"] == "gated_race":
            print("   per driver, pooled over splits (median |err| / median signed err):  v1 | v2")
            for d, va in a["per_driver"].items():
                vb = b["per_driver"][d]
                print(f"     #{d:>2} ({va['n_splits']:2d}x): {va['median_abs']:6.2f} / {va['median_signed']:+7.2f}  |  {vb['median_abs']:6.2f} / {vb['median_signed']:+7.2f}")


def main(argv: list[str] | None = None, repo: Path = REPO) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reason", help="required to overwrite earlier results; logged in results/run_log.md")
    parser.add_argument("--variant", choices=("v1", "v2"), default="v1")
    args = parser.parse_args(argv)
    try:
        info = check_preregistration(repo)
    except PreregistrationError as e:
        sys.exit(f"refusing to run: {e}")
    v2 = args.variant == "v2"
    results_path = repo / "results" / ("backtest_v2.json" if v2 else "backtest.json")
    if results_path.exists():
        sys.exit(f"refusing to run: {results_path.name} exists. Rerun only with a logged model change.")
    if v2 and not args.reason:
        sys.exit("refusing to run v2 without --reason (it is post-hoc and must be logged)")
    config = tomllib.loads((repo / FILE).read_text())
    result = run_all(config, lap1=v2)
    if v2:
        compare_report(json.loads((repo / "results" / "backtest.json").read_text()), result)
    else:
        report(result, config)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    label = "v2, post-hoc, not pre-registered" if v2 else "v1, pre-registered"
    reason = args.reason or "first run"
    results_path.parent.mkdir(exist_ok=True)
    results_path.write_text(json.dumps({**info, "run_at": now, "variant": label, "reason": reason, **result}))
    with (results_path.parent / "run_log.md").open("a") as log:
        log.write(f"- {now} code {info['head'][:7]} config {info['config_commit'][:7]} [{label}]: {reason}\n")


if __name__ == "__main__":
    main()
