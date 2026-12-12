"""The desk in a browser, on the wrapper with the stand-in sidecar
(tests/dev.py, its demo data marked so in standin.py): the default layout
at 375, 582 and 1280 wide with no sideways scroll; the watchlist's price and
the chart's bars with their times; the picker pointing both at what it
picks; the blotter cut to the person's account; a panel floated and popped
out; every request to the page's own origin; with the entitlement
withdrawn, the refusal in the watchlist and the chart; the watchlist edited
in its own panel (a pair added by its field and charted when clicked, a pair
removed by a control always inside the panel at 375 wide) and kept in the
browser across a reload, per host and person, a blocked storage starting it
empty; the chart's latest-price line and a header naming both datasets when
the bars and the latest price differ in source; the watchlist, in the kit's
light and dark schemes, naming every row readably and fitting its panel
with each row on one line; the script and stylesheet loaded by names that
change with their content, only those kept for a year; and every other page
the plugin draws, the popped-out window and the Datasets tab under Manage,
at the same three widths with no sideways scroll.

Needs the front end built into web/ (open-meridian/ci/frontend.sh) and
Playwright's Chromium; skipped without them. Screenshots go to
$BROWSER_SHOTS when it is set.
"""

from __future__ import annotations

import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).parent
WEB = HERE.parent / "web"
WIDTHS = (375, 582, 1280)
#: The width the desk is stated to work at, at the least (docs/pages.md).
MINIMUM = 375
PANELS = ("picker", "watchlist", "chart", "blotter", "positions")
#: A bundled file's name: the bundle's, then a hash of its content.
CONTENT_NAMED = re.compile(r"^[a-z]+-[A-Z0-9]{8}\.(js|css)$")

playwright = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.skipif(not (WEB / "index.html").is_file(), reason="the front end is not built")


def free_port() -> int:
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        return held.getsockname()[1]


def serve(
    entitled: bool = True,
    level: str = "read",
    latest_dataset: str = "truefx:daily",
    accounts: str = "ACC-A",
    port: int = 0,
    **told: str,
):
    port = port or free_port()
    env = dict(
        os.environ,
        DESK_WEB=str(WEB),
        DESK_ENTITLED="1" if entitled else "0",
        DESK_ACCOUNTS=accounts,
        DESK_LEVEL=level,
        DESK_LATEST_DATASET=latest_dataset,
        **told,
    )
    process = subprocess.Popen([sys.executable, str(HERE / "dev.py"), str(port)], env=env)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return process, f"http://127.0.0.1:{port}"
        except OSError:
            time.sleep(0.1)
    process.kill()
    raise RuntimeError("the wrapper did not start")


def shot(page, name: str) -> None:
    shots = os.environ.get("BROWSER_SHOTS")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{shots}/{name}.png")


def sideways(page) -> tuple[int, int]:
    """The document's width and the room the window gives it, once the page
    has drawn at the window's size."""
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    wide, room = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    return wide, room


def outside(asked: list[str], base: str) -> list[str]:
    return sorted({u for u in asked if not u.startswith((base, "data:", "blob:", "about:"))})


def show(page, panel: str) -> None:
    """Brings a panel's tab to the front, where the layout tabs it."""
    tab = page.locator(".dv-tab", has_text={"picker": "Instrument"}.get(panel, panel.capitalize())).first
    tab.click()


def test_the_default_layout_at_each_width_with_no_sideways_scroll_and_no_route_out() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 860})
                asked: list[str] = []
                page.on("request", lambda r: asked.append(r.url))
                page.goto(base + "/")
                page.wait_for_selector("[data-chart='EUR/USD'] [data-last-bar]:not([data-last-bar=''])", timeout=30_000)
                for panel in PANELS:
                    assert page.locator(".dv-tab").filter(
                        has_text={"picker": "Instrument"}.get(panel, panel.capitalize())
                    ).count() == 1, f"no {panel} tab at {width}"
                scroll, room = page.evaluate(
                    "[document.documentElement.scrollWidth, document.documentElement.clientWidth]"
                )
                assert scroll <= room, f"{scroll}px wide in {room}px at {width}"
                if width == 1280:
                    # Wide, the blotter is drawn beside the chart: its rows,
                    # each instrument named, before the shot.
                    page.wait_for_selector("[data-panel=blotter] tbody tr", timeout=30_000)
                    page.wait_for_function(
                        "() => [...document.querySelectorAll('td.instrument')]"
                        ".every(td => !/^(INS|LCL)-/.test(td.textContent))",
                        timeout=10_000,
                    )
                shot(page, f"desk-{width}")
                assert outside(asked, base) == [], outside(asked, base)
                page.close()
            browser.close()
    finally:
        process.kill()


def test_watchlist_chart_picker_and_blotter() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.goto(base + "/")
            # The watchlist: the latest price with its time.
            row = page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD']")
            row.locator(".price").wait_for(timeout=30_000)
            assert row.locator(".price").inner_text() == "1.1534"
            # Its time without the year, which keeps the row on one line; the
            # whole moment on the cell. And its dataset.
            assert row.locator(".time").inner_text() == "8 Dec 16:00Z"
            assert row.locator(".time").get_attribute("data-at") == "2026-12-08T16:00:00Z"
            assert row.locator(".dataset").inner_text() == "truefx:daily"
            # The chart: bars, the last one's time and close.
            last = page.locator("[data-chart='EUR/USD'] [data-last-bar]")
            assert last.get_attribute("data-last-bar") == "2026-12-07T00:00:00Z"
            assert page.locator("[data-chart='EUR/USD'] canvas").count() > 0
            # The blotter: Pat's account's rows only, newest first.
            accounts = page.locator("[data-panel=blotter] [data-accounts]").get_attribute("data-accounts")
            assert accounts == "ACC-A"
            cells = page.locator("[data-panel=blotter] tbody tr td:nth-child(4)").all_inner_texts()
            assert cells and set(cells) == {"ACC-A"}
            assert page.locator("[data-panel=blotter] tbody tr td:nth-child(3)").first.inner_text() == "PLC-A2"
            # The picker points the watchlist and the chart at what it picks.
            page.fill("#pick", "EUR/GBP")
            page.click(".picker button[type=submit]")
            page.locator("[data-panel=picker] [data-picked='EUR/GBP']").wait_for(timeout=10_000)
            page.locator("[data-chart='EUR/GBP']").wait_for(timeout=10_000)
            assert page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP'].active").count() == 1
            # No control anywhere names an order act.
            words = " ".join(page.locator("button").all_inner_texts()).lower()
            for act in ("buy", "sell", "place", "amend", "cancel", "release", "submit order"):
                assert act not in words, act
            shot(page, "desk-picked")
            browser.close()
    finally:
        process.kill()


def test_a_blotter_or_positions_row_clicked_charts_its_instrument_at_each_width() -> None:
    """A row of the blotter or of the positions, clicked, picks its
    instrument as the watchlist does: the picker, the watchlist and the
    chart follow. An order, placement or fill in a currency is charted
    against the currency of its price (GBP/USD); a position, by the pair the
    watchlist holds it in (EUR/USD), else alone (USD). At each width the
    page does not scroll sideways and fits the window."""
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 860})
                page.goto(base + "/")
                page.locator("[data-chart='EUR/USD'] [data-last-bar]").wait_for(timeout=30_000)
                for panel, instrument, picked in (
                    ("blotter", "INS-GBP", "GBP/USD"),
                    ("positions", "INS-EUR", "EUR/USD"),
                    ("positions", "INS-USD", "USD"),
                ):
                    show(page, panel)
                    row = page.locator(f"[data-panel={panel}] tbody tr[data-instrument='{instrument}']").first
                    row.wait_for(timeout=30_000)
                    row.click()
                    # Where the layout tabs the panels, each is brought to
                    # the front to be read.
                    show(page, "chart")
                    page.locator(f"[data-chart='{picked}']").wait_for(timeout=10_000)
                    show(page, "picker")
                    page.locator(f"[data-panel=picker] [data-picked='{picked}']").wait_for(timeout=10_000)
                    show(page, "watchlist")
                    page.locator(f"[data-panel=watchlist] tr[data-pair='{picked}'].active").wait_for(timeout=10_000)
                    wide, room = sideways(page)
                    assert wide <= room, f"{wide}px wide in {room}px at {width}, {picked} picked"
                    tall, window = page.evaluate(
                        "[document.documentElement.scrollHeight, document.documentElement.clientHeight]"
                    )
                    assert tall <= window, f"{tall}px tall in {window}px at {width}, {picked} picked"
                shot(page, f"desk-row-picked-{width}")
                page.close()
            browser.close()
    finally:
        process.kill()


