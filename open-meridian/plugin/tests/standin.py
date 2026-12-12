"""A stand-in for the plugin's sidecar, answering the book's, the lake's and
the master's reads here. The SDK's recorder, which the role class is bound
to.

**Demo data, marked as such.** Its answers come from fixtures/, written for
these tests in the SDK 0.38.0 messages' JSON form: `list_orders.json` a
`ListOrdersResult` (five orders in EUR/USD, GBP/USD and USD/JPY, their
placements and four fills on two accounts, ACC-A and ACC-B),
`list_positions.json` a `ListPositionsResult` (ACC-A's in the three pairs,
ACC-B's in one), and `list_bars.json` a `ListBarsResult` of sixty made-up
daily bars of EUR/USD. None is a recording of a market or of anybody's book. The same
bars but the last are answered in GBP too, at three quarters of their USD
figures, and a latest price of EUR in each, so a second pair has a chart of
its own; `latest_dataset` names another dataset for the latest prices, as a
deployment whose bars and latest price come from two sources answers.

**Views.** `subscribe` answers the SDK's own views over this stand-in
(`meridian.views._RecordedViews`): each read through it once, with no stream
behind it. `price` and `position` then hand the open views a delivery, as a
sidecar's stream would, and change what a later read answers; `bar` adds a
day to the bars.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import meridian
from google.protobuf import json_format
from meridian.plugin.v1 import operations_pb2 as ops
from meridian.suites import Recorder

FIXTURES = Path(__file__).parent / "fixtures"
DATASET = "truefx:daily"
CASH = {"EUR": "INS-EUR", "USD": "INS-USD", "GBP": "INS-GBP", "JPY": "INS-JPY"}
#: The latest price of EUR in USD the stand-in answers, and its time.
LATEST = "1.1534"
LATEST_NS = 1_796_745_600_000_000_000  # 2026-12-08T16:00:00Z
#: The latest price of EUR in GBP the stand-in answers, at the same time.
LATEST_GBP = "0.8712"
#: A listed security the master holds by its FIGI and by its sources' own
#: symbols, with no ticker, as the dev master holds TQQQ; the stand-in lists
#: the first of those sources' datasets as entitled.
LISTED = "INS-TQQQ"
LISTED_IDS = [("figi", "BBG000QBB0J3", ""), ("symbol", "TQQQ", "alpaca"), ("symbol", "TQQQ", "snaptrade")]
SYMBOLS_DATASET = "alpaca:daily"
#: A share the master holds under an ID in the form a platform mints (a
#: lower-case UUID), by a three-letter ticker and its share-class FIGI alone.
SHARE = "INS-3f2b9c1e-7a4d-4e8b-9c0f-5d6a1b2c3e4f"
SHARE_IDS = [("share_class_figi", "BBG001S5S399", ""), ("ticker", "IBM", "")]
#: Each listed record: its identifiers and its description.
RECORDS = {
    LISTED: (LISTED_IDS, "ProShares UltraPro QQQ"),
    SHARE: (SHARE_IDS, "International Business Machines"),
}


def fixture(name: str, message: Any) -> Any:
    return json_format.ParseDict(json.loads((FIXTURES / name).read_text()), message)


def wire(text: str) -> ops.Decimal:
    from decimal import Decimal

    amount = Decimal(text)
    scale = max(0, -int(amount.as_tuple().exponent))
    return ops.Decimal(low=int(amount.scaleb(scale)), scale=scale)


class _Named:
    def __getattr__(self, name: str) -> str:
        return name


class Sidecar(Recorder):
    identity = meridian.Identity("desk", roles=("reporting",))
    grants = meridian.Grants()

    def __init__(self, entitled: bool = True, orders: bool = True, latest_dataset: str = DATASET) -> None:
        super().__init__("desk")
        #: With the entitlement withdrawn the sidecar lists no dataset, as a
        #: deployment's does, and the lake answers not entitled.
        self.entitled = entitled
        self.orders = orders
        self.latest_dataset = latest_dataset
        self.read: list[str] = []
        self.asked: list[Any] = []
        #: Each view opened: its row and its subjects.
        self.subscribed: list[tuple[str, tuple[str, ...]]] = []
        self.latest = LATEST
        self.latest_ns = LATEST_NS
        self.sequence = 0
        self.added_bars = 0
        self.changed: list[ops.BookPosition] = []
        #: Datasets listed besides, and those an admin withdrew: not listed.
        self.also: set[str] = set()
        self.withdrawn: set[str] = set()
        #: The lake does not answer its listing.
        self.unlisted = False
        #: The lake holds no price yet: it has asked the dataset's source.
        self.asked_source = False

    @property
    def _acts(self) -> Any:
        """What the SDK's views read their snapshots through."""
        return self

    async def subscribe(self, row: str, *, subjects: Any = (), linger: float = 30.0, **narrowing: Any) -> Any:
        from meridian.views import selector

        self.subscribed.append((row, tuple(subjects)))
        return await self._standing_views().subscribe(selector(row, subjects=subjects, **narrowing), linger)

    def _deliver(self, row: str, arm: str, message: Any, subject: str, journal: Any = None) -> None:
        views = self._standing_views()
        for shared in list(views.by_id.values()):
            if shared.selector.row != row or subject not in shared.selector.subjects:
                continue
            delivery = ops.Delivery(meta=ops.DeliveryMeta(row=row, subscription_ids=[shared.subscription_id]))
            if journal is not None:
                delivery.meta.journal.CopyFrom(journal)
            getattr(delivery, arm).CopyFrom(message)
            views._apply(shared, delivery)

    def _price(self, quote: str, amount: str) -> ops.Price:
        return ops.Price(
            meta=ops.ObservationMeta(
                subjects=[ops.SubjectRef(entity_id=CASH["EUR"])],
                source=ops.Source(dataset=self.latest_dataset),
                valid_from_ns=self.latest_ns,
                recorded_at_ns=self.latest_ns + 1_000_000_000,
                sequence=self.sequence,
            ),
            kind=ops.PRICE_KIND_CLOSE,
            price=ops.Money(amount=wire(amount), instrument_id=CASH[quote]),
        )

    def price(self, amount: str) -> None:
        """A later price of EUR in USD, recorded a minute after the last:
        delivered to the views open on EUR, and what a read answers."""
        self.latest = amount
        self.latest_ns += 60 * 1_000_000_000
        self.sequence += 1
        self._deliver("PricesRecorded", "prices_recorded", ops.PricesRecordedEvent(price=self._price("USD", amount)), CASH["EUR"])

    def position(self, account: str, instrument: str, quantity: str) -> None:
        """A position changed in the book: delivered to the views open on
        its account, and what a later read answers."""
        self.sequence += 1
        held = ops.BookPosition(
            account_id=account,
            instrument_id=instrument,
            side=ops.HOLDING_SIDE_LONG,
            trade_date_quantity=wire(quantity),
            settled_quantity=wire(quantity),
            last_change=ops.JournalRef(partition="book-0", sequence=1_000_000 + self.sequence),
        )
        self.changed.append(held)
        self._deliver("PositionChanged", "position_changed", ops.PositionChangedEvent(position=held), account, held.last_change)

    def bar(self) -> None:
        """One more day of EUR/USD's bars."""
        self.added_bars += 1

    def _operations(self) -> Any:
        return _Named()

    async def _operate(self, method: Any, params: Any) -> Any:
        self.read.append(cast(str, method))
        self.asked.append(params)
        if method == "ListOrders":
            if not self.orders:
                return ops.ListOrdersResult(watermark=ops.Watermark(partitions=[ops.PartitionSequence(partition="book-0", sequence=1)]))
            result = fixture("list_orders.json", ops.ListOrdersResult())
            if params.since.ByteSize():
                # Changed since: what the stand-in holds past the watermark.
                after = params.since.partitions[0].sequence
                kept = [o for o in result.orders if o.last_change.sequence > after]
                del result.orders[:]
                result.orders.extend(kept)
                for name in ("placements", "executions"):
                    rows = [r for r in getattr(result, name) if r.last_change.sequence > after]
                    del getattr(result, name)[:]
                    getattr(result, name).extend(rows)
            return result
        if method == "ListPositions":
            result = fixture("list_positions.json", ops.ListPositionsResult())
            result.positions.extend(self.changed)
            return result
        if method == "ListDatasets":
            if self.unlisted:
                raise RuntimeError("the lake did not answer in time")
            if not self.entitled:
                return ops.ListDatasetsResult()
            held = sorted(({DATASET, self.latest_dataset, SYMBOLS_DATASET} | self.also) - self.withdrawn)
            return ops.ListDatasetsResult(
                datasets=[ops.DatasetRef(dataset=each, vendor=each.split(":")[0]) for each in held],
                entitlements=[ops.DatasetEntitlement(dataset=each, allowed=True) for each in held],
            )
        if method == "ResolveIdentifier":
            ident = params.identifiers[0]
            if ident.scheme == "iso4217" and ident.value in CASH:
                return ops.ResolveIdentifierResult(found=True, instrument_id=CASH[ident.value])
            for held, (ids, _) in RECORDS.items():
                if (ident.scheme, ident.value, ident.source) in ids:
                    # The master matches an identifier's source exactly.
                    return ops.ResolveIdentifierResult(found=True, instrument_id=held)
            return ops.ResolveIdentifierResult(found=False)
        if method == "ResolveInstrument":
            if params.instrument_id in RECORDS:
                # The master reads a record by its ID exactly, case and all.
                ids, description = RECORDS[params.instrument_id]
                return ops.ResolveInstrumentResult(
                    found=True,
                    instrument=ops.InstrumentRecord(
                        instrument_id=params.instrument_id,
                        identifiers=[ops.Identifier(scheme=k, value=v, source=src) for k, v, src in ids],
                        asset_class=ops.ASSET_CLASS_EQUITY,
                        currency="USD",
                        description=description,
                    ),
                )
            codes = {v: k for k, v in CASH.items()}
            code = codes.get(params.instrument_id)
            if code is None:
                return ops.ResolveInstrumentResult(found=False)
            return ops.ResolveInstrumentResult(
                found=True,
                instrument=ops.InstrumentRecord(
                    instrument_id=params.instrument_id,
                    identifiers=[ops.Identifier(scheme="iso4217", value=code)],
                    asset_class=ops.ASSET_CLASS_CASH,
                    currency=code,
                    description=f"{code} cash",
                ),
            )
        if method == "ListPrices":
            if self.asked_source:
                return ops.ListPricesResult(
                    unanswered=[ops.Unanswered(dataset=DATASET, reason=ops.UNANSWERED_REASON_ASKED_SOURCE)]
                )
            if not self.entitled:
                return ops.ListPricesResult(
                    unanswered=[ops.Unanswered(dataset=DATASET, reason=ops.UNANSWERED_REASON_NOT_ENTITLED)]
                )
            return ops.ListPricesResult(
                prices=[self._price(quote, amount) for quote, amount in (("USD", self.latest), ("GBP", LATEST_GBP))]
            )
        if method == "ListBars":
            if not self.entitled:
                return ops.ListBarsResult(
                    unanswered=[ops.Unanswered(dataset=DATASET, reason=ops.UNANSWERED_REASON_NOT_ENTITLED)]
                )
            if params.interval_ns != 86_400 * 1_000_000_000:
                # Daily bars alone, as a data plugin recording days answers:
                # any other length is declined, its source silent.
                return ops.ListBarsResult(
                    unanswered=[ops.Unanswered(dataset=DATASET, reason=ops.UNANSWERED_REASON_SOURCE_SILENT)]
                )
            result = fixture("list_bars.json", ops.ListBarsResult())
            day = 86_400 * 1_000_000_000
            for _ in range(self.added_bars):
                later = result.bars.add()
                later.CopyFrom(result.bars[len(result.bars) - 2])
                later.meta.valid_from_ns += day
                later.meta.valid_until_ns += day * bool(later.meta.valid_until_ns)
            for bar in list(result.bars)[:-1]:
                # The same days in GBP, at three quarters of the USD
                # figures, but the last: EUR/GBP's chart ends a day before
                # EUR/USD's.
                copy = result.bars.add()
                copy.CopyFrom(bar)
                for side in ("open", "high", "low", "close"):
                    getattr(copy, side).instrument_id = CASH["GBP"]
                    getattr(copy, side).amount.low = getattr(copy, side).amount.low * 3 // 4
            return result
        raise AssertionError(f"the desk read {method}, which no stand-in here answers")
