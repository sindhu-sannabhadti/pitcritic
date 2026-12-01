import itertools
import json
import threading
import urllib.error
import urllib.request

import pytest

from pitcritic import webapi
from pitcritic.app import serve
from pitcritic.model import Rules, simulate_race
from pitcritic.optimize import brute_force

SUZUKA, MONZA, ZANDVOORT = 10006, 9912, 9920


def test_races_flag_unusable_and_unreliable_races():
    races = {r["name"]: r for r in webapi.races_summary()}
    assert len(races) == 24
    assert not races["Montreal"]["usable"] and not races["Miami"]["usable"]
    assert races["Suzuka"]["usable"] and any("counts toward" in n for n in races["Suzuka"]["notes"])
    assert any("safety-car" in n for n in races["Zandvoort"]["notes"])


def test_simulate_matches_the_core_simulator():
    r = webapi.race(SUZUKA)
    out = webapi.simulate(SUZUKA, "1", "MEDIUM:21,HARD:32", lap1=True)
    model = webapi._model_for(r, "1", True)
    assert out["total"] == pytest.approx(simulate_race(model, (("MEDIUM", 21), ("HARD", 32))))
    assert sum(t for _, t, _ in out["laps"]) == pytest.approx(out["total"] - model.pit_loss)
    assert out["pit_laps"] == [21] and out["within_optimizer_rules"]


def test_lap1_toggle_shifts_the_total_by_exactly_the_penalty():
    a = webapi.simulate(SUZUKA, "1", "MEDIUM:21,HARD:32", lap1=True)["total"]
    b = webapi.simulate(SUZUKA, "1", "MEDIUM:21,HARD:32", lap1=False)["total"]
    assert a - b == pytest.approx(webapi.race(SUZUKA).penalty)


def test_slider_move_changes_the_prediction_smoothly():
    totals = [webapi.simulate(SUZUKA, "1", f"MEDIUM:{p},HARD:{53 - p}")["total"] for p in range(15, 30)]
    best = min(range(len(totals)), key=totals.__getitem__)
    assert 0 < best < len(totals) - 1
    assert max(abs(b - a) for a, b in itertools.pairwise(totals)) < 3.0


def test_optimizer_is_no_slower_than_any_brute_forced_plan_and_the_real_plan():
    r = webapi.race(MONZA)
    out = webapi.optimize(MONZA, "1")
    model = webapi._model_for(r, "1", True)
    best = brute_force(model, r.laps, Rules(compounds=tuple(r.fit.model.base), min_stint=5, max_stops=3))[0]
    assert out["total"] == pytest.approx(best[0])
    real = simulate_race(model, r.strategies["1"], r.start_ages["1"])
    assert out["total"] <= simulate_race(model, r.strategies["1"]) + 1e-6
    assert real > 0


@pytest.mark.parametrize("plan", ["MEDIUM:21,HARD:30", "MEDIUM:0,HARD:53", "SOFT2:21,HARD:32", "garbage"])
def test_bad_plans_are_rejected(plan):
    with pytest.raises(webapi.UserError):
        webapi.simulate(SUZUKA, "1", plan)


def test_unsupported_driver_and_unknown_race_are_rejected():
    monza = {d["number"]: d for d in webapi.race_detail(MONZA)["drivers"]}
    assert monza["4"]["unsupported"] and "SOFT" in monza["4"]["unsupported"]
    with pytest.raises(webapi.UserError, match="SOFT"):
        webapi.simulate(MONZA, "1", "SOFT:20,HARD:33")
    with pytest.raises(webapi.UserError):
        webapi.simulate(MONZA, "12345", "MEDIUM:20,HARD:33")
    with pytest.raises(webapi.UserError):
        webapi.race_detail(1)


def test_zandvoort_detail_shows_why_advice_is_unreliable():
    d = webapi.race_detail(ZANDVOORT)
    ok = [x for x in d["drivers"] if not x["unsupported"] and not x["penalised"]]
    assert d["unreliable"] and len(d["neutral_laps"]) == 15
    assert min(x["official"] - x["predicted_lap1"] for x in ok) > 300