def test_the_blotter_and_positions_name_each_instrument_as_its_row_charts_it_with_the_id_on_hover() -> None:
    """The Instrument column of the blotter and of the positions read
    INS-EUR, the record's ID. Each names its instrument as a click on its row
    charts it: by the pair the watchlist holds it in (EUR/USD), else a
    currency by its code against its price's currency (GBP/USD, USD/JPY) or
    alone (GBP); the ID is on hover. At each width the page does not scroll
    sideways and fits the window."""
    blotter = {"INS-EUR": "EUR/USD", "INS-GBP": "GBP/USD", "INS-USD": "USD/JPY"}
    held = {"INS-EUR": "EUR/USD", "INS-GBP": "GBP", "INS-USD": "USD"}
    process, base = serve(accounts="ACC-A,ACC-B")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 860})
                page.goto(base + "/")
                page.locator("[data-chart='EUR/USD'] [data-last-bar]").wait_for(timeout=30_000)
                for panel, named in (("blotter", blotter), ("positions", held)):
                    show(page, panel)
                    page.locator(f"[data-panel={panel}] tbody tr").first.wait_for(timeout=30_000)
                    for instrument, label in named.items():
                        cell = page.locator(f"[data-panel={panel}] tbody tr[data-instrument='{instrument}'] td.instrument")
                        assert cell.count() > 0, f"no {instrument} row in the {panel} at {width}"
                        for each in range(cell.count()):
                            page.wait_for_function(
                                "([cells, at, label]) => document.querySelectorAll(cells)[at]?.textContent === label",
                                arg=[
                                    f"[data-panel={panel}] tbody tr[data-instrument='{instrument}'] td.instrument",
                                    each,
                                    label,
                                ],
                                timeout=10_000,
                            )
                            assert cell.nth(each).get_attribute("title") == instrument
                    wide, room = sideways(page)
                    assert wide <= room, f"{wide}px wide in {room}px at {width}, the {panel} shown"
                    tall, window = page.evaluate(
                        "[document.documentElement.scrollHeight, document.documentElement.clientHeight]"
                    )
                    assert tall <= window, f"{tall}px tall in {window}px at {width}, the {panel} shown"
                    shot(page, f"desk-{panel}-named-{width}")
                page.close()
            browser.close()
    finally:
        process.kill()


def test_the_picker_finds_an_instrument_by_its_symbol_at_a_source_at_each_width() -> None:
    """TQQQ's record carries no ticker, only its sources' own symbols: the
    picker finds it, with no sideways scroll, at each width."""
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 860})
                page.goto(base + "/")
                page.locator("[data-chart='EUR/USD'] [data-last-bar]").wait_for(timeout=30_000)
                show(page, "picker")
                page.fill("#pick", "TQQQ")
                page.click(".picker button[type=submit]")
                picked = page.locator("[data-panel=picker] [data-picked='TQQQ']")
                picked.wait_for(timeout=10_000)
                # Named by its record's description, never by the record's ID.
                assert "ProShares UltraPro QQQ" in picked.inner_text()
                assert "INS-TQQQ" not in picked.inner_text()
                wide, room = sideways(page)
                assert wide <= room, f"{wide}px wide in {room}px at {width}"
                shot(page, f"picker-tqqq-{width}")
                page.close()
            browser.close()
    finally:
        process.kill()


def test_a_panel_floats_and_pops_out_on_the_pages_own_origin() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1280, "height": 860})
            page = context.new_page()
            asked: list[str] = []
            context.on("request", lambda r: asked.append(r.url))
            page.goto(base + "/")
            page.wait_for_selector("[data-panel=watchlist] .price", timeout=30_000)
            show(page, "watchlist")
            page.click("[data-action=float]")
            page.locator(".dv-resize-container [data-panel=watchlist]").wait_for(timeout=10_000)
            shot(page, "desk-floated")
            show(page, "positions")
            with context.expect_page(timeout=15_000) as opened:
                page.click("[data-action=popout]")
            popout = opened.value
            popout.wait_for_load_state()
            assert popout.url == base + "/popout.html"
            popout.locator("[data-panel=positions]").wait_for(timeout=10_000)
            csp = page.request.get(base + "/popout.html").headers["content-security-policy"]
            assert "connect-src 'self'" in csp
            page.click("[data-action=reset]")
            assert page.locator(".dv-resize-container").count() == 0
            assert outside(asked, base) == [], outside(asked, base)
            browser.close()
    finally:
        process.kill()


def test_with_the_entitlement_withdrawn_the_watchlist_and_chart_show_the_refusal() -> None:
    process, base = serve(entitled=False)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.goto(base + "/")
            for panel in ("watchlist", "chart"):
                refused = page.locator(f"[data-panel={panel}] .refused").first
                refused.wait_for(timeout=30_000)
                assert "not entitled to any dataset" in refused.inner_text()
            shot(page, "desk-refused")
            browser.close()
    finally:
        process.kill()


def test_the_page_loads_its_script_and_styles_by_names_that_change_with_their_content() -> None:
    """A browser that opened the desk before an upgrade gets the new bundle:
    the pages name each bundled file by its content, and only such a file is
    kept for a year (`immutable`); the pages themselves are asked again."""
    bundled = sorted(each.name for each in (WEB / "assets").iterdir())
    assert bundled and all(CONTENT_NAMED.match(name) for name in bundled), bundled
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            kept: dict[str, str] = {}
            page.on("response", lambda r: kept.update({r.url[len(base):]: r.headers.get("cache-control", "")}))
            page.goto(base + "/")
            page.wait_for_selector("[data-panel=watchlist] .price", timeout=30_000)
            assets = {path: cache for path, cache in kept.items() if path.startswith("/assets/")}
            assert {path.rsplit(".", 1)[-1] for path in assets} == {"js", "css"}, assets
            for path, cache in assets.items():
                assert CONTENT_NAMED.match(path[len("/assets/"):]), path
                assert cache == "public, max-age=31536000, immutable", (path, cache)
            immutable = [path for path, cache in kept.items() if "immutable" in cache]
            assert set(immutable) == set(assets), immutable
            assert kept["/"] == "no-store"
            browser.close()
    finally:
        process.kill()


def test_the_popped_out_window_at_each_width_with_no_sideways_scroll() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1280, "height": 860})
            page = context.new_page()
            asked: list[str] = []
            context.on("request", lambda r: asked.append(r.url))
            page.goto(base + "/")
            page.wait_for_selector("[data-panel=watchlist] .price", timeout=30_000)
            show(page, "positions")
            with context.expect_page(timeout=15_000) as opened:
                page.click("[data-action=popout]")
            popout = opened.value
            popout.wait_for_load_state()
            popout.locator("[data-panel=positions]").wait_for(timeout=10_000)
            for width in WIDTHS:
                popout.set_viewport_size({"width": width, "height": 860})
                scroll, room = sideways(popout)
                assert scroll <= room, f"the popped-out window: {scroll}px wide in {room}px at {width}"
                shot(popout, f"popout-{width}")
            assert outside(asked, base) == [], outside(asked, base)
            browser.close()
    finally:
        process.kill()


