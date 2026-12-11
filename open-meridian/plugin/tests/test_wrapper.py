"""The wrapper, against the stand-in sidecar: the per-person cut of the
blotter and positions, changed-since reads, the lookup, the price and the
bars and their refusals, the levels, no route that takes a change, and the
Content-Security-Policy. `meridian plugin check --run-tests` and the fork's
CI run these; none needs a deployment."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from meridian.testing import PageClient

sys.path.insert(0, str(Path(__file__).parent))

from standin import SHARE, Sidecar  # noqa: E402

from desk.book import Book, token_of  # noqa: E402
from desk.pages import CSP, SERVED, pages, use  # noqa: E402

SRC = Path(__file__).parent.parent / "src" / "desk"


@pytest.fixture(autouse=True)
def web(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<!doctype html><title>Desk</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text("export {}")
    monkeypatch.setattr(pages, "web", tmp_path)


def client(sidecar: Sidecar | None = None, read=(), who="local|pat", name="Pat Example"):
    sidecar = sidecar or Sidecar()
    use(sidecar.bind(Book()))
    return PageClient(pages, sidecar, read=read, subject=who, display_name=name), sidecar


def body(answer):
    return json.loads(answer.body)


def test_two_people_each_see_only_their_own_accounts_rows() -> None:
    pat, _ = client(read={"ACC-A"})
    sam, _ = client(read={"ACC-B"}, who="local|sam", name="Sam Example")
    for person, mine, theirs in ((pat, "ACC-A", "ACC-B"), (sam, "ACC-B", "ACC-A")):
        rows = body(person.get("/api/blotter", "read"))["rows"]
        assert rows and {r["account"] for r in rows} == {mine}
        assert theirs not in json.dumps(rows)
        held = body(person.get("/api/positions", "read"))["rows"]
        assert held and {h["account"] for h in held} == {mine}
    assert body(pat.get("/api/me", "read"))["accounts"] == ["ACC-A"]
    assert body(sam.get("/api/me", "read"))["accounts"] == ["ACC-B"]


def test_me_names_the_persons_subject_so_the_desk_keeps_their_watchlist_apart() -> None:
    pat, _ = client(read={"ACC-A"})
    sam, _ = client(read={"ACC-B"}, who="local|sam", name="Sam Example")
    assert body(pat.get("/api/me", "read"))["subject"] == "local|pat"
    assert body(sam.get("/api/me", "read"))["subject"] == "local|sam"


def test_a_person_with_no_account_sees_no_row() -> None:
    nobody, _ = client(read=())
    assert body(nobody.get("/api/blotter", "read"))["rows"] == []
    assert body(nobody.get("/api/positions", "read"))["rows"] == []


def test_the_blotter_is_newest_first_with_each_rows_state_and_last_change() -> None:
    pat, _ = client(read={"ACC-A"})
    rows = body(pat.get("/api/blotter", "read"))["rows"]
    assert [r["id"] for r in rows] == [
        "PLC-A2", "ORD-A2", "EXE-A1", "PLC-A1", "ORD-A1", "EXE-A4", "PLC-A4", "ORD-A4", "EXE-A3", "PLC-A3", "ORD-A3",
    ]
    first = rows[0]
    assert first["kind"] == "placement" and first["state"] == "working"
    assert first["last_change"] == "book-0 #7" and first["at"] == "2025-11-20T15:31:00Z"
    fill = next(r for r in rows if r["kind"] == "fill")
    assert fill["price"] == "1.1518 USD" and fill["state"] == "matched"


def test_changed_since_reads_hand_the_watermark_back_and_cut_the_same_way() -> None:
    pat, sidecar = client(read={"ACC-A"})
    first = body(pat.get("/api/blotter", "read"))
    assert first["changed_only"] is False and first["since"]
    from meridian.plugin.v1 import operations_pb2 as ops

    halfway = token_of(ops.Watermark(partitions=[ops.PartitionSequence(partition="book-0", sequence=5)]))
    later = body(pat.get("/api/blotter", "read", since=halfway))
    assert later["changed_only"] is True
    assert [r["id"] for r in later["rows"]] == [
        "PLC-A2", "ORD-A2", "EXE-A4", "PLC-A4", "ORD-A4", "EXE-A3", "PLC-A3", "ORD-A3",
    ]
    assert sidecar.asked[-1].since.partitions[0].sequence == 5
    assert pat.get("/api/blotter", "read", since="not-a-token!").status == 400


def test_the_lookup_points_at_a_pair_by_its_codes() -> None:
    pat, _ = client(read={"ACC-A"})
    found = body(pat.get("/api/lookup", "read", q="eur/usd"))["found"]
    assert found == {"label": "EUR/USD", "base": "INS-EUR", "quote": "INS-USD", "description": "", "identifiers": []}
    assert body(pat.get("/api/lookup", "read", q="XYZ/ABC"))["found"] is None


def test_the_latest_price_and_the_bars_with_their_times() -> None:
    pat, _ = client(read={"ACC-A"})
    latest = body(pat.get("/api/price", "read", base="INS-EUR", quote="INS-USD"))["latest"]
    assert latest["price"] == "1.1534" and latest["at"] == "2025-11-20T16:00:00Z"
    assert latest["dataset"] == "truefx:daily"
    bars = body(pat.get("/api/bars", "read", base="INS-EUR", quote="INS-USD", interval="1d"))["bars"]
    assert len(bars) == 60 and bars[0]["time"] < bars[-1]["time"]
    assert {"open", "high", "low", "close"} <= set(bars[0])
    held = body(pat.get("/api/intervals", "read", base="INS-EUR", quote="INS-USD"))["intervals"]
    assert held == ["1d"]


def test_a_length_is_offered_over_the_charts_window_and_another_lengths_refusal_does_not_hide_it() -> None:
    pat, sidecar = client(read={"ACC-A"})
    held = body(pat.get("/api/intervals", "read", base="INS-EUR", quote="INS-USD"))
    assert held == {"intervals": ["1d"]}
    asked = {p.interval_ns: p.valid_until_ns - p.valid_from_ns for p in sidecar.asked if hasattr(p, "interval_ns")}
    day = 86_400 * 1_000_000_000
    assert asked[day] >= 500 * day, "the probe reads the chart's window, not the last two bars"
    assert set(asked) == {60 * 1_000_000_000, 3600 * 1_000_000_000, day}


def test_with_the_entitlement_withdrawn_the_panels_get_the_refusal_not_empty_data() -> None:
    pat, _ = client(Sidecar(entitled=False), read={"ACC-A"})
    for route, query in (("price", {}), ("bars", {"interval": "1d"}), ("intervals", {})):
        said = body(pat.get(f"/api/{route}", "read", base="INS-EUR", quote="INS-USD", **query))
        assert "not entitled to any dataset" in said["refused"]


def test_with_no_dataset_entitled_a_lookup_that_finds_nothing_says_what_is_missing() -> None:
    """With no data plugin entitled, the master holds no pair to watch or
    chart, so the picker, the watchlist and the chart have no price to refuse:
    the lookup says what is missing, and its tool says the same."""
    pat, _ = client(Sidecar(entitled=False), read={"ACC-A"})
    said = body(pat.get("/api/lookup", "read", q="XYZ/ABC"))
    assert said["found"] is None
    assert "not entitled to any dataset" in said["missing"]
    tool = pat.call_tool("read_instrument", {"query": "XYZ/ABC"}, level="read").data
    assert tool["found"] == [] and tool["missing"] == said["missing"]
    entitled, _ = client(read={"ACC-A"})
    assert body(entitled.get("/api/lookup", "read", q="XYZ/ABC"))["missing"] == ""
    assert entitled.call_tool("read_instrument", {"query": "XYZ/ABC"}, level="read").data["missing"] == ""


def test_a_word_no_ticker_names_is_found_by_its_symbol_at_a_source_the_desk_reads() -> None:
    """TQQQ's record carries no ticker, only its FIGI and its sources' own
    symbols: the lookup tries the word as each entitled source's symbol."""
    pat, sidecar = client(read={"ACC-A"})
    tool = pat.call_tool("read_instrument", {"query": "TQQQ"}, level="read").data
    assert [each["base"] for each in tool["found"]] == ["INS-TQQQ"] and tool["missing"] == ""
    assert tool["found"][0]["description"] == "ProShares UltraPro QQQ"
    asked = [(i.scheme, i.value, i.source) for p in sidecar.asked if hasattr(p, "identifiers") for i in p.identifiers]
    assert asked == [("ticker", "TQQQ", ""), ("symbol", "TQQQ", "alpaca")]
    found = body(pat.get("/api/lookup", "read", q="tqqq"))["found"]
    assert found["base"] == "INS-TQQQ" and found["label"] == "TQQQ"


