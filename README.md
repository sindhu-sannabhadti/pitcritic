# Pit Critic

A tyre-strategy simulator and optimizer for 2025 Formula 1 races. I built it because I keep thinking "they should have
pitched earlier" after a race, and I wanted to test whether I could do better. You pick a race and driver, see the strategy
the team actually ran, set your own pit plan, and compare the predicted race time with the real one and with the fastest
plan a dynamic-programming optimizer finds under the same model.

Sindhu Sannabhadti (solo project). I directed the work and made the model, scope and threshold decisions; the code was
written with Claude Code, and the agent log (what I accepted, corrected and rejected, with commit links) is in
`results/agent_log.md`.

## Headline result

The pre-registered held-out backtest **failed**. I committed the thresholds in `backtest_threshold.toml` before any
backtest code existed, then ran the backtest once:

| Gated race | Median held-out error (limit) | Worst driver (cap 25 s) | Result |
|---|---|---|---|
| Suzuka | 9.86 s (10.0 s) | 17.7 s | pass, narrowly |
| Monza | 9.40 s (10.0 s) | 26.0 s | fail: 26.0 s vs a 25 s cap, driven by one driver |
| Shanghai | 11.10 s (9.558 s) | 21.6 s | fail (median) |

All three had to pass, so the verdict is FAIL. What the numbers do and do not show:

- **The backtest did not show that the model can rank strategies.** Its errors (a median of about 9 to 11 s) are comparable
  to the 1-stop vs 2-stop gaps it would need to resolve (Suzuka 13.8 s, Monza 20.9 s, Shanghai 9.6 s), and at Shanghai the
  median error is larger than the gap. Treat the tool as a way to explore tyre-strategy trade-offs, not as advice.
- **At Suzuka and Monza the error is mostly one consistent bias.** Predicted times were faster than official for 96% (Suzuka)
  and 98% (Monza) of held-out predictions, by a median of about 9 to 10 s. Shanghai is different: the median bias is
  about 8 s, but only 62% of its predictions are too fast, and a few drivers (#1, #31, #87) are predicted 13 to 29 s too slow.
- **Suzuka's pass is marginal** (9.86 s against a 10 s limit).
- **Monza's failure is one driver.** #22 was held out in 10 splits and was between 25 and 32 s too fast in every one of them.
- **The lap-1 fix explains about two-thirds of the bias.** Lap 1 is about 6 to 7 s slower than a normal lap and the original
  model ignored that. A lap-1 penalty ("v2") removes about 63 to 69% of the median bias, and all three races would have passed with
  it. But I chose it after seeing v1 fail, so it is evidence about why v1 failed, not a pass.

Full numbers, my written prediction for v2 and how it scored (seven of nine ranges held, one sentence of mine was wrong), and
the process errors are in `results/run_log.md`.

### Checking that the pre-registration is real

The order of events can be checked in git:

```
git log --follow --format='%h %ad %s' -- backtest_threshold.toml
git merge-base --is-ancestor 983bf89 3f986c4 && git merge-base --is-ancestor c2c2931 3f986c4 && echo ok
```

- `983bf89`: thresholds, scope, exclusions and seeds first committed.
- `c2c2931`: one later edit, made before any backtest code or run. It changed the held-out pace estimate from the mean to the
  median of first-stint residuals, added the 5-clean-lap minimum, and added the screening note and run-once policy.
- `3f986c4`: the commit that first adds `backtest.py`. The one run is recorded in `5cd0196`.

`backtest.py` also refuses to run unless the toml is committed and unmodified (`prereg.py`, `tests/test_prereg.py`).
Commit timestamps are set locally, so the ancestry check, not the dates, is the evidence.

### Evidence the backtest can catch a real failure

Before running anything I wrote down that Interlagos (4 safety-car and 2 VSC laps) should be under-predicted by about
205 s, because the simulator cannot see time lost behind a safety car. The backtest gave a median error of −210.8 s.
The safety-car time correction in the UI is **not** validation of anything: it is computed from the same race it is
then scored on, so it is a display aid only.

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

- **Backtest scope.** Only Suzuka, Monza and Shanghai were gated (the bottom of my proposal's 3 to 5), and they are not
  equally strong. Monza has only 9 eligible drivers, so each split scores just 4; it would not have met my own later criterion
  of at least 12 eligible drivers, and I gated it because I had chosen it before writing that criterion. Suzuka scores 8 drivers
  per split and Shanghai 6. I did not screen the other races against my selection criteria. Races with safety-car or VSC laps
  were excluded from the gate because the simulator only knows green-flag lap times.
- **Post-hoc, not pre-registered:** the lap-1 penalty (v2) and the UI's safety-car time correction. Neither is validated: v2 was
  chosen after v1 failed, and the safety-car correction was never backtested. Both are labelled as such in the UI.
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