def test_the_datasets_tab_under_manage_at_each_width_with_no_sideways_scroll() -> None:
    process, base = serve(level="admin")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 860})
                asked: list[str] = []
                page.on("request", lambda r, asked=asked: asked.append(r.url))
                answer = page.goto(base + "/datasets")
                assert answer is not None and answer.status == 200
                page.get_by_role("heading", name="Datasets").wait_for(timeout=10_000)
                scroll, room = sideways(page)
                assert scroll <= room, f"Datasets: {scroll}px wide in {room}px at {width}"
                shot(page, f"datasets-{width}")
                assert outside(asked, base) == [], outside(asked, base)
                page.close()
            browser.close()
    finally:
        process.kill()


def watched(page) -> list[str]:
    return page.locator("[data-panel=watchlist] tbody tr[data-pair]").evaluate_all(
        "rows => rows.map(r => r.dataset.pair)"
    )


def test_a_pair_added_in_the_watchlists_own_field_is_watched_and_charted_when_clicked() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.goto(base + "/")
            page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD'] .price").wait_for(timeout=30_000)
            usd = page.locator("[data-chart='EUR/USD'] [data-last-bar]:not([data-last-bar=''])")
            usd.wait_for(timeout=30_000)
            assert usd.get_attribute("data-last-bar") == "2026-12-07T00:00:00Z"
            # What the master holds nothing for is refused as the picker refuses it.
            page.fill("#watch-add", "XYZ/ABC")
            page.click("[data-panel=watchlist] .watch-add button[type=submit]")
            said = page.locator("[data-panel=watchlist] [data-said]")
            said.filter(has_text="holds nothing for XYZ/ABC").wait_for(timeout=10_000)
            assert watched(page) == ["EUR/USD"]
            # Added in the watchlist's own field: watched, priced, not yet charted.
            page.fill("#watch-add", "EUR/GBP")
            page.click("[data-panel=watchlist] .watch-add button[type=submit]")
            gbp = page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP']")
            gbp.locator(".price").wait_for(timeout=10_000)
            assert gbp.locator(".price").inner_text() == "0.8712"
            assert watched(page) == ["EUR/USD", "EUR/GBP"]
            assert page.locator("[data-chart='EUR/USD']").count() == 1
            # Clicked: the chart's header and bars move to it.
            gbp.locator("button.link").click()
            moved = page.locator("[data-chart='EUR/GBP'] [data-last-bar='2026-12-06T00:00:00Z']")
            moved.wait_for(timeout=30_000)
            assert page.locator("[data-chart='EUR/GBP'] .panel-head").first.inner_text().startswith("EUR/GBP")
            assert page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP'].active").count() == 1
            # And back to the first.
            page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD'] button.link").click()
            page.locator("[data-chart='EUR/USD'] [data-last-bar='2026-12-07T00:00:00Z']").wait_for(timeout=30_000)
            shot(page, "watchlist-added")
            browser.close()
    finally:
        process.kill()


def test_the_watchlist_is_kept_in_the_browser_across_a_reload_per_host_and_person() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.goto(base + "/")
            page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD'] .price").wait_for(timeout=30_000)
            page.fill("#watch-add", "EUR/GBP")
            page.click("[data-panel=watchlist] .watch-add button[type=submit]")
            page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP']").wait_for(timeout=10_000)
            page.click("[data-panel=watchlist] tr[data-pair='EUR/USD'] [data-action=unwatch]")
            assert watched(page) == ["EUR/GBP"]
            host = base.split("://", 1)[1]
            kept = page.evaluate("() => Object.keys(localStorage)")
            assert kept == [f"meridian.desk.watchlist:{host}:local|pat"], kept
            page.reload()
            # The opening pair is charted, and not watched again: the list is
            # the one kept.
            page.locator("[data-panel=picker] [data-picked='EUR/USD']").wait_for(timeout=30_000)
            page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP'] .price").wait_for(timeout=10_000)
            assert watched(page) == ["EUR/GBP"]
            browser.close()
    finally:
        process.kill()


def test_a_blocked_storage_starts_the_watchlist_empty_with_no_error() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1280, "height": 860})
            context.add_init_script(
                "Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('blocked', 'SecurityError'); }});"
            )
            page = context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + "/")
            page.locator("[data-chart='EUR/USD'] [data-last-bar]").wait_for(timeout=30_000)
            assert watched(page) == []
            assert page.locator("[data-panel=watchlist] .empty").count() == 1
            assert page.locator("[data-panel=watchlist] .refused").count() == 0
            # Still edited for the page's life.
            page.fill("#watch-add", "EUR/GBP")
            page.click("[data-panel=watchlist] .watch-add button[type=submit]")
            page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP']").wait_for(timeout=10_000)
            assert errors == [], errors
            browser.close()
    finally:
        process.kill()


def test_the_remove_control_is_inside_the_watchlist_panel_at_375_wide() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": MINIMUM, "height": 860})
            page.goto(base + "/")
            show(page, "watchlist")
            row = page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD']")
            row.locator(".price").wait_for(timeout=30_000)
            panel = page.locator("[data-panel=watchlist]").bounding_box()
            remove = row.locator("[data-action=unwatch]")
            assert remove.is_visible()
            box = remove.bounding_box()
            assert panel and box
            assert box["x"] >= panel["x"] and box["x"] + box["width"] <= panel["x"] + panel["width"], (box, panel)
            assert box["x"] + box["width"] <= MINIMUM, (box, MINIMUM)
            shot(page, "watchlist-375")
            remove.click()
            assert watched(page) == []
            browser.close()
    finally:
        process.kill()


def test_the_chart_draws_the_latest_price_and_names_both_datasets_when_they_differ() -> None:
    for latest, both in (("kraken:daily", True), ("truefx:daily", False)):
        process, base = serve(latest_dataset=latest)
        try:
            with playwright.sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1280, "height": 860})
                page.goto(base + "/")
                chart = page.locator("[data-chart='EUR/USD']")
                # The latest price comes over the live channel and the bars by
                # a read, in either order: the header is read once it has both.
                both_named = "[data-latest-dataset]:not([data-latest-dataset='']):not([data-bars-dataset=''])"
                chart.locator(both_named).wait_for(timeout=30_000)
                said = chart.locator("[data-latest-dataset]")
                assert said.get_attribute("data-bars-dataset") == "truefx:daily"
                assert said.get_attribute("data-latest-dataset") == latest
                # The line is drawn once the bars are: a moment after they are named.
                soon(page, "document.querySelector(\"[data-chart='EUR/USD']\").dataset.latestLine === '1.1534'")
                text = said.inner_text()
                if both:
                    assert text == "bars: truefx:daily to 7 Dec · latest: kraken:daily 1.1534 at 8 Dec 16:00Z", text
                else:
                    assert "kraken" not in text and "truefx:daily" in text and "1.1534" in text, text
                # The watchlist's row names the latest price's dataset too.
                row = page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD']")
                row.locator(".dataset").wait_for(timeout=10_000)
                assert row.locator(".dataset").inner_text() == latest
                shot(page, f"chart-latest-{latest.split(':')[0]}")
                browser.close()
        finally:
            process.kill()


#: The kit's default colour scheme, light and dark, as the dashboard serves it
#: at `/.meridian/ui/<version>/schemes/default.css` (meridian-ui's
#: generated/schemes/default.css, unchanged since 0.16.0). The wrapper here
#: serves no kit, so the page would draw with no scheme at all.
KIT_SCHEME = HERE / "fixtures" / "kit-scheme-default.css"

