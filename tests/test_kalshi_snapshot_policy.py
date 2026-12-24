"""The Kalshi snapshot round collects only markets that can become forecast
targets (PAP 9.26).

Regression for 2026-09-02/03, when the venue fell out of the forecastable
population for two days. Nothing had broken: the NFL/NCAA season listed 4,333
new Kalshi sports markets in ten days, sports reached 73% of the venue's
snapshotted tiers, and the tail round stopped fitting inside guardrail 13's
90-minute freshness bound -- so 4,211 economics/politics markets were skipped
at forecast time on stale prices and Kalshi's forecast count fell from
19,895/day to 7,915. Every one of those sports markets was already excluded
from forecasting by §3's null-control policy, so the entire budget overrun
bought nothing.

Async collector functions are driven via asyncio.run() from plain `def test_*`
(pytest-asyncio is not a project dependency), mirroring the rest of this
suite's collector tests.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from lab.api.kalshi import KalshiMarket
from lab.collect.kalshi_collector import (
    NULL_CONTROL_SNAPSHOT_MARGIN,
    assign_kalshi_tier,
    drop_unsampled_sports,
    snapshot_kalshi,
    tracked_kalshi_markets_by_ids,
)
from lab.forecast import null_control_ids
from lab.store import db
from lab.store.snapshots import SnapshotStore
from lab.util import load_config, now_utc


class FakeKalshiClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def market(self, ticker: str) -> KalshiMarket:
        self.calls.append(ticker)
        return KalshiMarket.model_validate({
            "ticker": ticker,
            "event_ticker": ticker.rsplit("-", 1)[0],
            "title": "q?",
            "status": "active",
            "result": "",
            "yes_bid_dollars": "0.4500",
            "yes_ask_dollars": "0.4700",
            "last_price_dollars": "0.4600",
        })


@pytest.fixture()
def config(tmp_path):
    cfg = load_config()
    cfg["storage"] = {
        "db_path": str(tmp_path / "lab.db"),
        "snapshots_dir": str(tmp_path / "snapshots"),
        "models_dir": str(tmp_path / "models"),
        "logs_dir": str(tmp_path / "logs"),
        "reports_dir": str(tmp_path / "reports"),
    }
    return cfg


@pytest.fixture()
def conn(config):
    c = db.connect(config["storage"]["db_path"])
    yield c
    c.close()


def _seed(conn, ticker, category, tier="tail", venue="kalshi"):
    cid = db.venue_condition_id(venue, ticker)
    # Relative, not a calendar date: the Kalshi watcher also checks markets past
    # their end date, so from 2026-12-31 a fixed end date of that day put every
    # seeded market, open or not, in front of it.
    end_date = (now_utc() + timedelta(days=400)).isoformat(timespec="seconds")
    db.upsert_market(conn, {
        "condition_id": cid, "venue": venue, "venue_native_id": ticker,
        "slug": None, "question": "q?", "category": category, "description": "d",
        "end_date_iso": end_date,
        "token_id_yes": None, "token_id_no": None, "neg_risk": 0,
        "active": 1, "closed": 0, "liquidity_num": 0.0, "volume_num": 0.0,
        "tier": tier,
    })
    return cid


def _seed_universe(conn, n_sports=200, n_other=5):
    """The production shape: sports vastly outnumbering everything else."""
    for i in range(n_sports):
        _seed(conn, f"KXNFLRACE-26SEP0{i % 9}-T{i}", "sports")
    for i in range(n_other):
        _seed(conn, f"KXCPI-26SEP-T{i}", "economics")
    conn.commit()


def test_the_round_snapshots_the_sample_and_no_other_sports(config, conn):
    """THE regression test: the round must cost what the research population
    costs, not what the venue happens to list."""
    _seed_universe(conn)
    sampled = null_control_ids(conn, config)
    assert sampled, "fixture must produce a non-empty null-control sample"
    # The round collects the sample plus its margin (PAP 9.36), so a market
    # entering the sample at its edge before the forecast pass has a price.
    collected = null_control_ids(conn, config, margin=NULL_CONTROL_SNAPSHOT_MARGIN)
    assert sampled <= collected

    kalshi = FakeKalshiClient()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    asyncio.run(snapshot_kalshi(kalshi, conn, store, config, tier="tail"))

    fetched = {db.venue_condition_id("kalshi", t) for t in kalshi.calls}
    sports = {r["condition_id"] for r in conn.execute(
        "SELECT condition_id FROM markets WHERE category = 'sports'")}
    econ = {r["condition_id"] for r in conn.execute(
        "SELECT condition_id FROM markets WHERE category = 'economics'")}

    assert fetched & sports == collected, "exactly the sample and its margin, no more, no fewer"
    assert econ <= fetched, "the research population must not lose coverage"
    assert len(fetched) == len(econ) + len(collected)


def test_the_config_flag_restores_the_previous_behaviour(config, conn):
    """A population change needs an off switch that is byte-identical to what
    ran before it, or it cannot honestly be called reversible."""
    _seed_universe(conn)
    config["universe"]["null_control"]["snapshot_unsampled"] = True

    kalshi = FakeKalshiClient()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    asyncio.run(snapshot_kalshi(kalshi, conn, store, config, tier="tail"))

    assert len(kalshi.calls) == 205


def test_the_null_control_pool_is_not_narrowed_by_the_policy(config, conn):
    """The load-bearing config fact, asserted so it cannot be changed silently.

    A market that stops being snapshotted has no measured depth, so tiering
    falls back to venue-reported figures. Kalshi's fallback tail bar is
    volume 0 / open interest 0, which every market clears -- so an unsampled
    sports market stays in `tier IN ('liquid','tail')` and stays drawable by
    `null_control_ids`. Raise that bar and this change would start selecting
    its own control: markets dropped from snapshotting would fall out of the
    pool and could never be sampled again. That is also why the policy is
    wired to Kalshi and not to Polymarket, whose fallback tail bar is real.
    """
    tail = config["venues"]["kalshi"]["tiers"]["tail"]
    assert tail["min_volume"] == 0 and tail.get("min_open_interest", 0) == 0

    m = KalshiMarket.model_validate({
        "ticker": "KXNFLRACE-26SEP01-T1", "title": "q?", "status": "active",
        "result": "", "volume_fp": "0", "open_interest_fp": "0",
    })
    assert assign_kalshi_tier(m, config, depth_usd=None) == ("tail", None)

    _seed_universe(conn)
    before = null_control_ids(conn, config)
    kalshi = FakeKalshiClient()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    asyncio.run(snapshot_kalshi(kalshi, conn, store, config, tier="tail"))
    assert null_control_ids(conn, config) == before


def test_the_matched_pair_job_is_never_filtered(config, conn):
    """Phase 17 item 3's per-pair capture takes an explicit condition_id list
    and serves the lead-lag hypothesis (PAP H3), which reads the price series
    itself -- not any forecast written against it. A confirmed sports pair
    must keep its high-frequency legs."""
    cid = _seed(conn, "KXNFLGAME-26SEP01-T1", "sports")
    conn.commit()
    assert [r["condition_id"] for r in tracked_kalshi_markets_by_ids(conn, [cid])] == [cid]


def test_polymarket_rows_are_left_alone(config, conn):
    """Scoped to Kalshi deliberately -- see drop_unsampled_sports."""
    poly = _seed(conn, "0xpoly1", "sports", venue="polymarket")
    conn.commit()
    rows = [{"condition_id": poly, "category": "sports", "venue": "polymarket"}]
    kept, dropped = drop_unsampled_sports(conn, config, rows)
    assert dropped == 0 and kept == rows, (
        "the helper filters what it is given; the Kalshi round is the only caller "
        "that gives it markets, and status.py passes it Kalshi rows only"
    )


def test_status_reports_the_working_set_not_just_the_tracked_count(config, conn):
    """`tracked` would otherwise read 16,164 for a round that fetches 4,411 --
    the same "the number on the dashboard is not the number the job works
    through" failure this file's resolution-backlog comment already records."""
    from lab.collect.status import gather_status

    _seed_universe(conn)
    _seed(conn, "0xpolysport", "sports", venue="polymarket")
    conn.commit()
    conn.close()

    c2 = db.connect(config["storage"]["db_path"])
    kalshi_sampled = {cid for cid in null_control_ids(
        c2, config, margin=NULL_CONTROL_SNAPSHOT_MARGIN) if cid.startswith("kalshi:")}
    c2.close()

    tail = gather_status(config)["tiers"]["tail"]
    assert tail["tracked_markets"] == 206
    assert tail["unsampled_sports"] == 200 - len(kalshi_sampled), (
        "Polymarket's sports market must not be counted -- the policy is Kalshi-only"
    )
    assert tail["snapshot_targets"] == 206 - tail["unsampled_sports"]


