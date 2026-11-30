import pandas as pd
import pytest

from pitcritic.fit import calibration_laps, first_stint_offset
from pitcritic.model import Model

FLAT = Model(base={"MEDIUM": 90.0}, deg={"MEDIUM": 0.0}, fuel=0.0, pit_loss=0.0)


def frame(rows):
    return pd.DataFrame(rows, columns=["driver", "lap", "time", "is_pit_out_lap", "compound", "age", "stint"])


def test_median_resists_an_outlier_lap_and_mean_does_not():
    laps = frame([("9", lap, t, False, "MEDIUM", lap, 1) for lap, t in zip(range(2, 7), [91, 91, 91, 91, 100], strict=True)])
    assert first_stint_offset(FLAT, laps, "median") == pytest.approx(1.0)
    assert first_stint_offset(FLAT, laps, "mean") == pytest.approx(2.8)


def test_reference_comes_from_training_drivers_only():
    # The held-out driver's own 50 s lap must not set the 107% reference (it would reject every other lap).
    rows = [("1", lap, 90.0, False, "MEDIUM", lap, 1) for lap in range(2, 12)]
    rows += [("9", 2, 50.0, False, "MEDIUM", 2, 1)] + [("9", lap, 91.0, False, "MEDIUM", lap, 1) for lap in range(3, 8)]
    laps = calibration_laps(frame(rows), [], set(), {"1"}, "9")
    assert len(laps) == 6


def test_only_first_stint_laps_with_no_in_laps_feed_the_offset():
    rows = [("9", lap, 91.0, False, "MEDIUM", lap, 1) for lap in range(2, 10)]
    rows += [("9", lap, 80.0, False, "MEDIUM", lap, 2) for lap in range(10, 20)]
    rows += [("1", lap, 90.0, False, "MEDIUM", lap, 1) for lap in range(2, 20)]
    laps = calibration_laps(frame(rows), [{"driver_number": 9, "lap_number": 9}], set(), {"1"}, "9")
    assert set(laps["stint"]) == {1}
    assert 9 not in set(laps["lap"]) and 1 not in set(laps["lap"])
    assert len(laps) == 7


def test_lap1_penalty_is_the_training_median_of_lap1_minus_first_stint_median():
    from pitcritic.fit import lap1_penalty

    rows = []
    for driver, lap1 in (("1", 97.0), ("2", 98.0), ("3", 99.0)):
        rows.append((driver, 1, lap1, False, "MEDIUM", 1, 1))
        rows += [(driver, lap, 90.0, False, "MEDIUM", lap, 1) for lap in range(2, 12)]
    rows.append(("9", 1, 130.0, False, "MEDIUM", 1, 1))  # held-out driver: must not move the estimate
    rows += [("9", lap, 90.0, False, "MEDIUM", lap, 1) for lap in range(2, 12)]
    assert lap1_penalty(frame(rows), [], set(), {"1", "2", "3"}) == pytest.approx(8.0)