READABLE = """rows => rows.map(row => {
  const label = row.querySelector('td:nth-child(2) button');
  const rgb = c => (c.match(/[\\d.]+/g) || []).map(Number);
  const luminance = ([r, g, b]) => {
    const lin = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  };
  // What the label is drawn on: the nearest box with a background, washes
  // laid over it in turn.
  const layers = [];
  for (let el = label; el; el = el.parentElement) {
    const c = rgb(getComputedStyle(el).backgroundColor);
    if (c.length >= 3 && (c.length < 4 || c[3] > 0)) { layers.push(c); if (c.length < 4 || c[3] >= 1) break; }
  }
  let under = [255, 255, 255];
  for (const c of layers.reverse()) { const a = c.length < 4 ? 1 : c[3]; under = under.map((v, i) => c[i] * a + v * (1 - a)); }
  const [l1, l2] = [luminance(rgb(getComputedStyle(label).color)), luminance(under)].sort((a, b) => b - a);
  const line = parseFloat(getComputedStyle(label).lineHeight);
  return {
    pair: row.dataset.pair, chosen: row.classList.contains('active'), contrast: (l1 + 0.05) / (l2 + 0.05),
    oneLine: [...row.cells].every(td => td.getBoundingClientRect().height <= 2 * line + 2),
  };
})"""


def test_the_watchlist_names_every_row_readably_and_fits_its_panel_in_the_kits_scheme() -> None:
    """The Instrument cell's label reads on every row, chosen or not, in the
    kit's light and dark schemes, with Dockview's tab strip in the scheme too;
    the watchlist never scrolls sideways inside its panel; and each row stays
    on one line, at each width."""
    process, base = serve(latest_dataset="coinbase:daily")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for mode in ("light", "dark"):
                for width in WIDTHS:
                    page = browser.new_page(viewport={"width": width, "height": 860}, color_scheme=mode)
                    page.route(
                        "**/.meridian/ui/*/schemes/default.css",
                        lambda route: route.fulfill(path=str(KIT_SCHEME), content_type="text/css"),
                    )
                    page.goto(base + "/")
                    show(page, "watchlist")
                    page.locator("[data-panel=watchlist] tr[data-pair='EUR/USD'] .price").wait_for(timeout=30_000)
                    page.fill("#watch-add", "EUR/GBP")
                    page.click("[data-panel=watchlist] .watch-add button[type=submit]")
                    page.locator("[data-panel=watchlist] tr[data-pair='EUR/GBP'] .price").wait_for(timeout=10_000)
                    rows = page.locator("[data-panel=watchlist] tbody tr[data-pair]").evaluate_all(READABLE)
                    assert [r["chosen"] for r in rows] == [True, False], rows
                    for r in rows:
                        assert r["contrast"] >= 4.5, f"{r['pair']} at {width} {mode}: contrast {r['contrast']:.2f}"
                        assert r["oneLine"], f"{r['pair']} at {width} {mode}: a row on more than one line"
                    # Dockview's tab strip in the scheme too: the page's colour, not Dockview's own.
                    strip, body = page.evaluate(
                        "() => [getComputedStyle(document.querySelector('.dv-tabs-and-actions-container')).backgroundColor,"
                        " getComputedStyle(document.body).backgroundColor]"
                    )
                    assert strip == body, f"the tab strip is {strip} on a page of {body} at {width} {mode}"
                    for box in ("[data-panel=watchlist]", "[data-panel=watchlist] .table-wrap"):
                        wide, room = page.locator(box).evaluate("e => [e.scrollWidth, e.clientWidth]")
                        assert wide <= room, f"{box} scrolls sideways at {width} {mode}: {wide}px in {room}px"
                    wide, room = sideways(page)
                    assert wide <= room, f"{wide}px wide in {room}px at {width} {mode}"
                    shot(page, f"watchlist-{width}-{mode}")
                    page.close()
            browser.close()
    finally:
        process.kill()


#: Accounts as a deployment names them: IDs of 30 characters with no break.
LONG_ACCOUNTS = "ACC-A,ACC-01M85SG607M0TS9EQ2D6N5JFZZ,ACC-01M85SK0HP39ZJWMM9HNBEZHQ"

#: Per text box of a panel: whether it is on one line, the record IDs it
#: shows, and whether its whole text is on hover where it is cut.
ONE_LINE = """(panel, selectors) => {
  const line = parseFloat(getComputedStyle(panel).lineHeight) || 18;
  return [...panel.querySelectorAll(selectors)].map(el => {
    const text = el.textContent.trim();
    const cut = el.scrollWidth > el.clientWidth + 1;
    const hover = el.getAttribute('title') || '';
    return {
      text, cut, hover,
      oneLine: el.getBoundingClientRect().height <= 1.5 * line + 2,
      wholeOnHover: !cut || hover.replace(/\\s+/g, ' ').trim() === text.replace(/\\s+/g, ' ').trim()
        || hover.includes(text.replace(/\\u2026$/, '')),
    };
  });
}"""

RECORD_ID = r"\b(INS|LCL)-[0-9A-Za-z]"


def no_record_id_and_one_line(page, width: int, how: str) -> None:
    """The picker and the blotter's head as the test below holds them."""
    import re

    for asked, label in (("EUR/USD", "EUR in USD"), ("TQQQ", "ProShares UltraPro QQQ")):
        show(page, "picker")
        page.fill("#pick", asked)
        page.click(".picker button[type=submit]")
        picked = page.locator(f"[data-panel=picker] [data-picked='{asked}']")
        picked.wait_for(timeout=10_000)
        panel = page.locator("[data-panel=picker]")
        for box in panel.evaluate(ONE_LINE, ".picked dd"):
            assert box["oneLine"], f"{asked} at {width} {how}: {box}"
            assert box["wholeOnHover"], f"{asked} at {width} {how}: {box}"
        wide, room = panel.evaluate("e => [e.scrollWidth, e.clientWidth]")
        assert wide <= room, f"the picker scrolls sideways at {width} {how}: {wide}px in {room}px"
        text = picked.inner_text()
        assert label in " ".join(text.split()), f"{asked} at {width} {how}: {text!r}"
        assert not re.search(RECORD_ID, text), f"{asked} at {width} {how}: {text!r}"
        shot(page, f"picker-{asked.replace('/', '')}-{width}-{how}")
    show(page, "blotter")
    blotter = page.locator("[data-panel=blotter]")
    held = blotter.locator("[data-accounts]")
    held.wait_for(timeout=30_000)
    assert held.get_attribute("data-accounts") == ",".join(sorted(LONG_ACCOUNTS.split(",")))
    page.locator("[data-panel=blotter] tbody tr").first.wait_for(timeout=30_000)
    for box in blotter.evaluate(ONE_LINE, ".panel-head > *"):
        assert box["oneLine"], f"the blotter's head at {width} {how}: {box}"
        assert box["wholeOnHover"], f"the blotter's head at {width} {how}: {box}"
    wide, room = blotter.evaluate("e => [e.scrollWidth, e.clientWidth]")
    assert wide <= room, f"the blotter scrolls sideways at {width} {how}: {wide}px in {room}px"
    accounts = held.get_attribute("title") or ""
    for each in LONG_ACCOUNTS.split(","):
        assert each in accounts, f"{each} not on hover at {width} {how}: {accounts!r}"
    wide, room = sideways(page)
    assert wide <= room, f"{wide}px wide in {room}px at {width} {how}"
    shot(page, f"blotter-{width}-{how}")


def test_no_record_id_on_the_picker_and_the_blotters_accounts_fit_on_one_line() -> None:
    """At 375 the picked instrument wrapped a character to a line, its row
    showing the record's ID, and the blotter's account IDs ran past its
    panel (the wide layout, opened wide and narrowed). The picker names what
    it shows by a label (the record's description, a pair's codes), never by
    the record's ID; each of its lines and the blotter's head stay on one
    line, cut with an ellipsis where they must, the whole text on hover;
    neither panel scrolls sideways. At each width, opened at that width and
    opened at 1280 then narrowed to it, light and dark."""
    process, base = serve(accounts=LONG_ACCOUNTS)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for mode in ("light", "dark"):
                for width in WIDTHS:
                    for opened in (width, 1280):
                        page = browser.new_page(viewport={"width": opened, "height": 860}, color_scheme=mode)
                        page.route(
                            "**/.meridian/ui/*/schemes/default.css",
                            lambda route: route.fulfill(path=str(KIT_SCHEME), content_type="text/css"),
                        )
                        page.goto(base + "/")
                        page.locator("[data-chart='EUR/USD'] [data-last-bar]").wait_for(timeout=30_000)
                        page.set_viewport_size({"width": width, "height": 860})
                        how = f"{mode}{'' if opened == width else '-narrowed'}"
                        no_record_id_and_one_line(page, width, how)
                        page.close()
            browser.close()
    finally:
        process.kill()


