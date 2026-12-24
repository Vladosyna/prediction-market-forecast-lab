"""Resolution watcher: polls closed markets and records FINAL payouts.

Finality assumption (brief section 3: record final payout, not first report):
Gamma reports a market as finally resolved when it is `closed` and the YES
outcome price collapses to exactly 0 or 1. Markets whose UMA status mentions
a dispute are recorded with the disputed flag once they do reach a final
payout, and skipped while the dispute is open. Writes are idempotent
(at-least-once safe).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from lab.api.gamma import GammaClient, GammaMarket
from lab.store import db
from lab.util import now_utc, now_utc_iso, parse_venue_ts

log = logging.getLogger(__name__)

# A market the universe sync has not seen for this long has left Gamma's active
# listing (2026-09-29). The sync lists only active events and upserts only what
# it sees, so a market that closes -- most often early, a "by date" market
# resolving YES -- simply stops being updated and keeps `active=1, closed=0`.
# The watcher selected on `closed = 1` or a past end date, so such a market was
# not looked at until its END DATE: measured 2026-09-28, 2,271 Polymarket
# markets were in that state, and of a random 12 of the tracked ones Gamma
# reported 10 closed and resolved (one on 2026-07-20 with an end date of
# 2026-12-31). Their outcomes would have reached the ledger months late, and
# the snapshot rounds kept requesting their deleted order books every round.
UNSEEN_BY_SYNC_HOURS = 24

# The watcher's candidate predicate, in ONE place, because every number that
# reports on the watcher must count what it actually works through (see
# resolution_backlog_size). Aliases m/r; parameters from candidate_params().
CANDIDATE_SQL = """
    r.condition_id IS NULL
    AND m.nonbinary_payout IS NULL
    AND COALESCE(m.venue, 'polymarket') = 'polymarket'
    AND (m.closed = 1
         OR (m.end_date_iso IS NOT NULL AND m.end_date_iso < ?)
         OR m.last_synced_ts < ?)