def test_an_instrument_id_is_found_as_typed_whatever_its_form() -> None:
    """An ID a platform mints is a lower-case UUID with hyphens: the lookup
    reads the record by the ID as typed, never upper-cased."""
    pat, sidecar = client(read={"ACC-A"})
    tool = pat.call_tool("read_instrument", {"query": f" {SHARE} "}, level="read").data
    assert [each["base"] for each in tool["found"]] == [SHARE]
    assert tool["found"][0]["label"] == SHARE
    assert [p.instrument_id for p in sidecar.asked if hasattr(p, "instrument_id")] == [SHARE]
    assert not [p for p in sidecar.asked if hasattr(p, "identifiers")]
    assert body(pat.get("/api/lookup", "read", q=SHARE))["found"]["base"] == SHARE
    assert pat.call_tool("read_instrument", {"query": "INS-TQQQ"}, level="read").data["found"][0]["base"] == "INS-TQQQ"


def test_a_three_letter_word_no_currency_names_is_looked_up_as_a_ticker() -> None:
    """IBM is no ISO 4217 code the master holds: the word goes on to the
    ticker and the sources' symbols, and a currency's code stays a currency."""
    pat, sidecar = client(read={"ACC-A"})
    tool = pat.call_tool("read_instrument", {"query": "ibm"}, level="read").data
    assert [(each["label"], each["base"]) for each in tool["found"]] == [("IBM", SHARE)]
    asked = [(i.scheme, i.value, i.source) for p in sidecar.asked if hasattr(p, "identifiers") for i in p.identifiers]
    assert asked == [("iso4217", "IBM", ""), ("ticker", "IBM", "")]
    assert pat.call_tool("read_instrument", {"query": "EUR"}, level="read").data["found"][0]["base"] == "INS-EUR"
    assert pat.call_tool("read_instrument", {"query": "XYZ"}, level="read").data["found"] == []


