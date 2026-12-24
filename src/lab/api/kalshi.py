"""Kalshi public market-data client (read-only, no account/auth -- verified
live against https://external-api.kalshi.com/trade-api/v2 at implementation
time; brief section 3). Only the fields the lab consumes are modeled.

Field names carry a `_dollars` suffix and arrive as strings (e.g. "0.0460"),
not the cents-integer shape of Kalshi's older API versions -- confirmed by a
live GET against /markets during implementation, per guardrail 1 (verify
rather than guess).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, field_validator

from lab.api.http import BaseClient, TokenBucket, describe_error

if TYPE_CHECKING:
    from lab.api.clob import OrderBook

log = logging.getLogger(__name__)

# The venue's dedicated READ host (2026-12-24). Its changelog of that day sends
# every REST GET there and says GET on the trading host `external-api.kalshi.com`
# will be deprecated "in the coming weeks"; paths and parameters are unchanged,
# and both hosts returned the same payloads from the VPS that afternoon.
KALSHI_BASE_URL = "https://external-api-read.kalshi.com/trade-api/v2"


def _dollars(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class KalshiMarket(BaseModel):
    """Subset of a Kalshi /markets item used by the lab."""

    ticker: str
    event_ticker: str | None = None
    title: str | None = None
    status: str | None = None
    result: str | None = None
    rules_primary: str | None = None
    close_time: str | None = None
    expiration_time: str | None = None
    settlement_ts: str | None = None
    # What YES paid. 1 or 0 on a binary settlement; a fraction when `result` is
    # "scalar" (a voided or otherwise fractionally settled market).
    settlement_value_dollars: float | None = Field(default=None, alias="settlement_value_dollars")
    liquidity_dollars: float | None = Field(default=None, alias="liquidity_dollars")
    volume_fp: float | None = Field(default=None, alias="volume_fp")
    volume_24h_fp: float | None = Field(default=None, alias="volume_24h_fp")
    # Kalshi's own `liquidity_dollars` reads 0.0 for every market (verified
    # against 4,822 collected and a live API sample), so tiering keys on these
    # two instead -- both are populated. See assign_kalshi_tier.
    open_interest_fp: float | None = Field(default=None, alias="open_interest_fp")
    yes_bid_dollars: float | None = Field(default=None, alias="yes_bid_dollars")
    yes_ask_dollars: float | None = Field(default=None, alias="yes_ask_dollars")
    # Top-of-book sizes, in contracts. These arrive with the market object, so
    # depth costs no extra request -- see kalshi_collector._top_of_book_usd.
    yes_bid_size_fp: float | None = Field(default=None, alias="yes_bid_size_fp")
    yes_ask_size_fp: float | None = Field(default=None, alias="yes_ask_size_fp")
    last_price_dollars: float | None = Field(default=None, alias="last_price_dollars")

    model_config = {"populate_by_name": True, "extra": "ignore"}

    _norm = field_validator(
        "yes_bid_dollars", "yes_ask_dollars", "last_price_dollars", "liquidity_dollars",
        "settlement_value_dollars", mode="before",
    )(_dollars)

    # volume_fp and open_interest_fp are contract counts (like Gamma's
    # volumeNum), not prices -- no _dollars clamp/rounding semantics apply,
    # just a plain float coercion.
    @field_validator("volume_fp", "volume_24h_fp", "open_interest_fp", "yes_bid_size_fp",
                     "yes_ask_size_fp", mode="before")
    @classmethod
    def _coerce_volume(cls, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @property
    def yes_price(self) -> float | None:
        """Best available YES probability estimate: bid/ask mid, falling back
        to last trade price when there's no live two-sided quote."""
        if self.yes_bid_dollars is not None and self.yes_ask_dollars is not None:
            if 0 < self.yes_bid_dollars <= 1 and 0 < self.yes_ask_dollars <= 1:
                return (self.yes_bid_dollars + self.yes_ask_dollars) / 2
        if self.last_price_dollars is not None and 0 < self.last_price_dollars < 1:
            return self.last_price_dollars
        return None


