"""Kalshi collector: market discovery/tiering, snapshot loop, resolution
watcher -- the Kalshi analog of universe.py / snapshots.py / resolutions.py
(brief section 3, Phase 10).

Assumptions (guardrail 1 -- stated rather than silently picked):

1. Discovery is deliberately NOT a bulk `/markets` scan. The unfiltered feed is
   flooded with sub-24h crypto price-target markets and multivariate combo
   markets that the brief's universe policy excludes outright (martingale
   underlyings; "ALL crypto/equity price-target markets at any horizon").
   Instead we walk `config['venues']['kalshi']['category_map']` -> per-category
   `/series` -> per-series `/markets`, explicitly skipping
   `excluded_series_categories` even if such a category were reachable another
   way, and capping total series processed per cycle via `max_series_per_sync`.
2. Tiering mirrors `assign_tier_with_category` in collect/universe.py exactly,
   just against Kalshi's own config['venues']['kalshi']['tiers'] thresholds
   (liquid requires BOTH liquidity and volume to clear; tail requires BOTH to
   clear the (lower) tail thresholds; else ignored).
3. Kalshi's `/markets` response gives no order-book depth (unlike Polymarket's
   `/book`), so `bid_depth_usd`/`ask_depth_usd` are always None for Kalshi
   snapshot rows. Nothing in the current model set reads book depth for
   non-Polymarket venues; if a future model needs it, it would come from a
   separate orderbook endpoint, not from here.
4. Kalshi has no UMA-style dispute window. A market is treated as finally
   resolved exactly when `status == 'finalized'` and `result` is 'yes' or
   'no' (empty string means "not yet settled" per the live-verified shape);
   `disputed` is always recorded False for Kalshi rows.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Callable

from lab.api.http import describe_error, is_retryable
from lab.api.kalshi import KalshiClient, KalshiMarket
from lab.collect.categories import load_categories
from lab.store import db
from lab.store.snapshots import SnapshotStore, floor_ts_bucket
from lab.util import now_utc, now_utc_iso, parse_venue_ts

log = logging.getLogger(__name__)

_OPEN_STATUSES = ("active", "initialized")
_CLOSED_STATUSES = ("finalized", "closed")
# Statuses in which trading is over, whether or not the outcome is final yet.
_TRADING_OVER_STATUSES = ("closed", "determined", "disputed", "amended", "finalized")


def assign_kalshi_tier(m: KalshiMarket, config: dict[str, Any],
                       depth_usd: float | None = None) -> tuple[str, str | None]:
    """Tier a Kalshi market, on our own measured order-book depth where we have
    it and on traded volume / open interest where we do not.

    This is deliberately the SAME rule and the SAME thresholds
    (`universe.tiers.*.min_depth_usd`) `assign_tier_with_category` applies to
    Polymarket -- Phase 17 item 2's whole point is that a tier means "this much
    real depth", not "this venue's self-reported field cleared a venue-specific
    number". The two distributions turned out close enough to share one bar:
    measured 2026-08-10, p25/p50 depth was $10/$45 on Kalshi against $9/$66 on
    Polymarket.

    The fallback exists because depth is only knowable after a market has been
    snapshotted at least once, and 1,715 of 4,803 Kalshi markets had no depth at
    all on that date (a quote with no size). It is NOT Kalshi's
    `liquidity_dollars`, which reads 0.0 for every market they publish -- keying
    the liquid gate on that is what kept the entire venue out of the liquid tier,
    and out of the shadow portfolio with it, until 2026-08-09.

    Returns (tier, reason_code), mirroring `assign_tier_with_category`:
    reason_code is populated only for 'ignored', so the caller can record it in
    `universe_log` (Phase 15).
    """
    tiers = config["universe"]["tiers"]
    if depth_usd is not None:
        if depth_usd >= tiers["liquid"]["min_depth_usd"]:
            return "liquid", None
        if depth_usd >= tiers["tail"]["min_depth_usd"]:
            return "tail", None
        return "ignored", "low_liquidity"

    fallback = config["venues"]["kalshi"]["tiers"]
    vol = m.volume_fp or 0.0
    oi = m.open_interest_fp or 0.0
    liquid = fallback["liquid"]
    if vol >= liquid["min_volume"] and oi >= liquid.get("min_open_interest", 0):
        return "liquid", None
    tail = fallback["tail"]
    if vol >= tail["min_volume"] and oi >= tail.get("min_open_interest", 0):
        return "tail", None
    return "ignored", "low_liquidity"


def kalshi_market_row(m: KalshiMarket, category: str) -> dict[str, Any]:
    return {
        "condition_id": db.venue_condition_id("kalshi", m.ticker),
        "venue": "kalshi",
        "venue_native_id": m.ticker,
        "slug": None,
        "question": m.title,
        "category": category,
        "description": m.rules_primary,
        "end_date_iso": m.close_time or m.expiration_time,
        "token_id_yes": None,
        "token_id_no": None,
        "neg_risk": 0,
        "active": int(m.status in _OPEN_STATUSES),
        "closed": int(m.status in _CLOSED_STATUSES),
        "liquidity_num": m.liquidity_dollars,
        "volume_num": m.volume_fp,
        "volume_24h_num": m.volume_24h_fp,   # Phase 15 forecast covariate

    }


def _series_sync_order(conn, candidates: list[tuple[str, str]], max_series: int,
                       discovery_share: float = 0.2) -> list[str]:
    """Which series this cycle syncs: mostly the stalest ones we know carry
    markets, plus a small discovery slice of ones we have never seen.

    `max_series_per_sync` bounds each cycle for politeness, but the loop it
    bounded walked a fixed category/API order and stopped at the cap -- so the
    same head was re-synced hourly and the tail was never reached. Measured
    2026-08-10 across 5,009 Kalshi markets in ~285 series: 82% unsynced for 3+
    days, and 1,772 still flagged active past their end date, because only a
    sync clears that flag.

    The budget has to be SPLIT rather than simply staleness-ordered, and that
    is not obvious -- ordering never-synced first (the resolution watcher's
    rule, which is right there) starves the productive series here: Kalshi's
    /series listing returns 10,502 series against the ~285 that actually carry
    open markets, so a never-seen-first rotation spends every cycle on empty
    ones. The first cycle that shipped that ordering synced 40 series and saw
    zero markets. The series payload carries no volume or open-market count, so
    empties cannot be filtered out cheaply -- hence a reserved slice instead.

    Known series are ordered oldest-synced first, so ~285 of them turn over in
    about nine cycles. Unseen ones are ordered by the series' own
    `last_updated_ts` (most recent first), which needs no persisted cursor and
    puts genuinely active new series ahead of dormant ones.
    """
    if not candidates:
        return []
    # Deduplicate first, or the cap budgets slots rather than series. Measured
    # on the first cycle after the cursor shipped (2026-09-08): 40 series were
    # walked and only 33 distinct ones reached the cursor table, so ~17% of an
    # hourly budget went on fetching the same series twice -- and the rotation
    # arithmetic that justifies a ~26-hour worst case silently assumed 40.
    # Duplicates arise because the candidate list is accumulated across every
    # configured category and a series can be returned by more than one.
    _first_seen: dict[str, str | None] = {}
    for _t, _u in candidates:
        if _t not in _first_seen:
            _first_seen[_t] = _u
    candidates = list(_first_seen.items())
    rows = conn.execute(
        """
        SELECT substr(venue_native_id, 1, instr(venue_native_id || '-', '-') - 1) AS series,
               MAX(last_synced_ts) AS synced
        FROM markets WHERE venue = 'kalshi' GROUP BY series
        """
    ).fetchall()
    seen = {r["series"]: r["synced"] for r in rows if r["series"]}
    # The ROTATION key is our own attempt cursor; the PARTITION key stays
    # `seen`. They must not be the same thing, and that is the whole subtlety
    # here (2026-09-08). Ordering by MAX(last_synced_ts) meant a series that
    # returns no open markets advanced nothing, stayed oldest, and -- Python's
    # sort being stable -- was handed back at the head of every single cycle:
    # 231 dead series against ~32 known slots pinned the queue completely, and
    # the 606 series that actually carry open markets went unvisited for a
    # measured median of 383 hours against a designed 26.
    #
    # Re-keying `seen` itself on attempts would have been the tempting one-line
    # version and is wrong: membership would then include every series a
    # discovery slot ever touched, migrating ~10,700 dormant series out of
    # `unseen` and into `known` -- which is precisely the never-seen-first
    # rotation this docstring already records shipping and failing.
    cursor = {
        r["series"]: r["attempted_ts"]
        for r in conn.execute("SELECT series, attempted_ts FROM kalshi_series_sync")
    }

    known = [(t, u) for t, u in candidates if t in seen]
    unseen = [(t, u) for t, u in candidates if t not in seen]
    # Fall back to the old key while the cursor table is still filling, so the
    # first cycles after deploy stay ordered rather than arbitrary.
    known.sort(key=lambda tu: cursor.get(tu[0]) or seen.get(tu[0]) or "")
    # The discovery half was wedged the same way, on a key we do not own
    # (2026-09-08, PAP 9.29). Ordering unseen series by the venue's
    # `last_updated_ts` alone means a series that yields nothing keeps whatever
    # position that key gives it forever, so the discovery slice re-walked the
    # same head every cycle and never reached the pool it exists to sweep.
    # Two passes, relying on sort stability: venue recency first, then the
    # attempt cursor -- never-attempted series (absent from the cursor, so "")
    # stay ahead of already-walked ones and keep their recency ordering among
    # themselves, while a walked-and-empty series rotates to the back.
    unseen.sort(key=lambda tu: tu[1] or "", reverse=True)
    unseen.sort(key=lambda tu: cursor.get(tu[0]) or "")

    n_discovery = min(len(unseen), int(max_series * discovery_share))
    n_known = min(len(known), max_series - n_discovery)
    # Unused discovery budget falls back to known series, and vice versa, so a
    # cycle is never short just because one pool is small.
    picked = [t for t, _ in known[:n_known]] + [t for t, _ in unseen[:n_discovery]]
    if len(picked) < max_series:
        extra = [t for t, _ in known[n_known:]] + [t for t, _ in unseen[n_discovery:]]
        picked += extra[:max_series - len(picked)]
    return picked


async def sync_kalshi_universe(
    kalshi: KalshiClient, conn, config: dict[str, Any], store: SnapshotStore | None = None
) -> dict[str, int]:
    """Fetch open markets per configured category (deterministic, bounded fan-out)
    and upsert (idempotent). Returns a summary counts dict, mirroring
    sync_universe()'s shape/logging in collect/universe.py."""
    from lab.collect.universe import _depth_lookup, log_universe_exclusion

    kalshi_cfg = config["venues"]["kalshi"]
    depth_by_market = _depth_lookup(store, now_utc()) if store is not None else {}
    category_map: dict[str, str] = load_categories()["kalshi_series"]
    excluded = set(kalshi_cfg.get("excluded_series_categories", []))
    max_series = kalshi_cfg.get("max_series_per_sync", 40)

    counts = {"series": 0, "markets_seen": 0, "liquid": 0, "tail": 0, "ignored": 0, "skipped_category": 0}
    series_processed = 0
    # A cycle that overruns its own 60-minute interval runs late rather than
    # concurrently (_add_interval_job sets max_instances=1), which would halve
    # the rotation this cursor restores without anything saying so.
    cycle_started = now_utc()

    # Collect every category's series FIRST, then order the whole set by
    # staleness -- the cap has to be a rotation over all of them, not a cutoff
    # that keeps re-reading whichever category happens to be iterated first.
    candidates: list[tuple[str, str, str | None]] = []   # (ticker, our_category, last_updated_ts)
    for kalshi_category, our_category in category_map.items():
        if kalshi_category in excluded:
            counts["skipped_category"] += 1
            continue
        try:
            series_list = await kalshi.series_by_category(kalshi_category)
        except Exception:
            log.warning("kalshi universe: series fetch failed",
                        extra={"ctx": {"category": kalshi_category}})
            continue
        for s in series_list:
            ticker = s.get("ticker")
            if ticker:
                candidates.append((ticker, our_category, s.get("last_updated_ts")))

    by_ticker = {t: cat for t, cat, _ in candidates}
    order = _series_sync_order(conn, [(t, upd) for t, _, upd in candidates], max_series)
    counts["series_available"] = len(candidates)
    for ticker in order:
        our_category = by_ticker[ticker]
        series_processed += 1
        counts["series"] += 1
        try:
            markets = await kalshi.markets_for_series(ticker, status="open")
        except Exception:
            log.warning("kalshi universe: markets fetch failed",
                        extra={"ctx": {"series_ticker": ticker}})
            # Stamp the failure too. A series we could not reach still has to
            # rotate to the back, or a persistently failing one rebuilds the
            # same head-of-queue wedge the cursor exists to prevent.
            db.record_kalshi_series_attempt(conn, ticker, 0)
            conn.commit()
            continue
        db.record_kalshi_series_attempt(conn, ticker, len(markets))
        for m in markets:
            counts["markets_seen"] += 1
            row = kalshi_market_row(m, our_category)
            tier, reason = assign_kalshi_tier(
                m, config, depth_by_market.get(row["condition_id"]))
            counts[tier] += 1
            if reason:
                # Phase 15: Kalshi exclusions were never recorded, though this
                # venue carries ~80% of the lab's daily forecasts -- "why isn't
                # X in the ledger" has to be answerable for it too.
                log_universe_exclusion(conn, "kalshi", m.ticker, reason)
            db.upsert_market(conn, {**row, "tier": tier})
            # Group the market into its venue's own event, the same job
            # _link_negrisk_legs does for Polymarket at sync time. Without it
            # every mutually-exclusive leg counted as an independent cluster
            # and every Kalshi confidence interval was computed over an inflated
            # n (x6.8 measured). Deterministic id -- Kalshi supplies the
            # identifier, so there is nothing to invent.
            event_ticker = m.event_ticker or db.kalshi_event_ticker(m.ticker)
            if event_ticker:
                event_id = f"kalshi:{event_ticker}"
                conn.execute(
                    "INSERT OR IGNORE INTO events(event_id, title, created_ts) VALUES (?, ?, ?)",
                    (event_id, m.title, now_utc_iso()),
                )
                conn.execute("UPDATE markets SET event_id = ? WHERE condition_id = ?",
                             (event_id, row["condition_id"]))
            # Bound the transaction inside a series too, not just between
            # series (2026-09-09). Series are not small any more -- the
            # football season put 1,000 markets in KXCYCLINGSTAGE alone -- and
            # one write lock held across a thousand upserts is what the other
            # collector jobs were timing out behind.
            if counts["markets_seen"] % 200 == 0:
                conn.commit()
        conn.commit()

    counts["cycle_seconds"] = int((now_utc() - cycle_started).total_seconds())
    log.info("kalshi universe sync complete", extra={"ctx": counts})
    return counts