def test_a_figi_is_found_as_a_share_class_figi_too() -> None:
    """A record may carry its share-class FIGI and no `figi`: the lookup asks
    the FIGI under both schemes."""
    pat, sidecar = client(read={"ACC-A"})
    tool = pat.call_tool("read_instrument", {"query": "BBG001S5S399"}, level="read").data
    assert [each["base"] for each in tool["found"]] == [SHARE]
    asked = [(i.scheme, i.value, i.source) for p in sidecar.asked if hasattr(p, "identifiers") for i in p.identifiers]
    assert asked == [("figi", "BBG001S5S399", ""), ("share_class_figi", "BBG001S5S399", "")]
    assert pat.call_tool("read_instrument", {"query": "BBG000QBB0J3"}, level="read").data["found"][0]["base"] == "INS-TQQQ"


def test_an_unknown_word_still_finds_nothing_and_says_what_is_missing_as_before() -> None:
    pat, _ = client(read={"ACC-A"})
    tool = pat.call_tool("read_instrument", {"query": "ZZZZ"}, level="read").data
    assert tool["found"] == [] and tool["missing"] == ""
    assert body(pat.get("/api/lookup", "read", q="ZZZZ")) == {"found": None, "missing": ""}
    withdrawn, _ = client(Sidecar(entitled=False), read={"ACC-A"})
    tool = withdrawn.call_tool("read_instrument", {"query": "ZZZZ"}, level="read").data
    assert tool["found"] == [] and "not entitled to any dataset" in tool["missing"]


def test_the_desk_is_served_under_open_and_view_and_refused_under_manage_or_nothing() -> None:
    pat, _ = client(read={"ACC-A"})
    for level in ("read", "write"):
        assert pat.get("/", level).status == 200
        assert pat.get("/api/me", level).status == 200
    for level in ("admin", ""):
        assert pat.get("/", level).status == 403
        refused = pat.get("/api/blotter", level)
        assert refused.status == 403
        # A read's refusal is said in JSON, as the desk's script reads one.
        assert body(refused) == {"refused": "The desk is served under Open and View."}
    assert pat.get("/datasets", "admin").status == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_no_route_takes_a_change(method) -> None:
    pat, sidecar = client(read={"ACC-A"})
    for path in ("/", "/api/blotter", "/api/orders", "/api/place", "/api/cancel"):
        assert pat.request(method, path, "write").status == 405
    assert not [m for m in sidecar.read if not m.startswith(("List", "Resolve"))]


