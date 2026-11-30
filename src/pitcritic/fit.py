"""Fit the lap-time model for one race from cached OpenF1 data.

Clean-lap policy (placeholder defaults; the project owner decides these):
  - drop lap 1, in-laps, out-laps, SC/VSC laps and the lap after, wet compounds,
  - drop laps slower than SLOW_LIMIT x the race's fastest clean lap,
  - drop compounds with fewer than MIN_COMPOUND_LAPS clean laps.
"""

import statistics
from dataclasses import dataclass

import numpy as np
import pandas as pd

from pitcritic import openf1
from pitcritic.audit import neutralised_laps
from pitcritic.model import Model

DRY = ("SOFT", "MEDIUM", "HARD")
SLOW_LIMIT = 1.07
MIN_COMPOUND_LAPS = 30


@dataclass
class Fit:
    model: Model
    n_laps_used: int
    resid_std: float
    pit_loss_n: int


def _tidy(session_key: int) -> tuple[pd.DataFrame, list[dict], set[int]]:
    laps = pd.DataFrame(openf1.load(session_key, "laps"))
    stints = openf1.load(session_key, "stints")
    last_lap = max(r["number_of_laps"] or 0 for r in openf1.load(session_key, "session_result"))
    sc, vsc, _ = neutralised_laps(openf1.load(session_key, "race_control"), last_lap)
    neutral = sc | vsc | {n + 1 for n in sc | vsc}

    rows = []
    for s in stints:
        for lap in range(s["lap_start"], s["lap_end"] + 1):
            age = s["tyre_age_at_start"] + lap - s["lap_start"] + 1
            rows.append((str(s["driver_number"]), lap, s["compound"], age, s["stint_number"]))
    tyre = pd.DataFrame(rows, columns=["driver", "lap", "compound", "age", "stint"])
    laps = laps.rename(columns={"driver_number": "driver", "lap_number": "lap", "lap_duration": "time"})
    laps["driver"] = laps["driver"].astype(str)
    df = laps[["driver", "lap", "time", "is_pit_out_lap"]].merge(tyre, on=["driver", "lap"], how="inner")
    return df.dropna(subset=["time"]), openf1.load(session_key, "pit"), neutral


def _pit_laps(pits: list[dict]) -> set[tuple[str, int]]:
    return {(str(p["driver_number"]), p["lap_number"]) for p in pits}


def _structural_clean(df: pd.DataFrame, pits: list[dict], neutral: set[int]) -> pd.DataFrame:
    """Laps that are structurally clean: not lap 1, in/out, neutralised, or on a non-dry compound."""
    in_laps = _pit_laps(pits)
    out_laps = {(d, lap + 1) for d, lap in in_laps}
    pit_related = np.array([m in in_laps or m in out_laps for m in zip(df["driver"], df["lap"], strict=True)])
    ok = (
        (df["lap"] > 1) & ~pit_related & ~df["is_pit_out_lap"].fillna(False).astype(bool)
        & ~df["lap"].isin(neutral) & df["compound"].isin(DRY)
    )
    return df[ok]


def _clean_laps(df: pd.DataFrame, pits: list[dict], neutral: set[int], drivers: set[str] | None) -> pd.DataFrame:
    """Clean laps of `drivers` (default all). The slow-lap reference uses only those drivers' laps."""
    clean = _structural_clean(df, pits, neutral)
    if drivers is not None:
        clean = clean[clean["driver"].isin(drivers)]
    return clean[clean["time"] <= SLOW_LIMIT * clean["time"].min()]


def first_stint_laps(df: pd.DataFrame, pits: list[dict], neutral: set[int], driver: str) -> pd.DataFrame:
    """Structurally clean laps of the driver's first stint only (no slow-lap cut)."""
    clean = _structural_clean(df, pits, neutral)
    return clean[(clean["driver"] == driver) & (clean["stint"] == 1)]


def calibration_laps(
    df: pd.DataFrame, pits: list[dict], neutral: set[int], train: set[str], driver: str
) -> pd.DataFrame:
    """A held-out driver's clean first-stint laps. The 107% reference comes from `train` drivers only."""
    reference = _structural_clean(df, pits, neutral).pipe(lambda c: c[c["driver"].isin(train)])["time"].min()
    laps = first_stint_laps(df, pits, neutral, driver)
    return laps[laps["time"] <= SLOW_LIMIT * reference]


