"""What-if and optimizer logic behind the web UI. Pure functions over the cached OpenF1 fixtures.

The UI model is fitted on ALL laps of the chosen race, so its "predicted vs official" numbers are
in-sample. They are not the held-out backtest (see results/).
"""

import tomllib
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
NEUTRAL_UNRELIABLE = 0.10
CONFIG = tomllib.loads((Path(__file__).resolve().parents[2] / "backtest_threshold.toml").read_text())
ROLE = {r["name"]: tier for tier in ("gated_race", "reported_race", "expected_failure") for r in CONFIG[tier]}
ROLE_LABEL = {"gated_race": "gated in the backtest", "reported_race": "backtest: reported, not gated",
              "expected_failure": "backtest: expected failure"}


class UserError(ValueError):
    pass


def _rules(r: "RaceData") -> Rules:
    return Rules(compounds=tuple(r.fit.model.base), min_stint=RULES["min_stint"], max_stops=RULES["max_stops"],
                 require_two_compounds=RULES["require_two_compounds"])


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
            item.update(usable=False, notes=["OpenF1 stint data disagrees with pit records"])
        except ValueError:
            item.update(usable=False, notes=["no usable official results"])
        else:
            frac = len(sc | vsc) / laps
            if frac > NEUTRAL_UNRELIABLE:
                item["notes"].append(f"{len(sc | vsc)} safety-car/VSC laps: advice unreliable")
            if any(x["compound"] in WET for x in openf1.load(sk, "stints")):
                item["notes"].append("wet running: advice unreliable")
            if reds:
                item["notes"].append("red flag")
            if name in ROLE:
                item["notes"].append(ROLE_LABEL[ROLE[name]])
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
    drivers = {d: {"acronym": info.get(d, {}).get("name_acronym", d), "team": info.get(d, {}).get("team_name", "")}
               for d in official}
    return RaceData(key, sess["circuit_short_name"], laps, sc, vsc, any(x["compound"] in WET for x in openf1.load(key, "stints")),
                    official, strategies, ages, fit, penalty, drivers, lap_rows)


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
        entry = {"number": d, **r.drivers[d], "official": o.time, "penalised": o.penalised,
                 "strategy": r.strategies[d], "start_ages": r.start_ages[d], "unsupported": reason,
                 "laps": r.lap_rows[d]}
        if reason is None:
            for lap1, label in ((True, "predicted_lap1"), (False, "predicted")):
                entry[label] = simulate_race(_model_for(r, d, lap1), r.strategies[d], r.start_ages[d])
        drivers.append(entry)
    frac = len(r.sc | r.vsc) / r.laps
    return {
        "key": key, "name": r.name, "laps": r.laps, "compounds": list(m.base), "pit_loss": m.pit_loss,
        "lap1_penalty": r.penalty, "neutral_laps": sorted(r.sc | r.vsc), "wet": r.wet,
        "unreliable": frac > NEUTRAL_UNRELIABLE or r.wet, "role": ROLE_LABEL.get(ROLE.get(r.name, ""), ""),
        "rules": RULES, "base": m.base, "deg": m.deg, "drivers": drivers,
    }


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
            "within_optimizer_rules": is_legal(strategy, r.laps, rules)}


def optimize(key: int, driver: str, lap1: bool = True) -> dict:
    r = race(key)
    model = _model_for(r, driver, lap1)
    rules = _rules(r)
    _, plan = dp_optimize(model, r.laps, rules)
    return {"plan": plan, "total": simulate_race(model, plan), "laps": plan_laps(model, plan),
            "pit_laps": [sum(n for _, n in plan[: i + 1]) for i in range(len(plan) - 1)]}
