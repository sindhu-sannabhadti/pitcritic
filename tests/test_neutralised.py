from pitcritic import openf1
from pitcritic.audit import neutralised_laps

MONTREAL = 9963


def msg(lap, text):
    return {"date": f"2025-01-01T00:{lap:02d}:00", "lap_number": lap, "message": text, "flag": None, "scope": None}


def test_montreal_ends_under_safety_car():
    # SC deployed on lap 67 and never withdrawn: the race finished behind it on lap 70.
    sc, vsc, _ = neutralised_laps(openf1.load(MONTREAL, "race_control"), 70)
    assert sc == {67, 68, 69, 70}
    assert vsc == set()


def test_closed_periods_unchanged_by_last_lap():
    rc = [msg(3, "SAFETY CAR DEPLOYED"), msg(6, "SAFETY CAR IN THIS LAP"),
          msg(10, "VIRTUAL SAFETY CAR DEPLOYED"), msg(11, "VIRTUAL SAFETY CAR ENDING")]
    sc, vsc, _ = neutralised_laps(rc, 50)
    assert sc == {3, 4, 5, 6}
    assert vsc == {10, 11}


def test_unclosed_vsc_runs_to_last_lap():
    sc, vsc, _ = neutralised_laps([msg(48, "VIRTUAL SAFETY CAR DEPLOYED")], 50)
    assert sc == set()
    assert vsc == {48, 49, 50}