def test_a_round_with_no_sports_costs_nothing_extra(config, conn):
    """No sampling query when there is nothing to sample against -- the
    liquid round is mostly economics and should not pay for the policy."""
    for i in range(3):
        _seed(conn, f"KXCPI-26SEP-T{i}", "economics", tier="liquid")
    conn.commit()
    rows = [dict(r) for r in conn.execute(
        "SELECT condition_id, category, venue FROM markets")]
    kept, dropped = drop_unsampled_sports(conn, config, rows)
    assert dropped == 0 and kept is rows


# --- bulk snapshot fetch (2026-09-25) ----------------------------------------

class _BulkClient:
    """Implements both the bulk and the per-market call, counting each."""

    def __init__(self, cap=None, fail_bulk=False):
        self.cap, self.fail_bulk = cap, fail_bulk
        self.bulk_calls: list[int] = []
        self.single_calls: list[str] = []

    def _m(self, ticker):
        return KalshiMarket.model_validate({
            "ticker": ticker, "title": "q?", "status": "active", "result": "",
            "yes_bid_dollars": "0.4500", "yes_ask_dollars": "0.4700",
            "last_price_dollars": "0.4600",
        })

    async def markets_by_tickers(self, tickers):
        self.bulk_calls.append(len(tickers))
        if self.fail_bulk:
            raise RuntimeError("unreadable response")
        served = tickers if self.cap is None else tickers[: self.cap]
        return {t: self._m(t) for t in served}

    async def market(self, ticker):
        self.single_calls.append(ticker)
        return self._m(ticker)