# ── The desk recovers by itself ────────────────────────────────────────────

CHART = "[data-chart='EUR/USD']"
QUOTE = "[data-panel=watchlist] tr[data-pair='EUR/USD']"
#: Every request the desk's script makes: its reads and its live channel.
SCRIPTED = re.compile(r"/(api|live)/")


def tell(base: str, what: str) -> None:
    """Tells the stand-in sidecar behind the wrapper (tests/dev.py)."""
    import urllib.request

    urllib.request.urlopen(f"{base}/__standin/{what}", timeout=5).read()


def opened(page, base: str, beside: bool = True) -> str:
    """The desk open with its chart, watchlist and blotter drawn, and a mark
    on the window a reload would lose. Answers the chart's last bar."""
    page.goto(base + "/")
    page.wait_for_selector(f"{CHART} [data-last-bar]:not([data-last-bar=''])", state="attached", timeout=30_000)
    if beside:
        # On a wide page the watchlist and the blotter are drawn beside the chart.
        page.wait_for_selector(f"{QUOTE} .price", state="attached", timeout=30_000)
        page.wait_for_selector("[data-panel=blotter] tbody tr", state="attached", timeout=30_000)
    page.evaluate("window.__opened = 1")
    return page.locator(f"{CHART} [data-last-bar]").get_attribute("data-last-bar")


def pass_time(page, minutes: float) -> None:
    """The page's clock run on, ten seconds at a time, each step given a
    moment of real time for the requests it started to be answered."""
    for _ in range(int(minutes * 6)):
        page.clock.run_for(10_000)
        page.wait_for_timeout(25)


def until(page, test: str, minutes: float = 3) -> None:
    """The page's clock run on until `test` holds in the page."""
    for _ in range(int(minutes * 30)):
        if page.evaluate(test):
            return
        page.clock.run_for(2_000)
        page.wait_for_timeout(100)
    raise AssertionError(f"never held in {minutes} min of the page's clock: {test}")


def soon(page, test: str, seconds: float = 10) -> None:
    """Waits, in real time, until `test` holds in the page."""
    for _ in range(int(seconds * 10)):
        if page.evaluate(test):
            return
        page.wait_for_timeout(100)
    raise AssertionError(f"never held in {seconds} s: {test}")


def failing(how: str):
    def fail(route) -> None:
        if how == "abort":
            route.abort("connectionfailed")
        elif how == "303":
            # As the dashboard answers a plugin's host once its session ended.
            route.fulfill(status=303, headers={"location": "http://dashboard.invalid/plugins/desk/enter"})
        elif how == "401-marked":
            # The plugin host's own answer to a script's request after its
            # session ended: a 401 carrying its header, which only it sets.
            route.fulfill(
                status=401,
                content_type="application/json",
                headers={"cache-control": "no-store", "meridian-session-ended": "true"},
                body='{"error": "not signed in"}',
            )
        elif how == "401-body-only":
            # A body claiming the session ended, with no header: a plugin can
            # write any body, so this is no answer.
            route.fulfill(status=401, content_type="application/json", body='{"signed_out": true}')
        elif how == "401":
            # A 401 that carries no marker of the dashboard's: not its answer.
            route.fulfill(status=401, content_type="application/json", body='{"error": "signed out"}')
        else:
            route.fulfill(status=int(how), content_type="text/plain", body="The page failed; the plugin's log says why.")

    return fail


def test_the_watchlist_and_positions_follow_the_live_channel_and_poll_nothing() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            asked: list[str] = []
            page.on("request", lambda r: asked.append(r.url))
            opened(page, base)
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            show(page, "positions")
            page.wait_for_selector("[data-panel=positions] tbody tr", timeout=10_000)
            # A later price and a changed position, delivered to the views.
            tell(base, "price?amount=1.1600")
            tell(base, "position?account=ACC-A&instrument=INS-JPY&quantity=250")
            tell(base, "position?account=ACC-B&instrument=INS-USD&quantity=999")
            soon(page, f"document.querySelector(\"{QUOTE} .price\")?.innerText === '1.1600'")
            soon(page, "document.querySelectorAll('[data-panel=positions] tbody tr').length === 4")
            held = page.locator("[data-panel=positions] tbody").inner_text()
            assert "250" in held and "ACC-B" not in held and "999" not in held
            assert page.locator(CHART).get_attribute("data-latest-line") == "1.1600", "the chart's line follows too"
            assert page.evaluate("window.__opened") == 1
            assert any("/live/desk/events" in url for url in asked), "the live channel's stream is open"
            polled = [url for url in asked if "/api/price" in url or "/api/positions" in url]
            assert polled == [], f"the watchlist and the positions poll nothing: {polled}"
            assert outside(asked, base) == [], outside(asked, base)
            browser.close()
    finally:
        process.kill()


@pytest.mark.parametrize("how", ["500", "abort"])
def test_reads_failing_for_ten_minutes_keep_the_last_data_mark_the_gap_and_recover_with_no_reload(how: str) -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            last = opened(page, base)
            rows = page.locator("[data-panel=blotter] tbody tr").count()
            fail = failing(how)
            page.route(SCRIPTED, fail)
            pass_time(page, 10)
            chart = page.locator(CHART)
            # The chart keeps its bars, says since when, and calls nothing a refusal.
            assert chart.locator(".chart-canvas").is_visible(), "the chart is hidden"
            assert chart.locator("[data-last-bar]").get_attribute("data-last-bar") == last
            assert chart.get_attribute("data-gap-since"), "the chart marks no gap"
            said = chart.inner_text()
            assert "Refused" not in said, said
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ; last bars shown", said), said
            # The blotter keeps its rows and says the same.
            blotter = page.locator("[data-panel=blotter]")
            assert blotter.locator("tbody tr").count() == rows
            assert blotter.locator(".away").count() == 1 and "Refused" not in blotter.inner_text()
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            shot(page, f"desk-no-answer-{how}")
            # Answered again, with a later bar and a later price: current, the gap gone.
            page.unroute(SCRIPTED, fail)
            tell(base, "bar")
            tell(base, "price?amount=1.1600")
            until(page, f"document.querySelector(\"{CHART} [data-last-bar]\").dataset.lastBar > '{last}'")
            until(page, f"document.querySelector(\"{QUOTE} .price\").innerText === '1.1600'")
            until(page, f"document.querySelector(\"{CHART}\").dataset.gapSince === ''")
            until(page, "document.querySelectorAll('[data-panel=blotter] .away').length === 0")
            assert "No answer" not in page.locator(".desk").inner_text()
            assert page.evaluate("window.__opened") == 1, "the page was loaded again"
            browser.close()
    finally:
        process.kill()


def arrivals(page) -> list[str]:
    """Every time the whole window goes to an address, listed as it happens:
    the desk's own address once for the page's opening."""
    gone: list[str] = []
    page.on("framenavigated", lambda frame: frame == page.main_frame and gone.append(frame.url))
    return gone