# What the venue charges for market objects fetched by ticker, measured from the
# `x-ratelimit-*` headers of refused requests on 2026-12-24: the allowance is
# 200 tokens a second and at most 600 at once, an ordinary request costs 10, and
# 100 tickers cost 100. A bulk request is therefore ten requests to the limiter.
# Counted as one, 8 a second asked for four times the allowance; the venue began
# refusing them on 2026-12-20. Order books cost 10 for a hundred.
TICKERS_PER_REQUEST_COST = 10


def _parse_book(ticker: str, book: dict) -> "OrderBook":
    """Kalshi's two bid ladders as one `OrderBook` -- see KalshiClient.orderbook."""
    from lab.api.clob import BookLevel, OrderBook

    def _levels(raw_levels: Any, invert: bool) -> list[BookLevel]:
        out: list[BookLevel] = []
        for entry in raw_levels or []:
            try:
                price, size = float(entry[0]), float(entry[1])
            except (TypeError, ValueError, IndexError):
                continue
            if size <= 0:
                continue
            price = 1.0 - price if invert else price
            if not (0.0 <= price <= 1.0):
                continue
            out.append(BookLevel(price=price, size=size))
        return out

    return OrderBook(
        market=ticker,
        bids=_levels(book.get("yes_dollars") or book.get("yes"), invert=False),
        asks=_levels(book.get("no_dollars") or book.get("no"), invert=True),
    )