def test_every_answer_carries_the_csp_and_it_names_no_outside_host() -> None:
    pat, _ = client(read={"ACC-A"})
    for path in ("/", "/assets/index-abc123.js", "/api/me", "/api/blotter"):
        headers = dict(pat.get(path, "read").headers)
        assert headers["content-security-policy"] == CSP
    for directive in CSP.split("; "):
        if directive.split()[0] in ("connect-src", "img-src", "font-src"):
            assert "https:" not in directive and "wss:" not in directive and "http:" not in directive


def test_only_a_file_named_by_its_content_is_kept_for_a_year(tmp_path) -> None:
    """A browser keeps an `immutable` file for a year without asking again,
    so only a name that changes with the file's content may say so: an
    upgraded bundle then has a new name. Any other file is revalidated."""
    (tmp_path / "popout.html").write_text("<!doctype html><title>Desk</title>")
    for name in ("desk.js", "desk.css", "desk-ABCD2345.js", "desk-WXYZ6789.css"):
        (tmp_path / "assets" / name).write_text("/* */")
    pat, _ = client(read={"ACC-A"})

    def cache(path: str) -> str:
        answer = pat.get(path, "read")
        assert answer.status == 200, path
        return dict(answer.headers)["cache-control"]

    assert cache("/assets/desk-ABCD2345.js") == "public, max-age=31536000, immutable"
    assert cache("/assets/desk-WXYZ6789.css") == "public, max-age=31536000, immutable"
    for fixed in ("/assets/desk.js", "/assets/desk.css", "/assets/index-abc123.js", "/popout.html"):
        assert cache(fixed) == "no-cache", fixed
    assert cache("/") == "no-store"


def test_the_wrapper_holds_no_order_act_and_no_outside_route() -> None:
    """Backs the declaration: the code calls no order operation and no
    HTTP client (open-meridian/ci/checks.sh greps the front end too)."""
    code = "\n".join(p.read_text() for p in SRC.glob("*.py"))
    acts = re.findall(r"\b(create_order|amend_order|cancel_order|release_order|create_placement|"
                      r"amend_placement|cancel_placement|record_execution|place_order)\b", code)
    assert acts == []
    assert not re.search(r"^\s*(import|from) (urllib\.request|http\.client|socket|requests|httpx|aiohttp)\b", code, re.M)


#: Each read the desk shows, by its route, and the read tool that answers
#: the same on the deployment's MCP surface. `me` is the person's own
#: session (their name and accounts), which an agent's session already holds.
PARITY = {
    "blotter": "read_blotter",
    "positions": "read_positions",
    "lookup": "read_instrument",
    "price": "read_latest_price",
    "intervals": "read_bar_lengths",
    "bars": "read_bars",
}


def test_every_read_the_desk_shows_has_its_read_tool_at_the_same_levels() -> None:
    tools = {tool.name: tool for tool in pages.tools}
    assert set(PARITY.values()) | {"read_datasets"} == set(tools)
    for name in PARITY.values():
        tool = tools[name]
        assert tool.reads and tool.method == "GET" and tool.path.startswith("/tools/"), name
        assert set(tool.levels) == set(SERVED), name