@pytest.mark.parametrize("how", ["303", "401-marked"])
def test_a_session_that_ended_sends_the_window_to_the_desks_address_once_and_never_again(how: str) -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            gone = arrivals(page)
            opened(page, base)
            assert gone == [base + "/"], gone
            # The session ends: every request of the desk's script is sent to
            # sign in. The window goes to the desk's own address, which the
            # host would route through sign-in.
            fail = failing(how)
            page.route(SCRIPTED, fail)
            for _ in range(60):
                if len(gone) > 1:
                    break
                page.clock.run_for(2_000)
                page.wait_for_timeout(100)
            assert gone == [base + "/"] * 2, f"the window never left for the desk's address: {gone}"
            page.wait_for_selector(".desk", timeout=30_000)
            assert page.evaluate("window.__opened") is None, "the desk stayed open on the page it had"
            # Signed in again and still told so: the desk stays, marks the gap
            # and keeps asking; the window goes nowhere a second time.
            pass_time(page, 10)
            assert gone == [base + "/"] * 2, f"the window left again: {gone}"
            show(page, "blotter")
            until(page, "document.querySelectorAll('[data-panel=blotter] .away').length === 1")
            said = page.locator(".desk").inner_text()
            assert "No answer since" in said and "Signed out" not in said and "Refused" not in said, said
            assert page.locator("a[data-action=sign-in]").count() == 0
            shot(page, f"desk-session-ended-still-unanswered-{how}")
            # Answered again: current with no reload, and the gap gone.
            page.evaluate("window.__opened = 2")
            page.unroute(SCRIPTED, fail)
            until(page, f"document.querySelector(\"{CHART} [data-last-bar]\")?.dataset.lastBar > ''")
            until(page, "document.querySelectorAll('.away').length === 0")
            assert page.evaluate("window.__opened") == 2 and gone == [base + "/"] * 2, gone
            browser.close()
    finally:
        process.kill()


@pytest.mark.parametrize("how", ["303", "401"])
def test_one_route_sent_elsewhere_or_answering_401_while_the_person_is_signed_in_sends_nobody_away(how: str) -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            gone = arrivals(page)
            last = opened(page, base)
            asked: list[str] = []
            page.on("request", lambda r: asked.append(r.url))
            page.route(re.compile(r"/api/bars"), failing(how))
            pass_time(page, 10)
            assert gone == [base + "/"], f"the window left: {gone}"
            assert page.evaluate("window.__opened") == 1
            assert any("/api/me" in url for url in asked), "who is asking was never read"
            chart = page.locator(CHART)
            assert chart.locator("[data-last-bar]").get_attribute("data-last-bar") == last
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ; last bars shown", chart.inner_text())
            assert page.locator("[data-panel=blotter] .away").count() == 0, "the blotter is answered"
            browser.close()
    finally:
        process.kill()


def test_a_session_that_ended_closes_a_popped_out_window() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            gone = arrivals(page)
            opened(page, base)
            with page.expect_popup() as popup:
                page.click("button[data-action=popout]")
            out = popup.value
            out.wait_for_selector("[data-panel]", timeout=10_000)
            page.route(SCRIPTED, failing("303"))
            for _ in range(600):
                if len(gone) > 1 and out.is_closed():
                    break
                page.wait_for_timeout(100)
            assert gone == [base + "/"] * 2, f"the window never left for the desk's address: {gone}"
            assert out.is_closed(), "the popped-out window stayed open"
            browser.close()
    finally:
        process.kill()


def test_the_wrapper_gone_for_ten_minutes_drops_the_stream_and_the_desk_is_current_again_once_it_is_back() -> None:
    process, base = serve()
    port = int(base.rsplit(":", 1)[1])
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            last = opened(page, base)
            process.kill()
            process.wait()
            pass_time(page, 10)
            chart = page.locator(CHART)
            quote = page.locator(QUOTE)
            assert chart.locator(".chart-canvas").is_visible()
            assert chart.locator("[data-last-bar]").get_attribute("data-last-bar") == last
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ; last bars shown", chart.inner_text())
            # The watchlist keeps its price, and marks the gap in the stream.
            assert quote.locator(".price").inner_text() == "1.1534"
            assert quote.get_attribute("data-gap-since"), "the watchlist marks no gap"
            assert "No answer since" in page.locator("[data-panel=watchlist] .away").inner_text()
            assert "Refused" not in page.locator(".desk").inner_text()
            show(page, "positions")
            soon(page, "document.querySelectorAll('[data-panel=positions] .away').length === 1")
            assert page.locator("[data-panel=positions] tbody tr").count() == 3, "the positions are kept"
            shot(page, "desk-wrapper-gone")
            # Back, with a later price and a later bar: the stream opens again by itself.
            process, _ = serve(port=port, DESK_LATEST="1.1700", DESK_ADDED_BARS="1")
            until(page, f"document.querySelector(\"{QUOTE} .price\")?.innerText === '1.1700'")
            until(page, f"document.querySelector(\"{QUOTE}\").dataset.gapSince === ''")
            until(page, f"document.querySelector(\"{CHART} [data-last-bar]\").dataset.lastBar > '{last}'")
            until(page, f"document.querySelector(\"{CHART}\").dataset.gapSince === ''")
            until(page, "document.querySelectorAll('.away').length === 0")
            assert page.evaluate("window.__opened") == 1, "the page was loaded again"
            browser.close()
    finally:
        process.kill()


@pytest.mark.parametrize("how", ["gone", "303"])
def test_the_gap_line_at_each_width_with_no_sideways_scroll(how: str) -> None:
    # The wrapper gone; or a session that ended, the window back on the desk
    # after sign-in and its requests still sent to sign in.
    name = "no-answer" if how == "gone" else "session-ended-still-unanswered"
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        for width in WIDTHS:
            process, base = serve()
            try:
                page = browser.new_page(viewport={"width": width, "height": 860})
                page.clock.install()
                gone = arrivals(page)
                opened(page, base, beside=width >= 768)
                if how == "gone":
                    process.kill()
                    process.wait()
                    until(page, f"document.querySelector(\"{CHART}\").dataset.gapSince !== ''")
                    assert "No answer since" in page.locator(f"{CHART} .away").inner_text()
                else:
                    page.route(SCRIPTED, failing(how))
                    for _ in range(60):
                        if len(gone) > 1:
                            break
                        page.clock.run_for(2_000)
                        page.wait_for_timeout(100)
                    assert gone == [base + "/"] * 2, gone
                    page.wait_for_selector(".desk", timeout=30_000)
                    pass_time(page, 1)
                wide, room = sideways(page)
                assert wide <= room, f"{wide}px wide in {room}px at {width} with the chart's tab"
                shot(page, f"desk-{name}-chart-{width}")
                for panel in ("blotter", "watchlist", "positions"):
                    if width < 768 or panel == "positions":
                        show(page, panel)
                    until(page, f"document.querySelectorAll('[data-panel={panel}] .away').length > 0")
                    line = page.locator(f"[data-panel={panel}] .away").first.inner_text()
                    assert "No answer since" in line and "Signed out" not in line, line
                    wide, room = sideways(page)
                    assert wide <= room, f"{wide}px wide in {room}px at {width} with the {panel}'s line"
                    shot(page, f"desk-{name}-{panel}-{width}")
                assert gone == [base + "/"] * (1 if how == "gone" else 2), gone
                page.close()
            finally:
                process.kill()
        browser.close()


def test_a_retry_after_is_honoured_up_to_thirty_seconds_before_the_bars_are_read_again() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            opened(page, base)
            tried: list[str] = []

            def overloaded(route) -> None:
                tried.append(route.request.url)
                route.fulfill(status=503, headers={"retry-after": "120"}, body="overloaded")

            page.route(re.compile(r"/api/bars"), overloaded)
            until(page, f"document.querySelector(\"{CHART}\").dataset.gapSince !== ''")
            assert "No answer since" in page.locator(f"{CHART} .away").inner_text()
            before = len(tried)
            pass_time(page, 1 / 3)
            assert len(tried) == before, "read again inside the time it was told to wait"
            # Told to wait two minutes, it waits thirty seconds: the most a
            # server of the deployment's asks for, so no one answer holds
            # every read back for minutes.
            pass_time(page, 0.5)
            assert len(tried) > before, "not read again thirty seconds on"
            browser.close()
    finally:
        process.kill()


