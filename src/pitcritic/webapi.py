"""What-if and optimizer logic behind the web UI. Pure functions over the cached OpenF1 fixtures.

The UI model is fitted on ALL laps of the chosen race, so its "predicted vs official" numbers are
in-sample. They are not the held-out backtest (see results/).
"""

import json
import math
import statistics
import tomllib
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from pitcritic import openf1
from pitcritic.audit import WET, neutralised_laps
from pitcritic.fit import Fit, _structural_clean, _tidy, fit_race, lap1_penalty
from pitcritic.model import Model, Rules, Strategy, is_legal, simulate_race
from pitcritic.official import Official, official_results
from pitcritic.optimize import dp_optimize
from pitcritic.strategy import InconsistentStints, real_start_ages, real_strategies

YEAR = 2025
RULES = {"min_stint": 5, "max_stops": 3, "require_two_compounds": True}
NEUTRAL_UNRELIABLE = 0.0  # any safety-car/VSC lap makes the green-flag model unreliable
CONFIG = tomllib.loads((Path(__file__).resolve().parents[2] / "backtest_threshold.toml").read_text())
ROLE = {r["name"]: tier for tier in ("gated_race", "reported_race", "expected_failure") for r in CONFIG[tier]}
RESULTS = Path(__file__).resolve().parents[2] / "results"
RACE_TOML = {r["name"]: r for tier in ("gated_race", "reported_race", "expected_failure") for r in CONFIG[tier]}
TOML_NAME = {r["session_key"]: r["name"] for r in RACE_TOML.values()}
METHOD = "first_stint_median"
ROLE_LABEL = {"gated_race": "counts toward the backtest verdict", "reported_race": "backtest: reported only",
              "expected_failure": "backtest: expected to fail (safety cars)"}


# OpenF1 has no nationality (country_code is null for every 2025 driver), so this is typed by hand.
COUNTRY = {
    "ALB": "THA", "ALO": "ESP", "ANT": "ITA", "BEA": "GBR", "BOR": "BRA", "COL": "ARG", "DOO": "AUS",
    "GAS": "FRA", "HAD": "FRA", "HAM": "GBR", "HUL": "GER", "LAW": "NZL", "LEC": "MON", "NOR": "GBR",
    "OCO": "FRA", "PIA": "AUS", "RUS": "GBR", "SAI": "ESP", "STR": "CAN", "TSU": "JPN", "VER": "NED",
}


class UserError(ValueError):
    pass


@cache
def _results(name: str) -> dict | None:
    path = RESULTS / name
    return json.loads(path.read_text()) if path.exists() else None


def backtest_info(race_name: str) -> dict | None:
    """Pre-registered v1 and post-hoc v2 held-out results for a race, from the committed results files."""
    v1, v2 = _results("backtest.json"), _results("backtest_v2.json")
    if v1 is None or race_name not in v1["races"]:
        return None
    tier = v1["races"][race_name]["tier"]
    limit = v1["races"][race_name]["limit_s"]
    worst_cap = CONFIG["pass_rule"]["worst_driver_s"]
    out = {"tier": ROLE_LABEL[tier], "gated": tier == "gated_race", "limit_s": limit, "worst_cap_s": worst_cap,
           "overall_v1_verdict": "PASS" if v1["gated_verdict_pass"] else "FAIL"}
    for label, res in (("v1", v1), ("v2", v2)):
        if res is not None:
            sm = res["races"][race_name]["summary"][METHOD]
            out[label] = {"median": sm["median_of_split_medians"], "worst": sm["median_of_split_worst"],
                          "passes_median": sm["passes_median"], "passes_worst": sm["passes_worst"]}
    return out


