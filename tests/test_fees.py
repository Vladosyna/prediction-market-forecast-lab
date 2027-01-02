"""Phase 15: venue fee-schedule lookup (src/lab/shadow/fees.py)."""

from __future__ import annotations

import pytest

from lab.shadow.fees import fee_usd_for, load_fee_schedule, taker_rate_for

SCHEDULE = {
    "schedule": [
        {"effective_from": "2020-01-01", "venue": "polymarket", "category": "default", "taker_rate": 0.04},
        {"effective_from": "2020-01-01", "venue": "polymarket", "category": "crypto", "taker_rate": 0.07},
        {"effective_from": "2020-01-01", "venue": "kalshi", "category": "default", "taker_rate": 0.05},
        {"effective_from": "2026-07-07", "venue": "kalshi", "category": "default", "taker_rate": 0.07},
    ]
}


def test_taker_rate_picks_category_specific_entry():
    assert taker_rate_for(SCHEDULE, "polymarket", "crypto", "2026-01-01") == pytest.approx(0.07)


def test_taker_rate_falls_back_to_default_category():
    assert taker_rate_for(SCHEDULE, "polymarket", "sports", "2026-01-01") == pytest.approx(0.04)


def test_taker_rate_selects_latest_entry_as_of_date():
    """The fixture's invented 0.05 gives way to 0.07 on 2026-07-07 -- a
    lookup before that date gets the old rate, on/after gets the new one."""
    assert taker_rate_for(SCHEDULE, "kalshi", "default", "2026-07-06") == pytest.approx(0.05)
    assert taker_rate_for(SCHEDULE, "kalshi", "default", "2026-07-07") == pytest.approx(0.07)
    assert taker_rate_for(SCHEDULE, "kalshi", "default", "2026-12-31") == pytest.approx(0.07)


def test_taker_rate_unknown_venue_defaults_to_zero():
    assert taker_rate_for(SCHEDULE, "manifold", "sports", "2026-01-01") == 0.0


def test_fee_usd_for_matches_derived_formula():
    # fee = stake * rate * (1 - entry_price)
    fee = fee_usd_for(SCHEDULE, "polymarket", "crypto", entry_price=0.60, stake_usd=1000.0,
                      as_of_ts="2026-01-01")
    assert fee == pytest.approx(1000.0 * 0.07 * 0.40)


def test_load_fee_schedule_missing_file_returns_empty(tmp_path):
    data = load_fee_schedule(tmp_path / "does_not_exist.yaml")
    assert data == {"version": 0, "schedule": []}


def test_load_fee_schedule_reads_real_file():
    data = load_fee_schedule()
    assert data["schedule"]  # the committed data/fee_schedule.yaml is non-empty
    assert any(e["venue"] == "polymarket" for e in data["schedule"])
    assert any(e["venue"] == "kalshi" for e in data["schedule"])


def test_the_venues_autumn_fee_changes_apply_from_their_dates():
    """Polymarket's changelog: sports 0.03 -> 0.05 on 2026-07-10, every category
    to 0.01 or 0.05 on 2026-11-20 at 23:59 UTC. A forecast is priced at the rate
    in force when it was made."""
    data = load_fee_schedule()

    def rate(category, ts):
        return taker_rate_for(data, "polymarket", category, ts)

    assert rate("sports", "2026-07-09T23:00:00+00:00") == pytest.approx(0.03)
    assert rate("sports", "2026-07-10T02:00:00+00:00") == pytest.approx(0.05)
    before, after = "2026-11-20T02:00:00+00:00", "2026-11-21T02:00:00+00:00"
    assert (rate("economics", before), rate("economics", after)) == (0.05, 0.01)
    assert rate("weather", after) == rate("entertainment", after) == 0.01
    assert rate("politics", after) == rate("a category with no entry", after) == 0.05
    assert rate("geopolitics", before) == rate("geopolitics", after) == 0.0
    assert taker_rate_for(data, "kalshi", "economics", after) == pytest.approx(0.07)


def test_kalshi_is_charged_from_the_first_confirmatory_day():
    """PAP 9.58: the entry used to begin on 2026-07-07, so the 2026-07-06
    forecasts were priced without a fee."""
    from lab.eval.run import CONFIRMATORY_START

    data = load_fee_schedule()
    for category in ("economics", "weather"):
        assert taker_rate_for(data, "kalshi", category, CONFIRMATORY_START) == pytest.approx(0.07)