def test_where_no_kit_is_served_the_channels_snapshot_is_read_instead() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            asked: list[str] = []
            page.on("request", lambda r: asked.append(r.url))
            page.route("**/.meridian/ui/*/components/**", lambda route: route.fulfill(status=404, body="no kit"))
            opened(page, base)
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            assert any("/live/desk?" in url for url in asked) and not any("/live/desk/events" in url for url in asked)
            browser.close()
    finally:
        process.kill()


# ── The open channel is asked who is asking ────────────────────────────────


def close_panel(page, panel: str) -> None:
    """Closes a panel by its tab's own control."""
    tab = page.locator(".dv-tab", has_text={"picker": "Instrument"}.get(panel, panel.capitalize())).first
    tab.click()
    tab.locator(".dv-default-tab-action").click()
    page.wait_for_selector(f"[data-panel={panel}]", state="detached", timeout=5_000)


def test_a_session_that_ended_is_seen_with_only_the_live_panels_open_and_the_stream_still_delivering() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            gone = arrivals(page)
            opened(page, base)
            # Only the watchlist and the positions stay: nothing is read on a timer.
            for panel in ("blotter", "chart", "picker"):
                close_panel(page, panel)
            # The session ends: every request is sent to sign in. The stream
            # that is open stays open, and prices keep coming over it.
            page.route(SCRIPTED, failing("303"))
            for tick in range(150):
                if len(gone) > 1:
                    break
                if tick % 10 == 0:
                    tell(base, f"price?amount=1.16{tick // 10:02d}")
                page.clock.run_for(2_000)
                page.wait_for_timeout(50)
            assert gone == [base + "/"] * 2, f"in five minutes the window never left for the desk's address: {gone}"
            browser.close()
    finally:
        process.kill()


def test_an_account_taken_from_the_person_leaves_the_positions_and_the_blotter_within_a_minute() -> None:
    process, base = serve(accounts="ACC-A,ACC-B")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            opened(page, base)
            show(page, "positions")
            page.wait_for_selector("[data-panel=positions] tbody tr", timeout=10_000)
            held = "(document.querySelector('[data-panel=positions] tbody')?.innerText ?? '')"
            assert "ACC-B" in page.evaluate(held)
            show(page, "blotter")
            rows = "(document.querySelector('[data-panel=blotter] tbody')?.innerText ?? '')"
            soon(page, f"{rows}.includes('ACC-B')")
            # A deployment admin takes ACC-B from the person; the stream stays open.
            tell(base, "accounts?read=ACC-A")
            pass_time(page, 1.5)
            assert "ACC-B" not in page.evaluate(rows), "the blotter keeps the rows of an account taken away"
            assert page.locator("[data-panel=blotter] [data-accounts]").get_attribute("data-accounts") == "ACC-A"
            show(page, "positions")
            soon(page, f"{held}.includes('ACC-A') && !{held}.includes('ACC-B')")
            assert page.evaluate("window.__opened") == 1
            browser.close()
    finally:
        process.kill()


# ── A wrapper that holds its answers ───────────────────────────────────────


def test_a_wrapper_that_holds_every_answer_marks_the_gap_in_every_panel_and_the_desk_is_current_again_after() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            last = opened(page, base)
            # The wrapper stops: its connections stay up, the stream among
            # them, and nothing is answered or refused.
            process.send_signal(signal.SIGSTOP)
            pass_time(page, 10)
            chart = page.locator(CHART)
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ; last bars shown", chart.inner_text()), chart.inner_text()
            assert chart.locator("[data-last-bar]").get_attribute("data-last-bar") == last
            assert page.locator("[data-panel=blotter] .away").count() == 1, "the blotter marks no gap"
            assert page.locator("[data-panel=watchlist] .away").count() == 1, "the watchlist marks no gap"
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            assert "Refused" not in page.locator(".desk").inner_text()
            # It answers again, with a later price and a later bar.
            process.send_signal(signal.SIGCONT)
            tell(base, "bar")
            tell(base, "price?amount=1.1600")
            until(page, f"document.querySelector(\"{CHART} [data-last-bar]\").dataset.lastBar > '{last}'")
            until(page, f"document.querySelector(\"{QUOTE} .price\").innerText === '1.1600'")
            until(page, "document.querySelectorAll('.away').length === 0")
            assert page.evaluate("window.__opened") == 1, "the page was loaded again"
            browser.close()
    finally:
        process.kill()


def test_the_channel_is_read_again_when_the_page_is_seen_again_and_a_read_never_answered_is_given_up() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            opened(page, base)
            held: list = []
            snapshot = re.compile(r"/live/desk\?")

            def hold(route) -> None:
                held.append(route)  # the snapshot's read is never answered

            page.route(snapshot, hold)
            # The page is seen again, as after a night's sleep: the channel is read again.
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            for _ in range(50):
                if held:
                    break
                page.wait_for_timeout(100)
            assert len(held) == 1, "becoming visible read the channel's snapshot no further time"
            assert page.locator(".away").count() == 0
            # Still reading after a short while: the gap is marked, the last price kept.
            page.clock.run_for(12_000)
            soon(page, "document.querySelectorAll('[data-panel=watchlist] .away').length === 1")
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            # The read never answered is given up and the channel opened again.
            page.unroute(snapshot, hold)
            tell(base, "price?amount=1.1600")
            until(page, f"document.querySelector(\"{QUOTE} .price\").innerText === '1.1600'", minutes=1)
            until(page, "document.querySelectorAll('.away').length === 0", minutes=1)
            assert page.evaluate("window.__opened") == 1
            browser.close()
    finally:
        process.kill()


# ── Framed in another page, as the dashboard frames a plugin ───────────────



def parent_of(base: str) -> str:
    """A page of another origin, on this machine as the desk is (a browser
    lets no public page frame a loopback one): another name for it."""
    return base.replace("127.0.0.1", "localhost") + "/plugins/desk"


def test_framed_in_another_origins_page_a_session_that_ended_marks_the_gap_and_sends_the_window_nowhere() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            # A page this test stands in for the dashboard's is no loopback
            # page to the browser, which lets no such page frame a loopback one.
            browser = p.chromium.launch(args=["--disable-features=LocalNetworkAccessChecks"])
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            gone = arrivals(page)
            said: list[str] = []
            page.on("console", lambda message: said.append(message.text))
            PARENT = parent_of(base)
            page.route(
                PARENT,
                lambda route: route.fulfill(
                    content_type="text/html",
                    body=f"<!doctype html><title>Dashboard</title><iframe src='{base}/?om-framed' "
                    "style='border:0;width:100%;height:800px'></iframe>",
                ),
            )
            page.goto(PARENT)
            desk = page.frame_locator("iframe")
            desk.locator(f"{CHART} [data-last-bar]:not([data-last-bar=''])").wait_for(state="attached", timeout=30_000)
            desk.locator(f"{QUOTE} .price").wait_for(state="attached", timeout=30_000)
            # The session ends, with no click ever made inside the frame.
            page.route(SCRIPTED, failing("303"))
            pass_time(page, 3)
            assert gone == [PARENT], f"the frame sent the window somewhere: {gone}"
            blocked = [text for text in said if "navigat" in text.lower()]
            assert blocked == [], f"the frame tried to send the window somewhere: {blocked}"
            assert len(page.context.pages) == 1, "a window was opened"
            # The desk keeps what it shows, with the gap marked.
            assert desk.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ", desk.locator(f"{CHART} .away").inner_text())
            assert "Refused" not in desk.locator(".desk").inner_text()
            browser.close()
    finally:
        process.kill()


# ── A 401 that is not the dashboard's ──────────────────────────────────────