def backtest_driver(race_name: str, driver: str, official_driver_numbers: set[str]) -> dict | None:
    """Was this driver in the backtest population, and if so their pooled held-out error (predicted - official)."""
    cfg = RACE_TOML.get(race_name)
    if cfg is None:
        return None
    if driver in cfg["population"]:
        out = {"in_backtest": True}
        for label, name in (("v1", "backtest.json"), ("v2", "backtest_v2.json")):
            res = _results(name)
            if res is not None:
                pd = res["races"][race_name]["summary"][METHOD]["per_driver"][driver]
                out[label] = {"median_signed": pd["median_signed"], "median_abs": pd["median_abs"], "n_splits": pd["n_splits"]}
        return out
    if driver in cfg["excluded_penalised"]:
        reason = "time penalty in the official result"
    elif driver in cfg["excluded_no_fitted_curve"]:
        reason = "ran " + ", ".join(c.lower() for c in cfg["excluded_no_fitted_curve"][driver]) + " tyres: too few clean laps to fit a curve"
    elif driver in cfg["excluded_few_calibration_laps"]:
        reason = "too few clean first-stint laps to calibrate pace"
    else:
        reason = "not in the backtest population"
    return {"in_backtest": False, "reason": reason}


def _rules(r: "RaceData") -> Rules:
    return Rules(compounds=tuple(r.fit.model.base), min_stint=RULES["min_stint"], max_stops=RULES["max_stops"],
                 require_two_compounds=RULES["require_two_compounds"])


def neutral_time_cost(key: int, n_laps: int, sc: set[int], vsc: set[int]) -> float:
    """Seconds every driver loses over safety-car/VSC laps (and the restart lap) vs a typical green lap.

    The field-median lap time minus the median green lap, summed over those laps. The green-flag model
    cannot see this time. It ignores that stops are cheaper under a safety car.
    """
    flagged = {k for k in (sc | vsc) | {lap + 1 for lap in sc | vsc} if k <= n_laps}
    if not flagged:
        return 0.0
    by_lap = defaultdict(list)
    for lap in openf1.load(key, "laps"):
        if lap["lap_duration"]:
            by_lap[lap["lap_number"]].append(lap["lap_duration"])
    med = {k: statistics.median(v) for k, v in by_lap.items() if len(v) >= 8 and 1 < k <= n_laps}
    typical = statistics.median(v for k, v in med.items() if k not in flagged)
    return float(sum(med[k] - typical for k in flagged if k in med))


@dataclass
class RaceData:
    key: int
    name: str
    laps: int
    sc: set[int]
    vsc: set[int]
    wet: bool
    official: dict[str, Official]
    strategies: dict[str, Strategy]
    start_ages: dict[str, tuple]
    fit: Fit
    penalty: float
    drivers: dict[str, dict]
    lap_rows: dict[str, list]
    neutral_cost: float


def _sessions() -> dict[int, dict]:
    return {s["session_key"]: s for s in openf1.race_sessions(YEAR)}


def races_summary() -> list[dict]:
    out = []
    for i, s in enumerate(sorted(_sessions().values(), key=lambda s: s["date_start"]), 1):
        sk, name = s["session_key"], s["circuit_short_name"]
        item = {"key": sk, "round": i, "name": name, "usable": True, "notes": []}
        try:
            official = official_results(sk)
            real_strategies(sk)
            laps = max(o.laps for o in official)
            sc, vsc, reds = neutralised_laps(openf1.load(sk, "race_control"), laps)
        except InconsistentStints:
            item.update(usable=False, notes=["unavailable: tyre-stint data contradicts pit-stop records"])
        except ValueError:
            item.update(usable=False, notes=["unavailable: no usable official results"])
        else:
            frac = len(sc | vsc) / laps
            if frac > NEUTRAL_UNRELIABLE:
                item["notes"].append(f"{len(sc | vsc)} safety-car/VSC laps (time added back; pit advice indicative only)")
            if any(x["compound"] in WET for x in openf1.load(sk, "stints")):
                item["notes"].append("wet running: advice unreliable")
            if reds:
                item["notes"].append("red flag")
            if sk in TOML_NAME:
                item["notes"].append(ROLE_LABEL[ROLE[TOML_NAME[sk]]])
            try:
                race(sk)
            except (UserError, ValueError) as e:
                item.update(usable=False, notes=[f"unavailable: {e}"])
        out.append(item)
    return out


