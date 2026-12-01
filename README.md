# Pit Critic

A tyre-strategy simulator and optimizer for 2025 Formula 1 races. Pick a race and driver, see the strategy the team
actually ran, set your own pit plan, and compare the predicted race time with the real one and with the fastest plan a
dynamic-programming optimizer finds under the same model.

Author: Sindhu Sannabhadti (solo project).

## Headline result

The pre-registered held-out backtest **failed**. Thresholds were committed in `backtest_threshold.toml` before any
backtest code existed, then the backtest was run once:

| Gated race | Median held-out error (limit) | Worst driver (cap 25 s) | Result |
|---|---|---|---|
| Suzuka | 9.86 s (10.0 s) | 17.7 s | pass |
| Monza | 9.40 s (10.0 s) | 26.0 s | fail (worst driver) |
| Shanghai | 11.10 s (9.558 s) | 21.6 s | fail (median) |

All three had to pass, so the verdict is FAIL. A post-hoc lap-1 penalty (labelled "v2", chosen after seeing v1)
removes most of the systematic bias, but it does not change the verdict. Full numbers, the written prediction for v2 and
how it scored, and process errors are in `results/run_log.md`. The model is good enough to compare compound and
stop-count choices, not to pick the exact lap to pit.

## Run it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12. No network is needed: every data file is cached in `data/`.

```
uv sync
uv run python -m pitcritic.app          # then open http://127.0.0.1:8000
uv run pytest                           # about a minute
```

The browser tests skip themselves unless Chromium can launch. To enable them: `uv run playwright install chromium`
(on a bare Linux box you may also need the system libraries it names).

## How it works

1. **Data.** `openf1.py` loads laps, tyre stints, pit stops, race-control messages and official results from
   [OpenF1](https://openf1.org) into `data/openf1/` (committed, so the demo is offline). FastF1 was the planned source,
   but since v3.9 it needs an F1TV login. `handcheck.py` cross-checks OpenF1 against Jolpica-F1 (`data/jolpica/`).
2. **Cleaning and fit** (`fit.py`). A lap is clean if it is not lap 1, an in/out lap, a safety-car/VSC lap (or the lap
   after), on a wet compound, or over 107% of the fastest clean lap. A regression gives each compound a base pace and a
   linear wear rate per lap of tyre age, plus one shared per-lap slope (fuel burn and track evolution) and a pace offset
   per driver. Pit loss is the median extra time on a stop's in and out laps.
3. **Simulator** (`model.py`). Race time = sum of modelled lap times + pit loss per stop (+ optional lap-1 penalty).
   Real strategies are simulated with their real starting tyre ages and are never passed through the legality rules.
4. **Optimizer** (`optimize.py`). Dynamic programming over (laps done, compound, tyre age, compounds used, stops).
   Rules: at least two dry compounds, stints of at least 5 laps, at most 3 stops.
5. **Checks.**
   - The DP matches an independent brute-force enumerator on 60 cases (random linear models and random lap-time tables,
     five rule sets), and the check is shown to catch an injected off-by-one tyre age (`tests/test_optimizer.py`).
   - The held-out backtest (`backtest.py`) fits on half the drivers and predicts the rest, over 20 seeded splits.
   - `tests/test_leakage.py` shows that rewriting a held-out driver's laps does not change a training fit.
   - `backtest.py` refuses to run unless the toml is committed and unmodified (`prereg.py`, `tests/test_prereg.py`).
   - `results/hand_check.md` compares drivers against Jolpica-F1.

## What the UI shows

Race and driver pickers, a stint chart of every finisher, pit-lap sliders with a live lap-time chart, an optimizer button,
and a results table (real vs your plan vs optimizer vs official). Status chips and notes state the backtest verdict for
the race, which drivers were outside the backtest, and whether a safety car makes the green-flag model blind.
Seven races are unavailable (their stint data contradicts their pit records, or pit loss cannot be measured); the page
lists them and why.

## Limits and caveats

- **Backtest scope.** Only Suzuka, Monza and Shanghai were gated (the bottom of the proposal's 3 to 5). Races beyond the
  seven examined were not screened against the owner's selection criteria. Races with safety-car or VSC laps were excluded
  from the gate: the simulator only knows green-flag lap times.
- **Post-hoc, not pre-registered, not backtested:** the lap-1 penalty and the UI's safety-car time correction. Both are
  display options and are labelled as such.
- **"vs official" in the UI is in-sample** (fitted on the same race), so it flatters the model.
- The lap-1 penalty is a field-wide constant; real lap-1 loss grows with grid position, so it overshoots front-row drivers.
- Driver nationalities for the flags are typed by hand (OpenF1 has none). Flags are simple SVG approximations.
- The optimizer can recommend stints longer than anyone ran; the UI warns when it does.

## Fonts

The UI uses Titillium Web (SIL Open Font License, bundled in `src/pitcritic/static/fonts/`). Titles use Formula1 Display
Bold if it exists at `src/pitcritic/static/fonts/local/Formula1-Bold.ttf`; that folder is git-ignored because the font is
copyrighted and not redistributable. Without it the titles fall back to Titillium Web.

## Layout

```
backtest_threshold.toml   pre-registered criteria, scope, exclusions (committed before any backtest)
results/                  v1 (pre-registered) and v2 (post-hoc) results, run log, hand check
data/openf1, data/jolpica cached fixtures
src/pitcritic/            openf1, fit, model, optimize, population, backtest, prereg, webapi, app, static/
tests/                    optimizer oracle, leakage, pre-registration guard, backtest, web API, browser smoke tests
```