@pytest.mark.parametrize("how", ["sidecar", "body-only"])
def test_a_sidecars_401_on_every_route_is_no_answer_never_a_session_that_ended(how: str) -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            gone = arrivals(page)
            last = opened(page, base)

            # As a sidecar answers while the dashboard's signing key is
            # changed and it does not hold the new one yet: the person is
            # signed in, and who is asking is answered 401 as every route is.
            def unsigned(route) -> None:
                route.fulfill(
                    status=401,
                    content_type="text/plain",
                    body="the assertion is signed by K2, which this sidecar does not hold",
                )

            # A plugin can write any body: one claiming the session ended,
            # without the host's header, is no answer either.
            answer = unsigned if how == "sidecar" else failing("401-body-only")
            page.route(SCRIPTED, answer)
            pass_time(page, 10)
            assert gone == [base + "/"], f"the window left: {gone}"
            assert page.evaluate("window.__opened") == 1
            chart = page.locator(CHART)
            assert chart.locator("[data-last-bar]").get_attribute("data-last-bar") == last
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ; last bars shown", chart.inner_text())
            assert page.locator("[data-panel=blotter] .away").count() == 1
            assert page.locator("[data-panel=watchlist] .away").count() == 1
            assert "Refused" not in page.locator(".desk").inner_text()
            # The sidecar holds the key: current again, with no reload.
            page.unroute(SCRIPTED, answer)
            tell(base, "price?amount=1.1600")
            until(page, f"document.querySelector(\"{QUOTE} .price\").innerText === '1.1600'")
            until(page, "document.querySelectorAll('.away').length === 0")
            assert page.evaluate("window.__opened") == 1 and gone == [base + "/"], gone
            browser.close()
    finally:
        process.kill()


def test_a_sidecars_403_is_no_answer_and_only_the_wrappers_own_is_a_refusal() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.clock.install()
            last = opened(page, base)
            bars = re.compile(r"/api/bars")

            # As a sidecar answers when its clock and the dashboard's differ.
            def skewed(route) -> None:
                route.fulfill(status=403, content_type="text/plain", body="the assertion is out of date")

            page.route(bars, skewed)
            pass_time(page, 2)
            chart = page.locator(CHART)
            said = chart.inner_text()
            assert "Refused" not in said and "out of date" not in said, said
            assert re.search(r"No answer since \d\d:\d\d:\d\dZ; last bars shown", said), said
            assert chart.locator("[data-last-bar]").get_attribute("data-last-bar") == last
            page.unroute(bars, skewed)
            # The wrapper's own refusal, as it answers one: said as a refusal.
            refusal = '{"refused": "The desk is served under Open and View."}'
            page.route(bars, lambda route: route.fulfill(status=403, content_type="application/json", body=refusal))
            until(page, f"document.querySelector(\"{CHART} .refused\")?.innerText.includes('Open and View')")
            assert page.locator(f"{CHART} .away").count() == 0
            browser.close()
    finally:
        process.kill()


def test_who_is_asking_answered_403_as_the_page_opens_leaves_the_kept_watchlist_kept() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            opened(page, base)
            page.fill("#watch-add", "EUR/GBP")
            page.click(".watch-add button")
            page.wait_for_selector("[data-panel=watchlist] tr[data-pair='EUR/GBP']", timeout=10_000)
            assert watched(page) == ["EUR/USD", "EUR/GBP"]
            # The page opens again while the sidecar's clock is off: who is
            # asking is answered 403 for a while.
            me = re.compile(r"/api/me")

            def skewed(route) -> None:
                route.fulfill(status=403, content_type="text/plain", body="the assertion is out of date")

            page.route(me, skewed)
            page.reload()
            page.wait_for_selector(f"{CHART} [data-last-bar]:not([data-last-bar=''])", state="attached", timeout=30_000)
            page.wait_for_timeout(1_000)
            page.unroute(me, skewed)
            soon(page, "document.querySelectorAll('[data-panel=watchlist] tr[data-pair]').length === 2", seconds=20)
            assert watched(page) == ["EUR/USD", "EUR/GBP"], "the kept watchlist was emptied"
            page.reload()
            page.wait_for_selector("[data-panel=watchlist] tr[data-pair='EUR/GBP']", timeout=10_000)
            browser.close()
    finally:
        process.kill()


def test_a_watchlist_past_what_the_channel_carries_is_cut_and_says_so_where_one_more_is_added() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            opened(page, base)
            # A list of 101 kept in the browser, as one kept before the desk held a limit.
            page.evaluate(
                """() => {
                    const kept = [{label: 'EUR/USD', base: 'INS-EUR', quote: 'INS-USD', description: '', identifiers: []}];
                    for (let n = 1; n <= 100; n++) {
                        const code = 'X' + String(n).padStart(2, '0');
                        kept.push({label: code + '/JPY', base: 'INS-' + code, quote: 'INS-JPY', description: '', identifiers: []});
                    }
                    localStorage.setItem('meridian.desk.watchlist:' + location.host + ':local|pat', JSON.stringify(kept));
                }"""
            )
            page.reload()
            page.wait_for_selector(f"{QUOTE} .price", timeout=30_000)
            assert len(watched(page)) == 99, "the watchlist holds more than the channel carries with the pair charted"
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534"
            page.wait_for_timeout(6_000)
            assert page.locator(".away").count() == 0, "a list too long is shown as no answer"
            # One more is not added, and the field says why.
            page.fill("#watch-add", "EUR/GBP")
            page.click(".watch-add button")
            soon(page, "document.querySelector('[data-said]')?.innerText.includes('at most 99')")
            assert len(watched(page)) == 99 and "EUR/GBP" not in watched(page)
            # With one removed there is room.
            page.locator("[data-panel=watchlist] tr[data-pair='X01/JPY'] button[data-action=unwatch]").click()
            page.click(".watch-add button")
            page.wait_for_selector("[data-panel=watchlist] tr[data-pair='EUR/GBP'] .price", timeout=10_000)
            assert page.locator(".away").count() == 0
            browser.close()
    finally:
        process.kill()


def test_the_latest_prices_time_is_said_with_its_date_once_utc_midnight_has_passed() -> None:
    process, base = serve()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            # The evening of the stand-in's latest price, 2026-12-08T16:00Z.
            page.clock.install(time="2026-12-08T23:50:00Z")
            opened(page, base)
            chart = page.locator(CHART)
            page.wait_for_selector(f"{CHART}[data-latest-line='1.1534']", timeout=10_000)
            assert chart.get_attribute("data-latest-at") == "16:00Z"
            assert "at 16:00Z" in chart.locator(".panel-head .muted").inner_text()
            # Past midnight with no later price: yesterday's time is said with its date.
            pass_time(page, 15)
            assert chart.get_attribute("data-latest-at") == "8 Dec 16:00Z", "the line still reads as today's time"
            assert "at 8 Dec 16:00Z" in chart.locator(".panel-head .muted").inner_text()
            browser.close()
    finally:
        process.kill()


def test_a_listing_the_lake_does_not_answer_keeps_the_last_price_marks_the_gap_and_the_positions_follow_on() -> None:
    process, base = serve(DESK_DATASETS_HELD="0.3", DESK_DATASETS_KEPT="0.6")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            opened(page, base)
            show(page, "positions")
            page.wait_for_selector("[data-panel=positions] tbody tr", timeout=10_000)
            tell(base, "listing?fails=1")
            soon(page, "document.querySelectorAll('[data-panel=watchlist] .away').length === 1")
            assert page.locator(f"{QUOTE} .price").inner_text() == "1.1534", "the last price is kept"
            assert "Refused" not in page.locator("[data-panel=watchlist]").inner_text()
            # The book's changes wait on no dataset.
            tell(base, "position?account=ACC-A&instrument=INS-JPY&quantity=250")
            soon(page, "document.querySelectorAll('[data-panel=positions] tbody tr').length === 4")
            # The lake answers again: the gap goes, with no reload.
            tell(base, "listing?fails=0")
            tell(base, "price?amount=1.1600")
            soon(page, f"document.querySelector(\"{QUOTE} .price\").innerText === '1.1600'")
            soon(page, "document.querySelectorAll('[data-panel=watchlist] .away').length === 0")
            assert page.evaluate("window.__opened") == 1
            browser.close()
    finally:
        process.kill()