def test_each_read_tool_answers_what_its_panel_shows() -> None:
    pair = {"base": "INS-EUR", "quote": "INS-USD"}
    for level in ("write", "read"):
        pat, _ = client(read={"ACC-A"})
        blotter = pat.call_tool("read_blotter", level=level)
        assert blotter.status == 200 and blotter.outcome == "unchanged"
        shown = body(pat.get("/api/blotter", level))
        assert blotter.data["rows"] == shown["rows"] and blotter.data["changed_only"] is False
        assert blotter.data["since"] == shown["since"]
        held = pat.call_tool("read_positions", level=level).data["rows"]
        assert held == body(pat.get("/api/positions", level))["rows"]
        found = pat.call_tool("read_instrument", {"query": "eur/usd"}, level=level).data["found"]
        assert found == [body(pat.get("/api/lookup", level, q="eur/usd"))["found"]]
        assert pat.call_tool("read_instrument", {"query": "XYZ/ABC"}, level=level).data["found"] == []
        latest = pat.call_tool("read_latest_price", pair, level=level).data
        assert latest == body(pat.get("/api/price", level, **pair))["latest"]
        lengths = pat.call_tool("read_bar_lengths", pair, level=level).data
        assert lengths == body(pat.get("/api/intervals", level, **pair))
        bars = pat.call_tool("read_bars", {**pair, "interval": "1d"}, level=level).data
        drawn = body(pat.get("/api/bars", level, interval="1d", **pair))["bars"]
        assert bars["interval"] == "1d" and len(bars["bars"]) == len(drawn) == 60
        for exact, chart in zip(bars["bars"], drawn, strict=True):
            assert exact["time"] == chart["time"] and exact["dataset"] == chart["dataset"]
            # The chart takes numbers; the tool answers the lake's text, exact.
            for key in ("open", "high", "low", "close"):
                assert isinstance(exact[key], str) and float(exact[key]) == chart[key]


def test_the_blotter_and_positions_tools_are_cut_to_the_callers_accounts() -> None:
    pat, _ = client(read={"ACC-A"})
    sam, _ = client(read={"ACC-B"}, who="local|sam", name="Sam Example")
    for person, mine, theirs in ((pat, "ACC-A", "ACC-B"), (sam, "ACC-B", "ACC-A")):
        rows = person.call_tool("read_blotter").data["rows"]
        assert rows and {r["account"] for r in rows} == {mine}
        held = person.call_tool("read_positions").data["rows"]
        assert held and {h["account"] for h in held} == {mine}
        assert theirs not in json.dumps(rows) + json.dumps(held)
    nobody, _ = client(read=())
    assert nobody.call_tool("read_blotter").data["rows"] == []
    assert nobody.call_tool("read_positions").data["rows"] == []


def test_the_blotter_tool_reads_changed_since_and_refuses_a_token_it_never_handed_out() -> None:
    from meridian.plugin.v1 import operations_pb2 as ops

    pat, sidecar = client(read={"ACC-A"})
    halfway = token_of(ops.Watermark(partitions=[ops.PartitionSequence(partition="book-0", sequence=5)]))
    later = pat.call_tool("read_blotter", {"since": halfway}).data
    assert later["changed_only"] is True
    assert [r["id"] for r in later["rows"]] == [
        "PLC-A2", "ORD-A2", "EXE-A4", "PLC-A4", "ORD-A4", "EXE-A3", "PLC-A3", "ORD-A3",
    ]
    assert sidecar.asked[-1].since.partitions[0].sequence == 5
    refused = pat.call_tool("read_blotter", {"since": "not-a-token!"})
    assert refused.status == 422 and refused.json["fields"][0]["path"] == "since"


def test_a_read_tool_is_refused_as_its_panel_is() -> None:
    pair = {"base": "INS-EUR", "quote": "INS-USD"}
    pat, _ = client(Sidecar(entitled=False), read={"ACC-A"})
    for name, arguments in (
        ("read_latest_price", pair),
        ("read_bar_lengths", pair),
        ("read_bars", {**pair, "interval": "1d"}),
    ):
        refused = pat.call_tool(name, arguments)
        assert refused.status == 422 and refused.json["reason"] == "declined", name
        assert "not entitled to any dataset" in refused.json["detail"], name
    assert pat.call_tool("read_latest_price", {}).status == 422
    assert pat.call_tool("read_bars", {**pair, "interval": "1w"}).status == 422


def test_the_read_tools_are_not_served_under_manage_and_take_no_change() -> None:
    pat, _ = client(read={"ACC-A"})
    paths = ("/tools/blotter", "/tools/positions", "/tools/instrument?query=EUR",
             "/tools/latest-price?base=INS-EUR", "/tools/bar-lengths?base=INS-EUR", "/tools/bars?base=INS-EUR")
    for path in paths:
        route, _, query = path.partition("?")
        asked = dict(each.split("=") for each in query.split("&")) if query else {}
        assert pat.get(route, "admin", **asked).status == 403, path
        assert pat.get(route, "", **asked).status == 403, path
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert pat.request(method, route, "write").status == 405, (method, path)