class KalshiClient(BaseClient):
    def __init__(self, bucket: TokenBucket, base_url: str = KALSHI_BASE_URL) -> None:
        super().__init__(base_url, bucket)

    async def orderbook(self, ticker: str) -> "OrderBook | None":
        """Kalshi's book as the same `OrderBook` the CLOB client returns, so
        every existing helper (best_bid/best_ask/spread/depth_usd/top_levels)
        works unchanged for both venues.

        Kalshi publishes TWO BID ladders, not a bid and an ask: `yes_dollars`
        are bids to buy YES, `no_dollars` are bids to buy NO. A NO bid at q is
        an offer to sell YES at 1 - q, which is where the ask side comes from.
        Sizes are contracts and each contract settles at $1, so price * size is
        USD notional -- the same quantity `depth_usd` already sums for
        Polymarket.

        Returns None when the book is absent or unreadable, and an EMPTY book
        (not None) when Kalshi legitimately returns no levels -- common for
        markets that have effectively finished trading but are still flagged
        open. Callers must treat both as "no depth", never as zero depth.
        """
        try:
            raw = await self.get_json(f"/markets/{ticker}/orderbook")
        except Exception as exc:
            log.warning("kalshi: orderbook fetch failed",
                        extra={"ctx": {"ticker": ticker, "error": describe_error(exc)}})
            return None
        book = (raw or {}).get("orderbook_fp") or (raw or {}).get("orderbook")
        if not isinstance(book, dict):
            return None
        return _parse_book(ticker, book)

    async def orderbooks_by_tickers(self, tickers: list[str]) -> "dict[str, OrderBook]":
        """Up to 100 books in ONE request (`/markets/orderbooks`, `tickers`
        repeated per market -- a comma-joined list returns nothing).

        Verified live 2026-12-24: 100 tickers returned 100 books, and the
        response carried `X-Ratelimit-Cost: 10`, the same as one single-market
        book. A ticker the venue leaves out is absent from the result. Raises
        on transport failure, like `markets_by_tickers`."""
        raw = await self.get_json("/markets/orderbooks", params={"tickers": list(tickers)})
        out: dict[str, OrderBook] = {}
        for item in (raw.get("orderbooks", []) if isinstance(raw, dict) else []):
            ticker = item.get("ticker")
            book = item.get("orderbook_fp") or item.get("orderbook")
            if ticker and isinstance(book, dict):
                out[ticker] = _parse_book(ticker, book)
        return out

    async def markets_by_tickers(self, tickers: list[str]) -> dict[str, KalshiMarket]:
        """Up to len(tickers) market objects in ONE request (`/markets?tickers=`).

        The same market objects `market()` returns one at a time -- verified
        field by field against the live API on 2026-09-25 (bid/ask/price/sizes/
        open interest/status identical). Returns what the venue returned;
        callers must treat a ticker absent from the result as "not fetched",
        not as "does not exist", because the venue's cap on tickers per request
        is undocumented. Raises on transport failure so the caller can fall
        back rather than silently snapshotting nothing.
        """
        return await self._markets_at("/markets", tickers)

    async def historical_markets_by_tickers(self, tickers: list[str]) -> dict[str, KalshiMarket]:
        """The same request against the venue's archive (2026-12-24).

        A market settled before `/historical/cutoff` leaves `/markets` and
        answers 404 there for good. The lookback was ~46 days when this was
        written and is being shortened to 35, so an outcome not recorded within
        five weeks of settlement exists only here."""
        return await self._markets_at("/historical/markets", tickers)

    async def _markets_at(self, path: str, tickers: list[str]) -> dict[str, KalshiMarket]:
        raw = await self.get_json(path, params={
            "tickers": ",".join(tickers), "limit": len(tickers),
        }, cost=max(1.0, len(tickers) / TICKERS_PER_REQUEST_COST))
        out: dict[str, KalshiMarket] = {}
        for item in (raw.get("markets", []) if isinstance(raw, dict) else []):
            try:
                m = KalshiMarket.model_validate(item)
            except Exception:
                continue
            out[m.ticker] = m
        return out

    async def market(self, ticker: str) -> KalshiMarket | None:
        try:
            raw = await self.get_json(f"/markets/{ticker}")
        except Exception as exc:
            log.warning("kalshi: market fetch failed",
                        extra={"ctx": {"ticker": ticker, "error": describe_error(exc)}})
            return None
        item = raw.get("market") if isinstance(raw, dict) else None
        if not item:
            return None
        try:
            return KalshiMarket.model_validate(item)
        except Exception:
            log.warning("kalshi: unparseable market", extra={"ctx": {"ticker": ticker}})
            return None

    async def open_markets(self, limit: int = 200, **filters: Any) -> list[KalshiMarket]:
        """One page of open markets, for the propose flow's candidate list."""
        params: dict[str, Any] = {"limit": limit, "status": "open", **filters}
        raw = await self.get_json("/markets", params=params)
        items = raw.get("markets", []) if isinstance(raw, dict) else []
        markets: list[KalshiMarket] = []
        for item in items:
            try:
                markets.append(KalshiMarket.model_validate(item))
            except Exception:
                continue
        return markets

    async def series_by_category(self, category: str, limit: int = 200) -> list[dict]:
        """One page of /series for a given Kalshi category (e.g. 'Economics').

        Single page only -- the universe sync bounds fan-out by
        max_series_per_sync across the whole cycle (politeness), so no
        internal pagination loop is needed here.
        """
        raw = await self.get_json("/series", params={"category": category, "limit": limit})
        return raw.get("series", []) if isinstance(raw, dict) else []

    async def markets_for_series(
        self, series_ticker: str, status: str, limit: int = 200, max_pages: int = 5
    ) -> list[KalshiMarket]:
        """All markets for one series+status, paginating via the response
        cursor until exhausted or `max_pages` is reached (politeness cap --
        a single series should never need more than a handful of pages)."""
        markets: list[KalshiMarket] = []
        cursor: str | None = None
        for _ in range(max_pages):
            params: dict[str, Any] = {
                "series_ticker": series_ticker, "status": status, "limit": limit,
            }
            if cursor:
                params["cursor"] = cursor
            raw = await self.get_json("/markets", params=params)
            items = raw.get("markets", []) if isinstance(raw, dict) else []
            for item in items:
                try:
                    markets.append(KalshiMarket.model_validate(item))
                except Exception:
                    continue
            cursor = raw.get("cursor") if isinstance(raw, dict) else None
            if not cursor or not items:
                break
        return markets
