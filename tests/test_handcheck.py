import pytest

from pitcritic.handcheck import rows


@pytest.fixture(scope="module")
def checked():
    return rows()


def test_second_source_agrees_on_official_times_and_pit_laps(checked):
    assert len(checked) >= 10
    for r in checked:
        assert r["openf1_official"] == pytest.approx(r["jolpica_official"], abs=0.001), r
        assert r["pit_openf1"] == r["pit_jolpica"], r


def test_unpenalised_lap_sums_match_official_and_penalties_show_as_gaps(checked):
    for r in checked:
        gap = r["lap_sum"] - r["openf1_official"]
        if r["penalised"]:
            assert abs(gap) > 2.0, r
        else:
            assert abs(gap) < 1.0, r
    pen = {(r["race"], r["driver"]): r["lap_sum"] - r["openf1_official"] for r in checked if r["penalised"]}
    assert pen[("Monza", "ANT")] == pytest.approx(-4.6, abs=0.1)
    assert pen[("Shanghai", "DOO")] == pytest.approx(-9.7, abs=0.1)