"""


def candidate_params(now: datetime | None = None) -> tuple[str, str]:
    now = now or now_utc()
    return (now.isoformat(timespec="seconds"),
            (now - timedelta(hours=UNSEEN_BY_SYNC_HOURS)).isoformat(timespec="seconds"))


def unresolved_closed_markets(conn, limit: int = 200) -> list[str]:
    """Least-recently-checked candidates first.

    The ORDER BY is load-bearing, not tidiness (2026-07-25). Without it SQLite
    returned the same `limit` rows in scan order on every cycle, and the head
    of that scan had filled with markets Gamma never reports as `closed` whose
    end dates are long past -- unresolvable, and permanently first in line. The
    watcher re-fetched those same few hundred every 30 minutes and never
    reached anything behind them: a ~42k working set draining at a few dozen a
    day while ~600 markets closed daily. Half of all forecast weather markets
    (the fastest-resolving category, and one carrying a primary hypothesis)
    were sitting unscoreable behind it.

    NULLs sort first on ASC in SQLite, which is exactly the priority wanted: a
    market never checked yet -- a fresh closure -- goes to the front, while the
    old backlog sweeps steadily behind it rather than blocking it.

    Polymarket only, from 2026-09-08. This query predates multi-venue
    collection (Phase 10) and was never narrowed, so rows from venues Gamma
    has never heard of were candidates here: measured 2026-09-08, 961 Manifold
    and 48 Kalshi against 9,935 Polymarket, i.e. 9.2% of a 200-row cycle spent
    on ids that cannot resolve. Each costs TWO wasted requests, because
    `market_by_condition` tries `{condition_ids}` then `{condition_ids,
    closed:"true"}` before returning None. Both venues have their own watchers.

    The subtler harm was to monitoring: this loop stamps
    `resolution_checked_ts` unconditionally, so it kept foreign-venue rows
    looking freshly checked, and `lab status`'s `oldest_check_age_h` -- a MIN
    over that column -- could report a healthy age produced entirely by Gamma
    while another venue's watcher sat wedged.
    """
    rows = conn.execute(
        f"""
        SELECT m.condition_id FROM markets m
        LEFT JOIN resolutions r ON r.condition_id = m.condition_id
        WHERE {CANDIDATE_SQL}
        ORDER BY m.resolution_checked_ts ASC
        LIMIT ?
        """,
        (*candidate_params(), limit),
    ).fetchall()
    return [r["condition_id"] for r in rows]


def resolution_backlog_size(conn) -> int:
    """The watcher's ACTUAL working set -- the same predicate
    unresolved_closed_markets selects on.

    `lab status` used to report only the `closed = 1` half of this (17k of a
    real 42k), which is part of why the stall above went unnoticed for weeks:
    the number on the dashboard was not the number the watcher was working
    through.

    `venue` is filtered here for the same reason and on the same day the
    candidate query gained it: this function's entire contract is "the same
    predicate `unresolved_closed_markets` selects on", and a backlog number
    that counts 18k markets this watcher will never fetch is the very failure
    the paragraph above describes. The reported figure therefore drops sharply
    on 2026-09-08 -- that is the number becoming true, not the backlog
    draining. Kalshi's own backlog is reported per venue in `lab status`.
    """
    return conn.execute(
        f"""
        SELECT COUNT(*) AS n FROM markets m
        LEFT JOIN resolutions r ON r.condition_id = m.condition_id
        WHERE {CANDIDATE_SQL}
        """,
        candidate_params(),
    ).fetchone()["n"]


def extract_final_payout(m: GammaMarket) -> tuple[float, bool] | None:
    """Return (payout_yes, disputed) if the market has a final payout, else None."""
    if not m.closed or len(m.outcome_prices) < 2:
        return None
    try:
        p_yes = float(m.outcome_prices[0])
    except ValueError:
        return None
    if p_yes not in (0.0, 1.0):
        return None
    statuses = " ".join(m.uma_resolution_statuses).lower()
    if "disputed" in statuses and "resolved" not in statuses and not _uma_resolved(m):
        return None  # dispute still open -- wait for the final report
    return p_yes, "disputed" in statuses


def _uma_resolved(m: GammaMarket) -> bool:
    """Gamma's CURRENT resolution state is final (2026-12-24).

    `umaResolutionStatuses` is a history: a market that was disputed and then
    settled reads ["proposed", "disputed", "proposed"] forever, with no
    "resolved" entry. Reading finality out of that list alone left almost every
    market that had ever been disputed without an outcome -- 52 of the markets
    this lab had forecast, one since July -- and PAP 9.2(b)'s disputed-inclusive
    check with almost nothing to include."""
    return (m.uma_resolution_status or "").lower() == "resolved"


def extract_nonbinary_payout(m: GammaMarket) -> float | None:
    """0.5 when the market is finally settled 50-50, else None.

    Such a market has no YES/NO outcome to score a forecast against and never
    will. It is recorded as settled so the watcher stops asking."""
    if not m.closed or not _uma_resolved(m) or len(m.outcome_prices) < 2:
        return None
    try:
        prices = [float(p) for p in m.outcome_prices[:2]]
    except ValueError:
        return None
    return 0.5 if prices == [0.5, 0.5] else None


async def watch_resolutions(gamma: GammaClient, conn, limit: int = 200) -> int:
    """One poll round. Returns number of resolutions recorded."""
    recorded = 0
    candidates = unresolved_closed_markets(conn, limit=limit)
    if not candidates:
        return 0
    # Stamp the whole batch first, in ONE transaction, and unconditionally. A
    # market whose fetch fails, or one Gamma simply never finalizes, still has
    # to rotate to the back of the queue -- stamping only on success would
    # rebuild the same head-of-scan wedge the ordering exists to prevent.
    #
    # One transaction rather than one per candidate (2026-09-09): the per-row
    # form issued 200 separate write transactions per cycle, each a fresh
    # chance to collide with a long-running writer, and lock errors went from
    # 5-8 a day to 98 the day a second watcher started doing the same thing.
    # Batching also strengthens the guarantee -- every candidate is rotated
    # before ANY of them is fetched, so a mid-cycle crash cannot leave the
    # head of the queue unrotated.
    stamp = now_utc_iso()
    conn.executemany(
        "UPDATE markets SET resolution_checked_ts = ? WHERE condition_id = ?",
        [(stamp, cid) for cid in candidates],
    )
    conn.commit()
    for condition_id in candidates:
        try:
            m = await gamma.market_by_condition(condition_id)
        except Exception:
            log.warning("resolutions: gamma fetch failed",
                        extra={"ctx": {"condition_id": condition_id}})
            continue
        if m is None:
            continue
        # Keep closed flag in sync so the market leaves the snapshot loop.
        if m.closed:
            conn.execute(
                "UPDATE markets SET closed = 1, active = ?, last_synced_ts = ? WHERE condition_id = ?",
                (int(bool(m.active)), now_utc_iso(), condition_id),
            )
        final = extract_final_payout(m)
        if final is None:
            nonbinary = extract_nonbinary_payout(m)
            if nonbinary is not None:
                db.record_nonbinary_settlement(conn, condition_id, nonbinary)
            # Still commit the closed-flag update above -- don't hold a write
            # transaction open across the rest of a (possibly long) backlog scan.
            conn.commit()
            continue
        payout_yes, disputed = final
        db.record_resolution(
            conn, condition_id,
            resolved_ts=now_utc_iso(),
            payout_yes=payout_yes,
            disputed=disputed,
            source="gamma",
            venue_resolved_ts=parse_venue_ts(m.closed_time),
        )
        recorded += 1
        # Commit per-candidate: at limit=3000 a single end-of-loop commit would
        # hold one write transaction for minutes, locking out every other
        # connection (collector jobs, `lab status`, ad-hoc queries) for the
        # whole scan instead of a single statement's worth of time.
        conn.commit()
    if recorded:
        log.info("resolutions recorded", extra={"ctx": {"count": recorded}})
    return recorded