def _econ_universe(conn, n):
    for i in range(n):
        _seed(conn, f"KXCPI-26OCT-T{i}", "economics")
    conn.commit()


def test_a_tail_round_costs_one_request_per_hundred_markets(config, conn):
    """The tail round was ~8,200 requests an hour against an 8 req/s budget
    the liquid tier's order books were already spending; the same market
    objects come back ~100 to a request."""
    _econ_universe(conn, 250)
    client = _BulkClient()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    written = asyncio.run(snapshot_kalshi(client, conn, store, config, tier="tail"))
    assert written == 250
    assert sorted(client.bulk_calls) == [50, 100, 100]
    assert client.single_calls == [], "no per-market request when the bulk call covered it"


def test_tickers_the_bulk_call_did_not_return_are_fetched_one_by_one(config, conn):
    """The venue's cap on tickers per request is undocumented. If it is lower
    than ours, the remainder must degrade to the old per-market cost -- never
    to a silent coverage gap in the snapshot archive."""
    _econ_universe(conn, 30)
    client = _BulkClient(cap=20)
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    written = asyncio.run(snapshot_kalshi(client, conn, store, config, tier="tail"))
    assert written == 30
    assert len(client.single_calls) == 10


def test_a_failed_bulk_request_falls_back_to_per_market(config, conn):
    _econ_universe(conn, 12)
    client = _BulkClient(fail_bulk=True)
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    written = asyncio.run(snapshot_kalshi(client, conn, store, config, tier="tail"))
    assert written == 12 and len(client.single_calls) == 12


def test_a_market_the_venue_reports_closed_is_flagged_for_the_watcher(config, conn):
    """The sync only lists open markets, so an early-closed Kalshi market kept
    active=1, closed=0 and the watcher would not look at it until its
    scheduled close. The round already holds each market's status: a market no
    longer trading is flagged closed there, at no extra request (2026-09-29)."""
    from lab.collect.kalshi_collector import unresolved_kalshi_markets

    class ClosingClient(FakeKalshiClient):
        async def market(self, ticker):
            m = await super().market(ticker)
            return m.model_copy(update={"status": "determined"}) if ticker.endswith("T0") else m

    _seed(conn, "KXCPI-26SEP-T0", "economics")
    _seed(conn, "KXCPI-26SEP-T1", "economics")
    conn.commit()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    asyncio.run(snapshot_kalshi(ClosingClient(), conn, store, config, tier="tail"))

    flags = {r["condition_id"]: (r["active"], r["closed"]) for r in conn.execute(
        "SELECT condition_id, active, closed FROM markets")}
    assert flags["kalshi:KXCPI-26SEP-T0"] == (0, 1)
    assert flags["kalshi:KXCPI-26SEP-T1"] == (1, 0)
    assert [m["condition_id"] for m in unresolved_kalshi_markets(conn)] == ["kalshi:KXCPI-26SEP-T0"]