def test_a_browser_reads_a_read_tool_as_a_page_of_the_same_rows() -> None:
    pat, _ = client(read={"ACC-A"})
    page = pat.get("/tools/blotter", "read").text
    assert "PLC-A2" in page and "<table" in page and "ACC-B" not in page
    assert "1.1534" in pat.get("/tools/latest-price", "read", base="INS-EUR", quote="INS-USD").text
    assert "INS-USD" in pat.get("/tools/instrument", "read", query="EUR/USD").text


# ── The entitlement held, and the live channel ────────────────────────────


def test_the_entitlement_answer_is_held_thirty_seconds_not_read_with_every_poll(monkeypatch) -> None:
    from desk import book

    now = [1000.0]
    monkeypatch.setattr(book.time, "monotonic", lambda: now[0])
    pat, sidecar = client(read={"ACC-A"})
    pair = {"base": "INS-EUR", "quote": "INS-USD"}
    listed = lambda: sidecar.read.count("ListDatasets")  # noqa: E731
    assert body(pat.get("/api/bars", "read", interval="1d", **pair))["bars"]
    assert body(pat.get("/api/bars", "read", interval="1d", **pair))["bars"]
    assert body(pat.get("/api/price", "read", **pair))["latest"]["price"] == "1.1534"
    assert listed() == 1, "the lake's listing is read once for every read in the window"
    now[0] += book.DATASETS_HELD - 1
    pat.get("/api/bars", "read", interval="1d", **pair)
    assert listed() == 1
    now[0] += 2
    pat.get("/api/bars", "read", interval="1d", **pair)
    assert listed() == 2, "and again once the window has passed"
    # An entitlement withdrawn is said within the window's length.
    sidecar.entitled = False
    now[0] += book.DATASETS_HELD
    assert "not entitled" in body(pat.get("/api/price", "read", **pair))["refused"]


def test_a_listing_that_failed_is_asked_again_once_its_thirty_seconds_have_passed(monkeypatch) -> None:
    from desk import book

    now = [1000.0]
    monkeypatch.setattr(book.time, "monotonic", lambda: now[0])
    pat, sidecar = client(read={"ACC-A"})
    answered = sidecar._operate
    failing = [True]

    async def operate(method, params):
        if method == "ListDatasets" and failing[0]:
            raise RuntimeError("the lake did not answer in time")
        return await answered(method, params)

    monkeypatch.setattr(sidecar, "_operate", operate)
    with pytest.raises(RuntimeError):
        pat.get("/api/price", "read", base="INS-EUR", quote="INS-USD")
    failing[0] = False
    # Held as an answer is, so a lake that is slow is not asked with every read.
    with pytest.raises(RuntimeError):
        pat.get("/api/price", "read", base="INS-EUR", quote="INS-USD")
    now[0] += book.DATASETS_HELD
    assert body(pat.get("/api/price", "read", base="INS-EUR", quote="INS-USD"))["latest"]["price"] == "1.1534"


def live(person, pairs: str = "INS-EUR:INS-USD"):
    answer = person.get("/live/desk", "read", pairs=pairs)
    assert answer.status == 200, answer.body
    return {row["key"]: row for row in body(answer)["rows"]}


def test_the_live_channel_is_worked_out_from_views_and_reads_nothing_again() -> None:
    pat, sidecar = client(read={"ACC-A"})
    rows = live(pat)
    price = rows["price:INS-EUR:INS-USD"]
    assert price["f"] == {
        "price": "1.1534",
        "kind": "close",
        "at": "2025-11-20T16:00:00Z",
        "recorded_at": "2025-11-20T16:00:01Z",
        "dataset": "truefx:daily",
    }
    assert price["source"] == "truefx:daily" and price["why"] == ""
    assert sidecar.subscribed == [("PricesRecorded", ("INS-EUR",)), ("PositionChanged", ("ACC-A",))]
    # A later price is delivered to the view; the channel says it with no read.
    reads = len(sidecar.read)
    sidecar.price("1.1600")
    assert live(pat)["price:INS-EUR:INS-USD"]["f"]["price"] == "1.1600"
    assert len(sidecar.read) == reads, "each view is read once, and kept current from what is delivered"
    assert pat.get("/live/desk", "admin", pairs="INS-EUR:INS-USD").status in (403, 404), "served under Open and View alone"