def tracked_kalshi_markets(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT condition_id, venue_native_id, tier, category FROM markets "
        "WHERE venue = 'kalshi' AND active = 1 AND closed = 0"
    ).fetchall()
    return [dict(r) for r in rows]


NULL_CONTROL_SNAPSHOT_MARGIN = 0.25


def drop_unsampled_sports(conn, config: dict[str, Any],
                          markets: list[dict]) -> tuple[list[dict], int]:
    """Of `markets`, the ones a venue-wide snapshot round should collect:
    everything except sports markets outside the seeded null-control sample.

    Those markets cannot become forecast targets. `eligible_market_states`
    drops them before it checks anything else, and `drop_null_control_outsiders`
    guards the two models that write outside it -- §3 keeps "a small random
    sample of sports markets in the ledger", and a control whose membership is
    not controlled is not a control. So a request spent on them buys no
    research observation, only a parquet row nothing reads.

    That was harmless while it was cheap, and it stopped being cheap when the
    football season opened. Measured 2026-09-03: of 16,164 Kalshi markets in
    the snapshotted tiers, 11,783 (73%) were sports, 4,333 of them listed in
    the previous ten days (KXCYCLINGSTAGE 1,000, KXNCAAFCFPPOLL 360,
    KXMLBTEAMTOTAL 315, KXNFLRACE 240), median volume 0. The tail round no
    longer fit inside guardrail 13's 90-minute bound -- 4,918 markets carried
    no snapshot at all and the median age of the rest was 80.6 minutes -- so on
    2026-09-02 the forecast pass skipped 4,211 markets on stale prices (21 in
    late August) and Kalshi's forecast count fell from 19,895/day to 7,915.
    The starved markets were economics and politics: the sports filter runs
    first, so none of those 4,211 were sports. The budget was being spent on
    the population the policy excludes, at the expense of the one it studies.

    **Kalshi only, deliberately.** Polymarket's rounds are left alone: they are
    not budget-bound after the 2026-08-22 concurrency change (tail median age
    34.4 min against the 90-minute bound), so this would buy nothing there --
    and it would cost something. Tiering falls back to venue-reported figures
    once a market has no recent snapshot to measure depth from, and
    Polymarket's fallback tail bar is real (`min_liquidity` 1000 /
    `min_volume` 5000), so an unsampled sports market could fall out of
    `tier IN ('liquid','tail')`, leave the pool `null_control_ids` samples
    from, and never be drawable again -- the policy would slowly select its own
    control. Kalshi's fallback tail bar is `min_volume: 0,
    min_open_interest: 0`, which every market clears, so the pool this returns
    a subset of is exactly the pool it was before. Turnover stays what it was:
    driven by markets resolving, not by what we chose to stop measuring.

    Not written to `universe_log`: these are not universe exclusions (the
    markets stay tracked, synced and resolution-watched) and it would add
    ~11,700 rows a day to a table read only as daily counts. The set is exactly
    reproducible from `null_control.random_seed` and the market table, which is
    what an auditor actually needs.

    Returns (kept, dropped_count).
    """
    nc = config["universe"]["null_control"]
    if nc.get("snapshot_unsampled", False):
        return markets, 0
    nc_category = nc["category"]
    if not any(m.get("category") == nc_category for m in markets):
        return markets, 0   # nothing to decide; the liquid round is mostly economics

    from lab.forecast import null_control_ids

    # A quarter wider than the control itself (PAP 9.36). Membership is
    # stable per market, but it can still move at the sample's margin
    # between this round and the forecast pass -- a member settles, the next
    # market by rank moves in -- and that market must already have a price.
    sampled = null_control_ids(conn, config, margin=NULL_CONTROL_SNAPSHOT_MARGIN)
    kept = [m for m in markets
            if m.get("category") != nc_category or m["condition_id"] in sampled]
    return kept, len(markets) - len(kept)


