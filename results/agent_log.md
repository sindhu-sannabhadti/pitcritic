# Agent log: what I accepted, corrected and rejected

Claude Code wrote the code and I directed it, as my proposal said. Entries are in rough time order, each with the
commit that shows it. The reasons are my own judgement as it came up in the session; treat this as a summary, and
`results/run_log.md` has the full numbers.

## Accepted
- **Held-out backtest design** (my professor's first suggestion: fit on some drivers, predict the rest) and committing the
  thresholds before running it. `983bf89`, `c2c2931`.
- **Gated races: Suzuka, Monza, Shanghai**, with the median limit set by each race's 1-stop vs 2-stop gap (10, 10 and
  9.558 s) and a 25 s worst-driver cap. `983bf89`.
- **Median (not mean) first-stint pace offset**, minimum 5 clean laps. `c2c2931`.
- **Fit policy frozen** (107% lap limit, 30-lap minimum, linear degradation) so I could not tune it after seeing results.
  `c2c2931`.
- **Per-stint tyre start ages in the simulator** (the agent's recommendation, because 3 to 4 drivers per race start on used tyres), with tests. `4169f27`.
- **Writing the v2 prediction down before running it**, then scoring it afterwards. `749ab8c`, `320b47b`.

## Corrected (agent output I sent back or caught)
- **Held-out leakage.** The 107% slow-lap reference was computed from every driver's laps, including held-out ones. Found when I asked
  for the leakage audit, before any backtest ran, and fixed to use training drivers only. `f901187`; test in `tests/test_leakage.py`.
- **Safety-car laps left open.** A race that ends under safety car (Montreal) reported zero neutral laps. Fixed with a
  regression test. `aa4244f`.
- **Overclaiming README headline.** The first README said the model was good enough to compare compound and stop-count
  choices; the backtest did not show that, and Shanghai's error exceeded its gap. Rewritten. `e7519e6`.
- **Wrong sentence in my v2 prediction** (that Shanghai would still fail the median; it came in at 8.15 s). Left in the log,
  not edited. `320b47b`.
- **UI found broken by browsing it:** Silverstone sent invalid JSON and froze the page; races with 2 to 4 safety-car laps had
  no warning; the optimizer proposed 65 laps on softs. `2939e2f`, `a104741`.

## Rejected
- **FastF1** as the data source: it needs an F1TV login since v3.9 (the `no_auth` flag is only for the live-timing recorder),
  so I switched to OpenF1. `ae028ed`.
- **Gating Yas Marina:** its 4.3 s gap is below the noise floor. `983bf89`.
- **After the FAIL:** no fix for the degenerate Shanghai seed-8 fit, no switch to the mean offset, no dropping Monza #22, and
  no re-running v1. `749ab8c`.
- **Training on 2023 and 2024:** left as future work, because it would be a new experiment needing its own pre-registered
  thresholds.
- **Modelling cheaper stops under a safety car:** stretch goal, not attempted.

## Process errors
- `2460b60` was committed with 8 failing tests (a fixture bug; the commit was not gated on the test result). Fixed in
  `e373a3d`; every commit since was gated on a passing suite.
- `c2c2931` (the toml edit) intentionally preceded the code implementing it, so one guard test was red until `910adc5`.
