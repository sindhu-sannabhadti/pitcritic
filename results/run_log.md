- 2026-11-30T05:55:10+00:00 code 3f986c4 config c2c2931: first run

## v2: post-hoc, not pre-registered (one exploratory rerun, approved by the owner after v1 failed)

**The pre-registered result is v1 and it is FAIL.** v1 ran once at code 3f986c4 against the toml committed in c2c2931
(Suzuka pass; Monza passes the median 9.40 s but fails the worst-driver cap, 25.97 s vs 25; Shanghai fails the
median, 11.10 s vs 9.558). v1 stays the headline and is not edited. v2 does not change the verdict; it is
evidence about why v1 failed.

**Reason.** v1 shows a systematic bias of about -8 to -10 s, and lap 1 is about 6 to 7 s slower than a normal lap,
which the simulator ignores (the fit drops lap 1, the simulator treats it as an ordinary lap).

**The one change.** Add a lap-1 penalty to the simulator, applied to every driver's first lap. It is estimated from
training drivers only, as the median over training drivers of (lap-1 time minus that driver's median clean
first-stint lap). Held-out drivers' lap-1 times must not feed it; tests/test_leakage.py is extended to check this.
Unchanged: median first-stint offset, thresholds, seeds, populations, fit policy (107% limit, 30-lap minimum,
linear form). Not done, on purpose: no fix for the Shanghai seed-8 degenerate fit, no switch to the mean offset,
no dropping Monza #22, no grid-position term, no other model change.

**Diagnostics before the rerun (v1 only, no re-scoring; src/pitcritic/diagnostics.py; components sum to each stored v1 error to 1e-6).**
- Grid dependence: lap-1 excess vs qualifying order has r = +0.97 in all three races, about +0.42 to +0.54 s per grid
  place; front-half median 3.2 to 5.4 s vs back-half 8.4 to 8.9 s; residual spread after removing grid 0.5 to 0.7 s
  vs 2.0 to 2.9 s raw. A constant penalty therefore leaves a few seconds of per-driver error that depends on grid.
  Qualifying order is only a proxy for the grid (no penalties or pit-lane starts).
- Median v1 error components (s; error = predicted - official), Suzuka / Monza / Shanghai: lap 1 not modelled
  -6.50 / -6.54 / -6.16; in/out laps plus pit-loss constant -0.58 / -0.18 / -0.56; all other laps -3.41 / -4.04 / +0.69
  (mean -5.27 / -5.00 / +6.23); official time vs lap sum +0.43 / +0.37 / +0.45.
- Pit-loss constant is not the cause: fitted 23.66 / 24.85 / 22.71 s vs median pit-lane time 23.5 / 24.5 / 22.7 s;
  realised in+out excess exceeds the constant by only +0.58 / +0.18 / +0.46 s per stop.
- The remaining few seconds after lap 1 sit in "all other laps": real laps slower than the model's clean-lap pace
  (traffic, dirty air, slow laps removed by the 107% rule). Shanghai's median bias is entirely lap 1; its failure is
  dispersion across drivers (mean "other laps" +6.2 s), not bias.
- Training-driver lap-1 penalty estimate, median over the 20 splits (range): Suzuka 6.86 (5.10-8.42), Monza 7.15
  (5.39-8.42), Shanghai 5.01 (3.19-8.36).

**Note on what v2 can show.** The penalty adds a constant to each predicted total and nothing else changes, so for every
(seed, driver) the v2 error equals the v1 error plus that split's penalty. v2 can therefore only show whether the
lap-1 omission accounts for the bias. It is not independent evidence of model skill.

**Prediction, written before the run** (v1 value in brackets):
- Bias (median over splits of the per-split median signed error): Suzuka about -3 s [-9.86] (range -2 to -4);
  Monza about -2 s [-9.40] (-1 to -3.5); Shanghai about -3.3 s [-8.30] (-1.5 to -5). Roughly 70% of the v1 bias removed.
- Median of per-split median |error|: Suzuka about 5.5 s [9.86] (4.5-7); Monza about 6 s [9.40] (4.5-8); Shanghai about
  10 s [11.10] (8-12), little or no improvement because its error is dispersion, not bias.