def tracked_kalshi_markets_by_ids(conn, condition_ids: list[str]) -> list[dict]:
    """Phase 17 item 3: an explicit, small set of Kalshi markets (confirmed
    cross-venue pairs) rather than every open Kalshi market. Open legs only,
    for the reason `snapshots.tracked_markets_by_ids` gives (2026-09-29)."""
    if not condition_ids:
        return []
    placeholders = ",".join("?" * len(condition_ids))
    rows = conn.execute(
        f"SELECT condition_id, venue_native_id FROM markets "
        f"WHERE venue = 'kalshi' AND condition_id IN ({placeholders}) "
        f"AND active = 1 AND closed = 0",
        tuple(condition_ids),
    ).fetchall()
    return [dict(r) for r in rows]


def _top_of_book_usd(price: float | None, size: float | None) -> float | None:
    """price * size, or None when either side of the quote is missing/zero.

    Kalshi sizes are contract counts settling at $1 apiece, so this is USD
    notional at the best level -- the same quantity `OrderBook.depth_usd`
    returns for Polymarket, so the two venues' depth columns mean one thing.
    """
    if price is None or size is None:
        return None
    if price <= 0 or size <= 0:
        return None
    return float(price) * float(size)


KALSHI_BULK_TICKERS = 100


async def _bulk_fetch(fetch, tickers: list[str], sem: asyncio.Semaphore, what: str
                      ) -> tuple[dict[str, Any], set[str]]:
    """`fetch(part)` over `tickers`, KALSHI_BULK_TICKERS at a time.

    Returns (what came back, tickers whose request failed for a reason the
    venue's budget explains: 429, 5xx, transport). The second set must NOT be
    asked for one ticker at a time. Until 2026-12-24 it was: a chunk refused
    with 429 turned into 100 single requests, which drew more 429s. From
    12-20 19:00 that ran at ~2,000 refused chunks a day and cut the liquid
    rounds from ~265 to ~192 a day. Any other failure (the endpoint itself
    refusing the request) leaves the tickers out of both, so the caller's
    per-market path still covers them.
    """
    out: dict[str, Any] = {}
    refused: set[str] = set()

    async def _chunk(part: list[str]) -> None:
        async with sem:
            try:
                out.update(await fetch(part))
            except Exception as exc:
                retryable = is_retryable(exc)
                if retryable:
                    refused.update(part)
                log.warning("kalshi bulk fetch failed",
                            extra={"ctx": {"what": what, "tickers": len(part),
                                           "error": describe_error(exc),
                                           "over_budget": retryable}})

    await asyncio.gather(*(_chunk(tickers[i:i + KALSHI_BULK_TICKERS])
                           for i in range(0, len(tickers), KALSHI_BULK_TICKERS)))
    return out, refused


