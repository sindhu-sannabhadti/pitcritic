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
    assert races["Suzuka"]["usable"] and any("gated" in n for n in races["Suzuka"]["notes"])
    assert any("unreliable" in n for n in races["Zandvoort"]["notes"])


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