@cache
def race(key: int) -> RaceData:
    sess = _sessions().get(key)
    if sess is None:
        raise UserError(f"unknown race {key}")
    official = {o.driver: o for o in official_results(key)}
    if not official:
        raise UserError("no usable official results for this race")
    strategies, ages = real_strategies(key), real_start_ages(key)
    df, pits, neutral = _tidy(key)
    fit = fit_race(key)
    if math.isnan(fit.model.pit_loss):
        raise UserError("pit loss could not be measured (no dry-tyre stops to learn from)")
    try:
        penalty = lap1_penalty(df, pits, neutral, set(fit.model.driver_offsets))
    except ValueError:
        penalty = 0.0
    laps = max(o.laps for o in official.values())
    sc, vsc, _ = neutralised_laps(openf1.load(key, "race_control"), laps)
    info = {str(d["driver_number"]): d for d in openf1.load(key, "drivers")}
    pit_related = {(str(p["driver_number"]), lap) for p in pits for lap in (p["lap_number"], p["lap_number"] + 1)}
    clean = {(d, lap) for d, lap in zip(*(_structural_clean(df, pits, neutral)[c] for c in ("driver", "lap")), strict=True)}
    lap_rows = {}
    for d in official:
        rows = df[df["driver"] == d].sort_values("lap")
        kinds = []
        for lap in rows["lap"]:
            lap = int(lap)
            kinds.append(2 if lap in sc | vsc else 1 if (d, lap) in pit_related or lap == 1 else 0 if (d, lap) in clean else 1)
        lap_rows[d] = [[int(lap), round(float(t), 3), c, k] for lap, t, c, k in
                       zip(rows["lap"], rows["time"], rows["compound"], kinds, strict=True)]
    drivers = {
        d: {
            "acronym": info.get(d, {}).get("name_acronym", d),
            "name": (info.get(d, {}).get("full_name") or d).title(),
            "team": info.get(d, {}).get("team_name", ""),
            "colour": "#" + (info.get(d, {}).get("team_colour") or "888888"),
            "country": COUNTRY.get(info.get(d, {}).get("name_acronym", ""), ""),
        }
        for d in official
    }
    return RaceData(key, sess["circuit_short_name"], laps, sc, vsc, any(x["compound"] in WET for x in openf1.load(key, "stints")),
                    official, strategies, ages, fit, penalty, drivers, lap_rows,
                    neutral_time_cost(key, laps, sc, vsc))


def _model_for(r: RaceData, driver: str, lap1: bool) -> Model:
    if driver not in r.official:
        raise UserError(f"driver {driver} has no official time in this race")
    if driver not in r.fit.model.driver_offsets:
        raise UserError(f"driver {driver} has too few clean laps to estimate pace")
    return replace(r.fit.model.for_driver(driver), lap1_penalty=r.penalty if lap1 else 0.0)


def unsupported(r: RaceData, driver: str) -> str | None:
    missing = {c for c, _ in r.strategies[driver]} - set(r.fit.model.base)
    if missing:
        return f"no fitted curve for {', '.join(sorted(missing))} (too few clean laps)"
    if driver not in r.fit.model.driver_offsets:
        return "too few clean laps to estimate this driver's pace"
    return None


def extrapolation_warnings(r: RaceData, strategy: Strategy) -> list[str]:
    """Stints longer than anyone actually ran that compound in this race: the fitted curve is extrapolating."""
    longest: dict[str, int] = {}
    for strat in r.strategies.values():
        for c, n in strat:
            longest[c] = max(longest.get(c, 0), n)
    return [
        f"{c.lower()} for {n} laps, but " + (f"nobody ran {c.lower()} for more than {longest[c]} laps" if c in longest else f"nobody ran {c.lower()}")
        + " in this race, so this relies on extrapolating the tyre curve"
        for c, n in strategy if n > longest.get(c, 0)
    ]