async def _prefetch_markets(kalshi, tickers: list[str], sem: asyncio.Semaphore
                            ) -> tuple[dict[str, KalshiMarket], set[str]]:
    """Market objects for many tickers at KALSHI_BULK_TICKERS per request.

    Why this exists (2026-09-25): every snapshot round used to spend one
    request per market, and by September the venue's rounds no longer fit its
    rate budget. The liquid tier had grown to ~1,800 markets at TWO requests
    each (market + order book) every 5 minutes -- on its own roughly the whole
    8 req/s allowance -- leaving the ~8,200-market tail round starved: it
    took about an hour against a 30-minute interval, half its firings were
    skipped, and from 2026-09-18 the forecast pass found most Kalshi prices
    past guardrail 13's 90-minute bound (7,914 skipped on 09-25) -- the third
    Kalshi blackout. The same market objects come back ~100 to a request, so
    the tail round drops from ~8,200 requests to ~85, and the liquid round to
    its order books plus ~18. Same markets, same fields, same token bucket:
    guardrail 8 is untouched, only the waste goes.

    Best-effort by design: a client without the bulk call (older fakes, other
    venues), or a ticker the response omits, is left to the caller's
    per-market path. Second return value: see _bulk_fetch.
    """
    bulk = getattr(kalshi, "markets_by_tickers", None)
    if bulk is None or not tickers:
        return {}, set()
    return await _bulk_fetch(bulk, tickers, sem, "markets")