@pytest.fixture
def server():
    s = serve(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def test_http_endpoints(server):
    assert b"Pit Critic" in urllib.request.urlopen(server + "/").read()
    body = json.load(urllib.request.urlopen(f"{server}/api/simulate?key={SUZUKA}&driver=1&plan=MEDIUM:21,HARD:32"))
    assert body["total"] > 4000
    with pytest.raises(urllib.error.HTTPError) as bad:
        urllib.request.urlopen(f"{server}/api/simulate?key={SUZUKA}&driver=1&plan=MEDIUM:1")
    assert bad.value.code == 400 and "error" in json.load(bad.value)
    with pytest.raises(urllib.error.HTTPError) as missing:
        urllib.request.urlopen(server + "/nope")
    assert missing.value.code == 404


def test_backtest_banner_numbers_come_from_the_committed_results():
    suz, mon, sha = (webapi.backtest_info(n) for n in ("Suzuka", "Monza", "Shanghai"))
    assert suz["overall_v1_verdict"] == "FAIL" and suz["gated"]
    assert suz["v1"]["passes_median"] and suz["v1"]["passes_worst"] and suz["v1"]["median"] == pytest.approx(9.86, abs=0.01)
    assert mon["v1"]["passes_median"] and not mon["v1"]["passes_worst"]
    assert not sha["v1"]["passes_median"] and sha["limit_s"] == pytest.approx(9.558)
    assert suz["v2"]["median"] < suz["v1"]["median"]
    assert webapi.backtest_info("Zandvoort") is None
    assert webapi.backtest_info("Interlagos")["tier"] == "backtest: expected to fail (safety cars)"


def test_drivers_outside_the_backtest_population_are_marked_with_a_reason():
    assert webapi.backtest_driver("Suzuka", "7", set())["reason"].startswith("ran soft tyres")
    assert "time penalty" in webapi.backtest_driver("Monza", "12", set())["reason"]
    ver = webapi.backtest_driver("Suzuka", "1", set())
    assert ver["in_backtest"] and ver["v1"]["n_splits"] > 0 and "v2" in ver
    assert webapi.backtest_driver("Zandvoort", "1", set()) is None
    detail = {d["acronym"]: d for d in webapi.race_detail(SUZUKA)["drivers"]}
    assert not detail["DOO"]["backtest"]["in_backtest"] and detail["VER"]["backtest"]["in_backtest"]


def test_every_usable_race_has_a_cached_track_outline():
    for r in webapi.races_summary():
        if r["usable"]:
            pts = webapi.track(r["key"])
            assert pts and 200 < len(pts) < 500 and all(len(p) == 2 for p in pts)


def test_every_race_the_ui_offers_returns_finite_numbers():
    import math

    for r in webapi.races_summary():
        if r["usable"]:
            d = webapi.race_detail(r["key"])
            assert math.isfinite(d["pit_loss"]) and math.isfinite(d["lap1_penalty"])
            json.dumps(d, allow_nan=False)


def test_any_neutralised_lap_marks_advice_unreliable():
    races = {r["name"]: r for r in webapi.races_summary()}
    for name in ("Sakhir", "Mexico City", "Austin"):
        assert any("safety-car" in n for n in races[name]["notes"]), name
    assert not any("safety-car" in n for n in races["Suzuka"]["notes"])
    assert not races["Silverstone"]["usable"]


def test_optimizer_extrapolation_is_flagged():
    spielberg = 9955
    driver = next(d["number"] for d in webapi.race_detail(spielberg)["drivers"] if not d["unsupported"])
    out = webapi.optimize(spielberg, driver, lap1=False)
    longest = max(n for _, n in out["plan"])
    assert longest > 40 and any("extrapolating" in w for w in out["warnings"])
    assert webapi.simulate(SUZUKA, "1", "MEDIUM:21,HARD:32")["warnings"] == []
    assert any("extrapolating" in w for w in webapi.simulate(SUZUKA, "1", "MEDIUM:5,HARD:48")["warnings"])


def test_safety_car_time_correction_closes_most_of_the_in_sample_gap():
    import statistics

    gaps = {}
    for key, name in ((9920, "Zandvoort"), (9869, "Interlagos"), (9896, "Singapore"), (SUZUKA, "Suzuka")):
        d = webapi.race_detail(key)
        ok = [x for x in d["drivers"] if not x["unsupported"] and not x["penalised"]]
        raw = statistics.median(abs(x["predicted_lap1"] - x["official"]) for x in ok)
        adj = statistics.median(abs(x["predicted_lap1"] + d["neutral_cost"] - x["official"]) for x in ok)
        gaps[name] = (raw, adj, d["neutral_cost"])
    assert gaps["Suzuka"][2] == 0 and gaps["Singapore"][2] == 0
    for name in ("Zandvoort", "Interlagos"):
        raw, adj, cost = gaps[name]
        assert cost > 100 and adj < 0.35 * raw, (name, gaps[name])


def test_every_driver_has_a_team_colour_and_a_flag_country():
    import re

    for r in webapi.races_summary():
        if r["usable"]:
            for d in webapi.race_detail(r["key"])["drivers"]:
                assert re.fullmatch(r"#[0-9A-Fa-f]{6}", d["colour"]), d
                assert d["country"] in {"THA", "ESP", "ITA", "GBR", "BRA", "ARG", "AUS", "FRA", "GER", "NZL", "MON", "CAN", "JPN", "NED"}, d["acronym"]
                assert d["name"] and d["team"]


def test_font_route_serves_only_the_bundled_ttf_files(server):
    ok = urllib.request.urlopen(server + "/fonts/TitilliumWeb-Regular.ttf")
    assert ok.status == 200 and ok.read(4) == b"\x00\x01\x00\x00"
    for bad in ("/fonts/OFL.txt", "/fonts/nope.ttf", "/fonts/..%2fapp.py", "/fonts/%2e%2e/index.html"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(server + bad)
        assert e.value.code == 404, bad