- Median of per-split worst |error|: Suzuka about 14 s [17.72] (11-18); Monza about 22 s [25.97] (19-25), still driven by
  #22; Shanghai about 25 s [21.60] (21-32), possibly worse than v1 because drivers with positive v1 errors (#1, #31, #87)
  are pushed further positive.
- If v2 were scored against the same thresholds (it is not): Suzuka would pass, Monza would likely pass, Shanghai would
  likely still fail the median.

## Process errors (logged at the owner's request)
- 2460b60 ("Add pre-registration guard ...") was committed with 8 failing tests: a test-fixture bug, and the commit
  was not gated on the test result. e373a3d fixed the fixture. Every commit since has been gated on a passing suite.
- c2c2931 (the toml change) intentionally preceded the code implementing it, so the guard test was red at that
  commit until 910adc5. Disclosed here for bisecting.
- 2026-11-30T06:09:45+00:00 code 55eeb8f config c2c2931 [v2, post-hoc, not pre-registered]: v2, post-hoc, not pre-registered: lap-1 penalty (training-only median); nothing else changed. See log entry above.

### v2 outcome vs the prediction written beforehand (v2 is post-hoc and carries no verdict; v1 FAIL stands)
Bias (median signed error), v1 -> v2: Suzuka -9.86 -> -3.60 (predicted about -3, range -2 to -4: inside); Monza -9.40 -> -2.92
(predicted -2, range -1 to -3.5: inside); Shanghai -8.30 -> -2.54 (predicted -3.3, range -1.5 to -5: inside). About 63% to 69% of the
v1 bias removed, close to the 70% estimate.
Median of per-split median |err|: Suzuka 9.86 -> 4.76 (predicted 5.5, range 4.5-7: inside); Monza 9.40 -> 4.13 (predicted 6, range
4.5-8: OUTSIDE, better than predicted); Shanghai 11.10 -> 8.15 (predicted 10, range 8-12: inside).
Median of per-split worst |err|: Suzuka 17.72 -> 11.11 (predicted 14, range 11-18: inside); Monza 25.97 -> 20.15 (predicted 22, range
19-25: inside); Shanghai 21.60 -> 19.51 (predicted 25, range 21-32: OUTSIDE, better than predicted).
Seven of nine predicted ranges held; both misses were in the favourable direction. The written statement that Shanghai "would likely
still fail the median" was WRONG: its v2 median is 8.15 s, below 9.558. Against the same thresholds, applied for information only, all
three gated races would pass in v2. That does not change the verdict, which is v1's: the model change was chosen after seeing v1.
Not fixed by the penalty, as expected: Monza #22 still -21.6 s; Shanghai seed 8 still 68.4 s median (degenerate fit untouched);
drivers with positive v1 errors got worse (Shanghai #1 +28.7 -> +34.2, #31 +13.1 -> +17.8, #87 +13.1 -> +18.0; Suzuka #81 +1.8 -> +7.8).
Interlagos (expected failure) -210.8 -> -203.5 s, against the 205 s prediction.

## UI-only, post-hoc, not pre-registered: safety-car/VSC time added back (no backtest, no verdict change)
Added after the browser review. For races with neutralised laps the UI can add the field-median extra lap time over those laps
(and the restart lap) to every predicted total (webapi.neutral_time_cost). It is on by default for those races and can be unticked.
It is a display correction only: it does not touch the fit, the optimizer, the backtest, the toml or results/backtest*.json, and it
was not held-out tested. It ignores that pit stops are cheaper under a safety car. In-sample median |predicted - official| across
drivers (lap-1 penalty on), raw -> corrected: Zandvoort 409 -> 28 s, Interlagos 202 -> 5 s, Jeddah 141 -> 1.5 s, Baku 184 -> 8 s,
Sakhir 125 -> 14 s, Spielberg 74 -> 2 s, Austin 56 -> 4 s, Mexico City 28 -> 4 s, Imola 335 -> 21 s, Catalunya 205 -> 25 s,
Lusail 143 -> 29 s (still poor; likely stops under the safety car). These are in-sample and flatter the model.