async def snapshot_kalshi_markets(kalshi: KalshiClient, store: SnapshotStore,
                                 markets: list[dict], ts_bucket: str,
                                 depth_levels: int = 0, concurrency: int = 1,
                                 on_trading_over: Callable[[list[str]], Any] | None = None,
                                 ladder_ids: set[str] | None = None,
                                 ) -> int:
    """Snapshot an explicit set of Kalshi markets. Shared by snapshot_kalshi
    (every open Kalshi market) and Phase 17 item 3's per-confirmed-pair
    high-frequency job (a small, explicit condition_id list).

    `depth_levels > 0` additionally fetches each market's order book and fills
    the depth columns. That costs one extra request per market, so callers pass
    it only for the liquid tier. Until 2026-08-09 these columns were written
    NULL unconditionally, which made every Kalshi market fail the shadow
    portfolio's own depth filter (brief section 8: top-of-book depth >= $500)
    even before its tier excluded it.

    `concurrency` bounds how many fetches are in flight. Measured 2026-08-17,
    a full Kalshi round took ~60 minutes for 3,966 markets plus 461 order
    books -- 1.2 req/s against a configured ceiling of 8, because every await
    was strictly sequential. That is also why the round overran its own
    30-minute interval and APScheduler silently dropped every second firing.
    The TokenBucket still caps the rate per request, so guardrail 8 holds
    whatever this is set to; 1 reproduces the old sequential behaviour.
    """
    sem = asyncio.Semaphore(max(1, concurrency))
    prefetched, refused = await _prefetch_markets(
        kalshi, [r["venue_native_id"] for r in markets], sem)
    # Order-book ladders 100 to a request (2026-12-24), at the rate-limit cost
    # of one. One request per market made the ladders ~97% of a liquid round's
    # requests. A client without the bulk call fetches them singly; a client
    # with it never does, so a failed ladder request costs that round's ladders
    # and not the round's prices, which the 02:00 freeze depends on.
    ladder_rows = [r for r in markets if depth_levels > 0
                   and (ladder_ids is None or r["condition_id"] in ladder_ids)]
    bulk_books = getattr(kalshi, "orderbooks_by_tickers", None)
    books: dict[str, Any] = {}
    if bulk_books is not None and ladder_rows:
        books, _ = await _bulk_fetch(
            bulk_books, [r["venue_native_id"] for r in ladder_rows], sem, "order books")
    over: list[str] = []

    async def _one(row: dict) -> dict | None:
        ticker = row["venue_native_id"]
        m = prefetched.get(ticker)
        if m is None and ticker in refused:
            return None     # over budget: the next round asks again, 100 to a request
        if m is None:
            # Not in any bulk response (or the client has no bulk call): one
            # request for this market alone, exactly as every market used to
            # cost -- so a lower-than-expected venue cap on tickers per
            # request degrades to the old behaviour, never to a silent gap.
            async with sem:
                try:
                    m = await kalshi.market(ticker)
                except Exception:
                    log.warning("kalshi snapshot: market fetch failed",
                                extra={"ctx": {"condition_id": row["condition_id"]}})
                    return None
        if m is not None and m.status in _TRADING_OVER_STATUSES:
            over.append(row["condition_id"])
        if m is None or m.yes_price is None:
            return None
        spread = None
        if m.yes_bid_dollars is not None and m.yes_ask_dollars is not None:
            spread = m.yes_ask_dollars - m.yes_bid_dollars

        # Top-of-book depth comes free on the market object we already fetched:
        # `yes_bid_size_fp`/`yes_ask_size_fp` are contract counts and each
        # contract settles at $1, so price * size is the same USD notional
        # `depth_usd` sums for Polymarket. No extra request, and it works for
        # every tier. A missing or zero size stays NULL, never 0.0 -- a zero
        # would read as "measured, and there is none" to every downstream
        # filter, which is a different claim.
        bid_depth = _top_of_book_usd(m.yes_bid_dollars, m.yes_bid_size_fp)
        ask_depth = _top_of_book_usd(m.yes_ask_dollars, m.yes_ask_size_fp)
        bids_json = asks_json = None
        if depth_levels > 0 and (ladder_ids is None or row["condition_id"] in ladder_ids):
            # The full ladder, for the liquid tier only: unlike the scalars
            # above it is a request of its own, and unlike them it cannot be
            # reconstructed later (same reasoning as the Polymarket store).
            if bulk_books is not None:
                book = books.get(ticker)
            else:
                async with sem:
                    book = await kalshi.orderbook(ticker)
            if book is not None and book.bids:
                bids_json = json.dumps(book.top_levels("bid", depth_levels))
            if book is not None and book.asks:
                asks_json = json.dumps(book.top_levels("ask", depth_levels))

        return {
            "ts": ts_bucket,
            "condition_id": row["condition_id"],
            "token_id_yes": None,
            "best_bid": m.yes_bid_dollars,
            "best_ask": m.yes_ask_dollars,
            "mid": m.yes_price,
            "spread": spread,
            "bid_depth_usd": bid_depth,
            "ask_depth_usd": ask_depth,
            "last_trade_price": m.last_price_dollars,
            "open_interest": m.open_interest_fp,   # Phase 15 crowd-size covariate
            "bids_json": bids_json,
            "asks_json": asks_json,
            "venue": "kalshi",
        }

    rows = [r for r in await asyncio.gather(*(_one(m) for m in markets)) if r is not None]
    # Snapshots first, the closure flags after (2026-12-08). The other way round,
    # a database failure in the flag write threw away the whole round's
    # snapshots: from 03:24 to 16:32 on 12-08 every liquid and tail round that
    # saw a closed market (173 of them) died there, and Kalshi's archive kept
    # ~5,900 rows an hour against ~83,000. Flags are re-derived from the next
    # round's fetch; a snapshot that is not written is gone.
    written = store.append(rows)
    if over and on_trading_over is not None:
        on_trading_over(over)
    return written