def test_the_live_channels_positions_are_cut_to_the_persons_accounts() -> None:
    pat, sidecar = client(read={"ACC-A"})
    rows = live(pat, "")
    mine = ["position:ACC-A:INS-EUR", "position:ACC-A:INS-GBP", "position:ACC-A:INS-USD"]
    assert list(rows) == mine
    assert rows["position:ACC-A:INS-EUR"]["f"]["quantity"] == "100000"
    assert "ACC-B" not in json.dumps(rows)
    sidecar.position("ACC-A", "INS-USD", "250")
    sidecar.position("ACC-B", "INS-USD", "999")
    rows = live(pat, "")
    assert sorted(rows) == mine
    assert rows["position:ACC-A:INS-USD"]["f"]["quantity"] == "250"


def test_a_person_with_no_account_opens_no_view_of_positions() -> None:
    nobody, sidecar = client(read=())
    assert live(nobody).keys() == {"price:INS-EUR:INS-USD"}
    assert [row for row, _ in sidecar.subscribed] == ["PricesRecorded"], "no account named is never every account"


def test_an_entitlement_withdrawn_while_the_channel_is_open_turns_its_prices_into_the_refusal(monkeypatch) -> None:
    from desk import book

    now = [1000.0]
    monkeypatch.setattr(book.time, "monotonic", lambda: now[0])
    pat, sidecar = client(read={"ACC-A"})
    assert live(pat)["price:INS-EUR:INS-USD"]["f"]["price"] == "1.1534"
    # Withdrawn: the view still holds the price it was delivered, and the
    # channel says the refusal the reads say, once the listing is read again.
    sidecar.entitled = False
    now[0] += book.DATASETS_HELD
    said = live(pat)["price:INS-EUR:INS-USD"]
    assert "not entitled" in said["why"] and said["f"] == {"refused": said["why"]}, said
    assert live(pat, "")["position:ACC-A:INS-EUR"]["f"]["quantity"] == "100000", "positions are no dataset's"
    # Entitled again: the price again.
    sidecar.entitled = True
    now[0] += book.DATASETS_HELD
    assert live(pat)["price:INS-EUR:INS-USD"]["f"]["price"] == "1.1534"


def test_the_live_channel_says_a_refusal_and_no_price_apart_and_refuses_what_names_no_pair() -> None:
    pat, _ = client(Sidecar(entitled=False), read={"ACC-A"})
    said = live(pat)["price:INS-EUR:INS-USD"]
    assert "not entitled" in said["why"] and said["f"] == {"refused": said["why"]}
    pat, _ = client(read={"ACC-A"})
    none = live(pat, "INS-EUR:INS-JPY")["price:INS-EUR:INS-JPY"]
    assert none["f"] == {} and none["why"] == "The lake holds no price for it yet."
    assert pat.get("/live/desk", "read", pairs="https://elsewhere").status == 422
    assert pat.get("/live/desk", "read", pairs=",".join(f"INS-{n}:" for n in range(101))).status == 422


def test_one_dataset_withdrawn_of_two_leaves_the_channel_the_price_of_the_one_still_entitled(monkeypatch) -> None:
    from desk import book

    now = [1000.0]
    monkeypatch.setattr(book.time, "monotonic", lambda: now[0])
    sidecar = Sidecar(latest_dataset="ecb:daily")
    pat, _ = client(sidecar, read={"ACC-A"})
    assert live(pat)["price:INS-EUR:INS-USD"]["f"]["dataset"] == "ecb:daily"
    # A later price from a second dataset: the view holds both, and the newer is shown.
    sidecar.also = {"ecb:daily"}
    sidecar.latest_dataset = "oanda:fx"
    sidecar.price("1.2000")
    now[0] += book.DATASETS_HELD
    shown = live(pat)["price:INS-EUR:INS-USD"]["f"]
    assert (shown["price"], shown["dataset"]) == ("1.2000", "oanda:fx")
    # An admin withdraws that dataset alone. The view keeps the row it was
    # delivered; the channel shows the price of the dataset still entitled.
    sidecar.withdrawn = {"oanda:fx"}
    now[0] += book.DATASETS_HELD
    shown = live(pat)["price:INS-EUR:INS-USD"]
    assert (shown["f"].get("price"), shown["f"].get("dataset")) == ("1.1534", "ecb:daily"), shown
    assert shown["source"] == "ecb:daily"


