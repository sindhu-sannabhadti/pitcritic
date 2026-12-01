# Hand-check against an independent source (Jolpica-F1)

Drivers per race are picked by a fixed rule: the winner, the median finisher, the last usable lead-lap finisher, and any
driver with a time penalty. `Predicted` is the in-sample model total without the lap-1 penalty or safety-car correction.

| Race | Driver | Pos | OpenF1 official (s) | Jolpica official (s) | diff (s) | Sum of raw laps (s) | lap sum - official (s) | Pit laps OpenF1 | Pit laps Jolpica | Model predicted (s) | predicted - official (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Suzuka | VER | 1 | 4926.983 | 4926.983 | +0.000 | 4927.344 | +0.361 | [21] | [21] | 4926.1 | -0.9 |
| Suzuka | BEA | 10 | 4981.512 | 4981.512 | +0.000 | 4982.245 | +0.733 | [23] | [23] | 4975.1 | -6.4 |
| Suzuka | BOR | 19 | 5010.880 | 5010.880 | +0.000 | 5011.341 | +0.461 | [31] | [31] | 4997.6 | -13.3 |
| Monza | VER | 1 | 4404.325 | 4404.325 | +0.000 | 4404.664 | +0.339 | [37] | [37] | 4400.4 | -3.9 |
| Monza | BOR | 8 | 4462.809 | 4462.809 | +0.000 | 4463.087 | +0.278 | [20] | [20] | 4455.2 | -7.6 |
| Monza | TSU | 13 | 4485.026 | 4485.026 | +0.000 | 4485.516 | +0.490 | [19] | [19] | 4479.1 | -5.9 |
| Monza | ANT | 9 | 4464.087 | 4464.087 | +0.000 | 4459.481 | -4.606 | [28] | [28] | 4452.8 | -11.3 |
| Shanghai | PIA | 1 | 5455.026 | 5455.026 | +0.000 | 5455.403 | +0.377 | [14] | [14] | 5453.1 | -2.0 |
| Shanghai | ALB | 7 | 5511.347 | 5511.347 | +0.000 | 5511.824 | +0.477 | [20] | [20] | 5502.1 | -9.2 |
| Shanghai | DOO | 13 | 5543.427 | 5543.427 | +0.000 | 5533.754 | -9.673 | [11] | [11] | 5526.8 | -16.6 |