async def snapshot_kalshi(kalshi: KalshiClient, conn, store: SnapshotStore,
                         config: dict[str, Any], tier: str = "liquid") -> int:
    """One snapshot round for a single Kalshi tier. Returns rows written.

    Split per tier on 2026-08-18. Until then one job snapshotted the whole
    venue on one interval, which made the liquid tier's cadence the tail's:
    ~60 minutes in practice. Guardrail 13 allows a liquid-tier price 15
    minutes of age, so 443 of Kalshi's 464 liquid markets failed the
    freshness gate at forecast time EVERY night and were dropped -- and those
    464 are precisely the markets addenda 9.9/9.10 promoted onto the measured
    depth bar. A tier whose freshness bound is 15 minutes has to be collected
    on a cadence that can meet it.
    """
    markets = [m for m in tracked_kalshi_markets(conn)
               if (m.get("tier") == "liquid") == (tier == "liquid")]
    # Sports markets outside the null-control sample are not forecastable and
    # were consuming 73% of this venue's request budget -- see
    # drop_unsampled_sports. The per-pair high-frequency job (Phase 17 item 3)
    # takes an explicit condition_id list and is deliberately NOT filtered:
    # its snapshots serve the lead-lag hypothesis (PAP H3), which reads the
    # price series itself rather than any forecast written against it.
    markets, dropped = drop_unsampled_sports(conn, config, markets)
    if not markets:
        log.info("kalshi snapshot round: no markets", extra={"ctx": {"tier": tier}})
        return 0
    bucket_minutes = config["venues"]["kalshi"]["snapshot_interval_minutes"][tier]
    ts_bucket = floor_ts_bucket(now_utc(), bucket_minutes)

    # Order books only for the liquid tier: one extra request each, and the
    # tail is thousands of markets. The liquid tier is what the shadow
    # portfolio scans and what depth-based tiering would refine, so that is
    # where the measurement is worth its request budget (guardrail 8).
    depth_levels = config["collect"].get("book_depth_levels", 10) if tier == "liquid" else 0
    # Each round fetches the full ladder for 1/N of the liquid markets, in a
    # fixed rotation, rather than for all of them (2026-09-30). Every market
    # still gets its price and top-of-book depth every round -- those come on
    # the bulk market objects -- and its ladder every N rounds. The ladder was
    # the whole cost of the round: one request per market, 2,516 of them, which
    # at the 8 req/s ceiling is 5m20s against a 5-minute interval. APScheduler
    # skipped every second firing, the grid became 10 minutes, and the rounds'
    # phase put the newest complete liquid snapshot at 15m03s old when the
    # 02:00 pass froze on 2026-09-30 -- past guardrail 13's 15-minute bound for
    # every one of them: 1,650 liquid Kalshi markets forecast on 09-29, 77 on
    # 09-30. No price or covariate the ledger records comes from the ladder.
    ladder_ids = None
    if depth_levels:
        every = max(1, int(config["venues"]["kalshi"].get("ladder_every_n_rounds", 1)))
        if every > 1:
            ladder_ids = {m["condition_id"] for m in markets
                          if _ladder_turn(m["condition_id"], ts_bucket, bucket_minutes, every)}
    written = await snapshot_kalshi_markets(
        kalshi, store, markets, ts_bucket, depth_levels=depth_levels,
        concurrency=config["venues"]["kalshi"].get("snapshot_concurrency", 1),
        on_trading_over=lambda ids: mark_trading_over(conn, ids), ladder_ids=ladder_ids)
    log.info("kalshi snapshot round done",
             extra={"ctx": {"tier": tier, "markets": len(markets),
                            "unsampled_sports_skipped": dropped,
                            "with_depth": (len(ladder_ids) if ladder_ids is not None
                                           else len(markets) if depth_levels else 0),
                            "written": written}})
    return written