def first_stint_offset(model: Model, laps: pd.DataFrame, how: str = "median") -> float:
    """Pace offset of a driver relative to the fitted (offset-free) curves: median or mean residual."""
    resid = [
        t - model.lap_time(int(lap), c, int(age))
        for t, lap, c, age in zip(laps["time"], laps["lap"], laps["compound"], laps["age"], strict=True)
    ]
    return float(np.median(resid) if how == "median" else np.mean(resid))


def clean_laps(session_key: int, drivers: set[str] | None = None) -> pd.DataFrame:
    df, pits, neutral = _tidy(session_key)
    return _clean_laps(df, pits, neutral, drivers)


def fitted_compounds(clean: pd.DataFrame) -> list[str]:
    """Compounds with enough clean laps to get their own degradation curve."""
    counts = clean["compound"].value_counts()
    return [c for c in DRY if counts.get(c, 0) >= MIN_COMPOUND_LAPS]


def fit_race(session_key: int, drivers: set[str] | None = None) -> Fit:
    """Fit on `drivers` only (default: all), so the held-out drivers can be predicted fairly."""
    df, pits, neutral = _tidy(session_key)
    in_laps = _pit_laps(pits)
    clean = _clean_laps(df, pits, neutral, drivers)
    comps = fitted_compounds(clean)
    clean = clean[clean["compound"].isin(comps)]
    drv = sorted(clean["driver"].unique())

    cols = [(clean["compound"] == c).astype(float) for c in comps]
    cols += [(clean["compound"] == c) * clean["age"].astype(float) for c in comps]
    cols.append(clean["lap"].astype(float))
    cols += [(clean["driver"] == d).astype(float) for d in drv[1:]]
    X = np.column_stack(cols)
    y = clean["time"].to_numpy()
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta

    k = len(comps)
    dummies = np.concatenate([[0.0], beta[2 * k + 1:]])
    shift = dummies.mean()
    model = Model(
        base={c: float(beta[i] + shift) for i, c in enumerate(comps)},
        deg={c: float(beta[k + i]) for i, c in enumerate(comps)},
        fuel=float(beta[2 * k]),
        pit_loss=0.0,
        driver_offsets={d: float(v - shift) for d, v in zip(drv, dummies, strict=True)},
    )
    pit_loss, n_pit = _pit_loss(df, in_laps, neutral, model)
    return Fit(
        model=Model(**{**model.__dict__, "pit_loss": pit_loss}),
        n_laps_used=len(clean),
        resid_std=float(resid.std()),
        pit_loss_n=n_pit,
    )


def _pit_loss(df: pd.DataFrame, in_laps: set, neutral: set[int], model: Model) -> tuple[float, int]:
    """Median excess of (in-lap + out-lap) over what the model predicts without a stop."""
    by = df.set_index(["driver", "lap"])
    excess = []
    for d, lap in in_laps:
        if d not in model.driver_offsets or {lap, lap + 1} & neutral:
            continue
        if (d, lap) not in by.index or (d, lap + 1) not in by.index:
            continue
        a, b = by.loc[(d, lap)], by.loc[(d, lap + 1)]
        if a["compound"] not in model.base or b["compound"] not in model.base:
            continue
        m = model.for_driver(d)
        pred = m.lap_time(lap, a["compound"], int(a["age"])) + m.lap_time(lap + 1, b["compound"], int(b["age"]))
        excess.append(float(a["time"] + b["time"] - pred))
    return (statistics.median(excess) if excess else float("nan")), len(excess)


def lap1_penalty(df: pd.DataFrame, pits: list[dict], neutral: set[int], train: set[str]) -> float:
    """Median over `train` drivers of (lap-1 time - that driver's median clean first-stint lap)."""
    excess = []
    for d in sorted(train, key=int):
        lap1 = df[(df["driver"] == d) & (df["lap"] == 1)]["time"]
        first = calibration_laps(df, pits, neutral, train, d)["time"]
        if len(lap1) and len(first):
            excess.append(float(lap1.iloc[0] - first.median()))
    if not excess:
        raise ValueError("no training driver has both a lap-1 time and clean first-stint laps")
    return float(np.median(excess))
