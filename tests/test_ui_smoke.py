import threading

import pytest

from pitcritic.app import serve

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page():
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no usable browser on this machine
            pytest.skip(f"cannot launch Chromium: {str(e)[:80]}")
        server = serve(0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        pg = browser.new_page(viewport={"width": 1280, "height": 900})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and "/fonts/local/" not in m.location.get("url", "") and pg.errors.append(m.text))
        pg.on("response", lambda r: r.status >= 400 and "/fonts/local/" not in r.url and pg.errors.append(f"{r.status} {r.url}"))
        pg.goto(f"http://127.0.0.1:{server.server_address[1]}/")
        pg.wait_for_selector("#stintchart svg")
        yield pg
        server.shutdown()
        browser.close()


def pick_race(pg, text):
    value = pg.eval_on_selector("#race", "(s, t) => [...s.options].find(o => o.textContent.includes(t)).value", text)
    pg.select_option("#race", value)
    pg.wait_for_function("t => document.querySelector('#map .note').textContent.startsWith(t)", arg=text)
    pg.wait_for_selector("#lapchart svg circle")


def test_suzuka_banner_states_the_overall_fail_and_unavailable_races_are_listed(page):
    pick_race(page, "Suzuka")
    banner = page.inner_text("#banners")
    assert "Suzuka passed" in banner and "Overall verdict across the three races that counted: FAIL" in banner
    assert "Silverstone" in page.inner_text("#racenote")
    assert page.query_selector("#map svg polyline") and page.inner_text("#drivernote")


def test_monza_shows_failure_and_marks_drivers_outside_the_backtest(page):
    pick_race(page, "Monza")
    assert "Monza failed" in page.inner_text("#banners")
    assert "†" in page.inner_text("#stintchart")


def test_zandvoort_warns_and_optimizer_and_slider_work(page):
    pick_race(page, "Zandvoort")
    assert "Safety car / VSC" in page.inner_text("#banners") and "added back" in page.inner_text("#banners")
    page.click("#opt")
    page.wait_for_function("document.querySelector('#results').innerText.includes('Optimizer')")
    before = page.inner_text("#results")
    page.eval_on_selector("#editor input[type=range]", "e => { e.value = +e.min + 3; e.dispatchEvent(new Event('input')); }")
    page.wait_for_function("b => document.querySelector('#results').innerText !== b", arg=before)
    assert page.errors == []


def test_status_chips_are_on_top_and_full_notes_are_at_the_bottom(page):
    pick_race(page, "Zandvoort")
    chips = page.inner_text("#chips")
    assert "Safety car/VSC" in chips and "Not part of the backtest" in chips
    chips_y = page.eval_on_selector("#chips", "e => e.getBoundingClientRect().top + scrollY")
    notes_y = page.eval_on_selector("#notes", "e => e.getBoundingClientRect().top + scrollY")
    results_y = page.eval_on_selector("#results", "e => e.getBoundingClientRect().top + scrollY")
    assert chips_y < results_y < notes_y
    assert "Greyed out" in page.inner_text("#racenote")


def test_driver_card_shows_team_colour_and_a_correctly_sized_flag(page):
    pick_race(page, "Suzuka")
    box = page.eval_on_selector("#drivercard svg.flag", "e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; }")
    assert 20 <= box[0] <= 40 and 12 <= box[1] <= 30, box
    assert "Max Verstappen" in page.inner_text("#drivercard")
    assert page.eval_on_selector("#drivercard", "e => getComputedStyle(e).borderLeftColor") == "rgb(54, 113, 198)"
    small = page.eval_on_selector("#plantitle svg.flag", "e => e.getBoundingClientRect().width")
    assert small < 30
    assert page.eval_on_selector_all("#stintchart svg.flag", "els => els.length") == 19


def test_titillium_web_is_bundled_and_applied_and_f1_font_is_only_a_local_option(page):
    assert page.evaluate("document.fonts.ready.then(() => [...document.fonts].some(f => f.family.includes('Titillium') && f.status === 'loaded'))")
    assert "Titillium Web" in page.evaluate("getComputedStyle(document.body).fontFamily")
    h1 = page.evaluate("getComputedStyle(document.querySelector('h1')).fontFamily")
    assert h1.index("Formula1") < h1.index("Titillium Web")
    assert page.errors == []


def test_title_has_checkered_flag_and_race_car(page):
    text = page.inner_text("h1")
    assert "🏁" in text and "🏎" in text and "PIT CRITIC" in text.upper()