def _ladder_turn(condition_id: str, ts_bucket: str, bucket_minutes: int, every: int) -> bool:
    """Whether this market's order-book ladder is fetched in the round keyed
    `ts_bucket`: a fixed slot per market (from its id) against a round counter
    (from the bucket), so each market comes up exactly once every `every`
    rounds and a round covers ~1/`every` of the tier."""
    import hashlib
    from datetime import datetime

    from datetime import timezone

    slot = int(hashlib.sha256(condition_id.encode()).hexdigest()[:8], 16) % every
    bucket = datetime.fromisoformat(ts_bucket)
    if bucket.tzinfo is None:
        bucket = bucket.replace(tzinfo=timezone.utc)
    minutes = int(bucket.timestamp() // 60)
    return slot == (minutes // max(1, bucket_minutes)) % every


def mark_trading_over(conn, condition_ids: list[str]) -> int:
    """Flag markets the venue reports as no longer trading (2026-09-29).

    The universe sync fetches `status=open` markets only, so a Kalshi market
    that closes before its close_time -- an early determination -- is never
    updated and keeps `active=1, closed=0`; the resolution watcher selects on
    `closed = 1` or a past end date, so it would not be looked at until the
    date it was originally scheduled to close. The snapshot rounds already
    fetch every tracked market's object, status included, so recording the
    status costs no request. Returns how many rows changed."""
    if not condition_ids:
        return 0
    cur = conn.executemany(
        "UPDATE markets SET closed = 1, active = 0 WHERE condition_id = ? AND closed = 0",
        [(cid,) for cid in condition_ids],
    )
    conn.commit()
    if cur.rowcount:
        log.info("kalshi: markets no longer trading flagged closed",
                 extra={"ctx": {"count": cur.rowcount}})
    return cur.rowcount


def unresolved_kalshi_markets(conn, limit: int = 200) -> list[dict]:
    """Least-recently-checked candidates first.

    Carries the identical ORDER BY that `collect/resolutions.py`'s
    `unresolved_closed_markets` gained on 2026-07-25, and for the identical
    reason -- read that docstring, it describes this exact failure. `LIMIT`
    with no ordering hands back the same rows in scan order every cycle, and
    the head fills with markets that will never settle -- Kalshi rows whose
    `end_date_iso` went stale in the past while the sync was pinned -- so the
    watcher re-fetches those forever and never reaches anything behind them.
    That population is small right now (48 rows on 2026-09-08, and the venue's
    whole unresolved candidate set is 48) precisely because this watcher HAS
    been draining; the ordering is here so a wedge cannot form again once the
    restored sync rotation starts feeding it. NULLs sort first on ASC, which
    puts a fresh closure ahead of the old backlog for free.
    """
    rows = conn.execute(
        """
        SELECT m.condition_id, m.venue_native_id FROM markets m
        LEFT JOIN resolutions r ON r.condition_id = m.condition_id
        WHERE r.condition_id IS NULL AND m.venue = 'kalshi' AND m.nonbinary_payout IS NULL
          AND (m.closed = 1 OR (m.end_date_iso IS NOT NULL AND m.end_date_iso < ?))
        ORDER BY m.resolution_checked_ts ASC
        LIMIT ?
        """,
        (now_utc_iso(), limit),
    ).fetchall()
    return [dict(r) for r in rows]


def extract_kalshi_payout(m: KalshiMarket) -> float | None:
    """Return payout_yes if the market has a final Kalshi settlement, else None."""
    if m.status != "finalized":
        return None
    if m.result == "yes":
        return 1.0
    if m.result == "no":
        return 0.0
    return None


def extract_kalshi_nonbinary_payout(m: KalshiMarket) -> float | None:
    """The settlement value of a finalized market with no YES/NO result
    (`result: "scalar"`), else None. See db.migrate_nonbinary_payout."""
    if m.status != "finalized" or m.result != "scalar":
        return None
    return m.settlement_value_dollars


async def watch_kalshi_resolutions(kalshi: KalshiClient, conn, limit: int = 200) -> int:
    """One poll round over unresolved Kalshi markets already in our DB. Returns
    number of resolutions recorded. Mirrors collect/resolutions.py's pattern."""
    recorded = fractional = 0
    candidates = unresolved_kalshi_markets(conn, limit=limit)
    if not candidates:
        return 0
    # Stamp the whole batch first, unconditionally, in one transaction -- the
    # ordering above is only a round-robin if every candidate rotates,
    # including the ones that fail to fetch and the ones Kalshi never
    # finalizes. Same rule and same batching as the Gamma watcher, and the
    # batching is not cosmetic: this loop's per-row commits, added on
    # 2026-09-08, took database-lock errors from 5-8 a day to 98.
    stamp = now_utc_iso()
    conn.executemany(
        "UPDATE markets SET resolution_checked_ts = ? WHERE condition_id = ?",
        [(stamp, r["condition_id"]) for r in candidates],
    )
    conn.commit()
    # Market objects ~100 to a request, finalized ones included (verified live
    # 2026-09-30: status, result and settlement_ts all present), instead of one
    # request per candidate. At one request each the watcher could not keep up
    # with a sports day: on 2026-09-30 its backlog held 8,265 markets, 7,617 of
    # them never checked, 6,998 of them sports listings that had closed on the
    # 29th and 30th -- while it worked through 200 per half hour. Anything a
    # bulk response omits is fetched singly, exactly as before.
    sem = asyncio.Semaphore(4)
    prefetched, refused = await _prefetch_markets(
        kalshi, [r["venue_native_id"] for r in candidates], sem)
    # What /markets no longer lists may have been archived: the venue moves a
    # market out of it some weeks after settlement, and asking there for it
    # again only ever returns 404 (2026-12-24).
    archive = getattr(kalshi, "historical_markets_by_tickers", None)
    omitted = [r["venue_native_id"] for r in candidates
               if r["venue_native_id"] not in prefetched and r["venue_native_id"] not in refused]
    if archive is not None and omitted:
        archived, archive_refused = await _bulk_fetch(archive, omitted, sem, "archived markets")
        prefetched.update(archived)
        refused |= archive_refused
    # Every market the bulk response omitted is fetched BEFORE anything is
    # written, so no write transaction is open across a network wait. Until
    # 2026-10-12 these single fetches ran inside the loop below, under a batch
    # of up to 100 uncommitted resolutions; one cycle held the write lock past
    # the 30 s busy timeout and the nightly forecast pass, writing in another
    # process, died on `database is locked` at 02:32.
    for row in candidates:
        ticker = row["venue_native_id"]
        if ticker in prefetched or ticker in refused:
            continue
        try:
            fetched = await kalshi.market(ticker)
        except Exception:
            log.warning("kalshi resolutions: fetch failed",
                        extra={"ctx": {"condition_id": row["condition_id"]}})
            continue
        if fetched is not None:
            prefetched[ticker] = fetched
    for row in candidates:
        condition_id, ticker = row["condition_id"], row["venue_native_id"]
        m = prefetched.get(ticker)
        if m is None:
            continue
        payout_yes = extract_kalshi_payout(m)
        if payout_yes is None:
            nonbinary = extract_kalshi_nonbinary_payout(m)
            if nonbinary is not None:
                db.record_nonbinary_settlement(conn, condition_id, nonbinary)
                fractional += 1
            continue
        db.record_resolution(
            conn, condition_id,
            resolved_ts=now_utc_iso(),
            payout_yes=payout_yes,
            disputed=False,
            source="kalshi",
            venue_resolved_ts=parse_venue_ts(m.settlement_ts),
        )
        recorded += 1
        # Commit in batches: nothing in this loop waits on the network, so a
        # write transaction here stays short either way.
        if recorded % 100 == 0:
            conn.commit()
    if conn.in_transaction:
        conn.commit()
    if recorded or fractional:
        log.info("kalshi resolutions recorded",
                 extra={"ctx": {"count": recorded, "settled_at_a_fraction": fractional}})
    return recorded