def plan_laps(model: Model, strategy: Strategy, start_ages: tuple[int, ...] | None = None) -> list[list]:
    """Model lap times [[lap, seconds, compound]], lap-1 penalty included."""
    out, lap = [], 0
    for i, (compound, n) in enumerate(strategy):
        used = start_ages[i] if start_ages else 0
        for age in range(used + 1, used + n + 1):
            lap += 1
            t = model.lap_time(lap, compound, age) + (model.lap1_penalty if lap == 1 else 0.0)
            out.append([lap, round(t, 3), compound])
    return out


def race_detail(key: int) -> dict:
    r = race(key)
    m = r.fit.model
    drivers = []
    for d, o in sorted(r.official.items(), key=lambda kv: kv[1].time):
        reason = unsupported(r, d)
        entry = {"number": d, **r.drivers[d], "backtest": backtest_driver(TOML_NAME.get(key, ""), d, set(r.official)), "official": o.time, "penalised": o.penalised,
                 "strategy": r.strategies[d], "start_ages": r.start_ages[d], "unsupported": reason,
                 "laps": r.lap_rows[d]}
        if reason is None:
            for lap1, label in ((True, "predicted_lap1"), (False, "predicted")):
                entry[label] = simulate_race(_model_for(r, d, lap1), r.strategies[d], r.start_ages[d])
        drivers.append(entry)
    frac = len(r.sc | r.vsc) / r.laps
    return {
        "key": key, "name": r.name, "laps": r.laps, "compounds": list(m.base), "pit_loss": m.pit_loss,
        "lap1_penalty": r.penalty, "neutral_laps": sorted(r.sc | r.vsc), "neutral_cost": r.neutral_cost, "wet": r.wet,
        "unreliable": frac > NEUTRAL_UNRELIABLE or r.wet, "role": ROLE_LABEL.get(ROLE.get(TOML_NAME.get(key, ""), ""), ""),
        "rules": RULES, "base": m.base, "deg": m.deg, "drivers": drivers,
        "backtest": backtest_info(TOML_NAME.get(key, "")), "track": track(key),
    }


def track(key: int) -> list[list[int]] | None:
    path = openf1.DATA / str(key) / "track.json"
    return json.loads(path.read_text()) if path.exists() else None


def parse_plan(text: str) -> Strategy:
    try:
        return tuple((c.upper(), int(n)) for c, n in (part.split(":") for part in text.split(",")))
    except ValueError as e:
        raise UserError("plan must look like MEDIUM:23,HARD:30") from e


def _check_plan(r: RaceData, strategy: Strategy) -> None:
    if sum(n for _, n in strategy) != r.laps or any(n < 1 for _, n in strategy):
        raise UserError(f"stints must be at least 1 lap and add up to {r.laps} laps")
    bad = {c for c, _ in strategy} - set(r.fit.model.base)
    if bad:
        raise UserError(f"no fitted curve for {', '.join(sorted(bad))}")


def simulate(key: int, driver: str, plan: str, lap1: bool = True) -> dict:
    r = race(key)
    strategy = parse_plan(plan)
    _check_plan(r, strategy)
    model = _model_for(r, driver, lap1)
    rules = _rules(r)
    return {"total": simulate_race(model, strategy), "laps": plan_laps(model, strategy),
            "pit_laps": [sum(n for _, n in strategy[: i + 1]) for i in range(len(strategy) - 1)],
            "within_optimizer_rules": is_legal(strategy, r.laps, rules),
            "warnings": extrapolation_warnings(r, strategy)}


def optimize(key: int, driver: str, lap1: bool = True) -> dict:
    r = race(key)
    model = _model_for(r, driver, lap1)
    rules = _rules(r)
    _, plan = dp_optimize(model, r.laps, rules)
    return {"plan": plan, "total": simulate_race(model, plan), "laps": plan_laps(model, plan),
            "pit_laps": [sum(n for _, n in plan[: i + 1]) for i in range(len(plan) - 1)],
            "warnings": extrapolation_warnings(r, plan)}