def test_the_matched_pair_job_skips_legs_that_stopped_trading(config, conn):
    """A confirmed pair outlives its markets: 71 of 212 Polymarket legs were
    being requested every two minutes for a 404 order book, which overran the
    round and made APScheduler skip 38% of firings (2026-09-29)."""
    from lab.collect.snapshots import tracked_markets_by_ids

    open_k = _seed(conn, "KXCPI-26SEP-T1", "economics")
    done_k = _seed(conn, "KXCPI-26SEP-T2", "economics")
    for cid, token in (("0xopen", "tok-open"), ("0xdone", "tok-done")):
        db.upsert_market(conn, {
            "condition_id": cid, "slug": None, "question": "q?", "category": "economics",
            "description": "d", "end_date_iso": None, "token_id_yes": token,
            "token_id_no": None, "neg_risk": 0, "active": 1, "closed": 0,
            "liquidity_num": 1.0, "volume_num": 1.0, "tier": "liquid",
        })
    conn.execute("UPDATE markets SET active = 0, closed = 1 WHERE condition_id IN (?, ?)",
                 (done_k, "0xdone"))
    conn.commit()

    assert [r["condition_id"] for r in tracked_kalshi_markets_by_ids(conn, [open_k, done_k])] \
        == [open_k]
    assert [r["condition_id"] for r in tracked_markets_by_ids(conn, ["0xopen", "0xdone"])] \
        == ["0xopen"]


def _status_error(code):
    import httpx

    request = httpx.Request("GET", "https://example.invalid/markets")
    return httpx.HTTPStatusError("refused", request=request,
                                 response=httpx.Response(code, request=request))


def test_a_rate_limited_bulk_request_is_not_repeated_market_by_market(config, conn):
    """2026-12-20..24: every chunk refused with 429 became 100 single requests,
    which drew the next 429s, and the liquid rounds fell from ~265 to ~192 a
    day. The next round asks again, 100 to a request."""
    class Client(_BulkClient):
        async def markets_by_tickers(self, tickers):
            self.bulk_calls.append(len(tickers))
            if len(self.bulk_calls) == 1:
                raise _status_error(429)
            return {t: self._m(t) for t in tickers}

    _econ_universe(conn, 150)
    client = Client()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    written = asyncio.run(snapshot_kalshi(client, conn, store, config, tier="tail"))
    assert client.single_calls == []
    assert written == 50, "the chunk that was served"

    # A request the venue rejects as such is not a budget problem: per market.
    class Rejecting(_BulkClient):
        async def markets_by_tickers(self, tickers):
            raise _status_error(400)

    rejecting = Rejecting()
    asyncio.run(snapshot_kalshi(rejecting, conn, store, config, tier="tail"))
    assert len(rejecting.single_calls) == 150


def test_liquid_ladders_come_a_hundred_to_a_request(config, conn):
    from lab.api.kalshi import _parse_book

    class Client(_BulkClient):
        book_calls: list[int] = []

        async def orderbooks_by_tickers(self, tickers):
            self.book_calls.append(len(tickers))
            return {t: _parse_book(t, {"yes_dollars": [["0.4500", "10.00"]],
                                       "no_dollars": [["0.5300", "20.00"]]})
                    for t in tickers if not t.endswith("T3")}

        async def orderbook(self, ticker):
            raise AssertionError("a single ladder request")

    for i in range(130):
        _seed(conn, f"KXCPI-26OCT-T{i}", "economics", tier="liquid")
    conn.commit()
    client = Client()
    store = SnapshotStore(config["storage"]["snapshots_dir"])
    assert asyncio.run(snapshot_kalshi(client, conn, store, config, tier="liquid")) == 130
    assert sorted(client.book_calls) == [30, 100]
    from lab.store.snapshots import utc_date_str
    from lab.util import now_utc
    df = store.read_range([utc_date_str(now_utc())]).sort("condition_id")
    by_id = {r["condition_id"]: r for r in df.to_dicts()}
    with_book = by_id["kalshi:KXCPI-26OCT-T0"]
    ladders = [k for k, v in with_book.items() if isinstance(v, str) and v.startswith("[")]
    assert len(ladders) == 2, "both sides of the book reach the archive"
    omitted = by_id["kalshi:KXCPI-26OCT-T3"]
    assert all(omitted[k] is None for k in ladders) and omitted["mid"] is not None