def test_a_listing_that_cannot_be_read_freezes_nothing_and_is_not_read_with_every_tick(monkeypatch) -> None:
    import asyncio

    import meridian
    import meridian.live
    from desk import book

    monkeypatch.setattr(meridian.live, "TICK_SECONDS", 0.05)
    monkeypatch.setattr(meridian.live, "CONFLATE_SECONDS", 0.01)
    # The book's own clock alone: the event loop keeps the machine's.
    now = [1000.0]
    monkeypatch.setattr(book, "_now", lambda: now[0])
    pat, sidecar = client(read={"ACC-A"})
    answered = sidecar._operate
    failing = [False]
    tried = [0]

    async def operate(method, params):
        if method == "ListDatasets" and failing[0]:
            tried[0] += 1
            raise RuntimeError("the lake did not answer in time")
        return await answered(method, params)

    monkeypatch.setattr(sidecar, "_operate", operate)

    async def followed() -> None:
        request = meridian.Request(
            method="GET",
            path="/live/desk/events",
            caller=pat.caller("read"),
            plugin=pat.plugin,
            query={"pairs": "INS-EUR:INS-USD"},
        )
        stream = (await pages.dispatch(request)).stream

        async def delivered() -> dict:
            """The rows of the next change, by key, within two seconds."""
            async for part in stream:
                if part.startswith(b"id:"):
                    data = json.loads(part.decode().split("data: ", 1)[1])
                    return {row["key"]: row for row in data["rows"]}
            raise AssertionError("the stream ended")

        try:
            first = await asyncio.wait_for(delivered(), 2)
            assert first["price:INS-EUR:INS-USD"]["f"]["price"] == "1.1534"
            # The lake stops answering its listing, past the time one is held.
            failing[0] = True
            now[0] += book.DATASETS_HELD + 1
            sidecar.position("ACC-A", "INS-USD", "250")
            changed = await asyncio.wait_for(delivered(), 2)
            assert changed["position:ACC-A:INS-USD"]["f"]["quantity"] == "250", "the book's change waits on the lake"
            assert "price:INS-EUR:INS-USD" not in changed, "the price is kept while the last listing is"
            await asyncio.sleep(0.5)  # ten ticks
            assert tried[0] == 1, f"the listing was read {tried[0]} times in ten ticks"
            # Past the time the last listing is kept, the prices say they are
            # not answered, and the positions still follow the book.
            now[0] += book.DATASETS_KEPT
            unread = await asyncio.wait_for(delivered(), 2)
            assert unread["price:INS-EUR:INS-USD"]["f"] == {"unanswered": "1"}, unread
            sidecar.position("ACC-A", "INS-USD", "300")
            assert (await asyncio.wait_for(delivered(), 2))["position:ACC-A:INS-USD"]["f"]["quantity"] == "300"
            # Answered again: the price again.
            failing[0] = False
            now[0] += book.DATASETS_HELD + 1
            again = await asyncio.wait_for(delivered(), 2)
            assert again["price:INS-EUR:INS-USD"]["f"]["price"] == "1.1534"
        finally:
            await stream.aclose()

    asyncio.run(followed())


def test_a_price_the_lake_did_not_answer_is_said_so_on_the_channel_not_as_no_price_held() -> None:
    sidecar = Sidecar()
    sidecar.asked_source = True
    pat, _ = client(sidecar, read={"ACC-A"})
    said = live(pat)["price:INS-EUR:INS-USD"]
    # As the read says it (`/api/price`), where the lake has asked the source.
    assert said["why"] == "The lake did not answer: truefx:daily: asked of its source, not answered yet.", said
    assert said["f"] == {}
    assert "did not answer" in body(pat.get("/api/price", "read", base="INS-EUR", quote="INS-USD"))["refused"]
    # The source answers and the price is delivered: shown.
    sidecar.asked_source = False
    sidecar.price("1.1600")
    assert live(pat)["price:INS-EUR:INS-USD"]["f"]["price"] == "1.1600"
