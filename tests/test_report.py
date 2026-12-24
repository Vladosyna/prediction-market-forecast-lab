

def test_report_withholds_precorrection_kalshi_results(tmp_path):
    """PAP 9.25: Kalshi eval_runs rows written before 2026-08-26 were computed
    over an inflated n -- that venue had no event clustering, so each leg of one
    question counted as an independent observation. MAX(ts) retires most of them
    on the next nightly run; this filter covers the case that it would not, a
    combination that stops being computed and leaves its last stale row as the
    newest forever."""
    from lab.eval.report import latest_eval_rows
    from lab.store import db

    conn = db.connect(tmp_path / "lab.db")
    rows = [
        ("m1_debiased", "all_time", "kalshi", "economics", "2026-08-20T02:00:00+00:00", 1649),
        ("m1_debiased", "all_time", "polymarket", "economics", "2026-08-20T02:00:00+00:00", 1058),
        ("m0_market", "all_time", "kalshi", "economics", "2026-08-27T02:00:00+00:00", 243),
    ]
    for model, window, venue, cat, ts, n in rows:
        conn.execute(
            "INSERT INTO eval_runs (ts, model_id, window_label, venue, category, n, "
            "n_event_clusters) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ts, model, window, venue, cat, n, n),
        )
    conn.commit()

    got = {(r["model_id"], r["venue"]) for r in latest_eval_rows(conn)}
    assert ("m1_debiased", "kalshi") not in got        # stale, withheld
    assert ("m1_debiased", "polymarket") in got        # same age, unaffected venue
    assert ("m0_market", "kalshi") in got              # recomputed, shown
    conn.close()


def test_mde_is_per_category_and_clustered_by_event():
    import numpy as np
    import pytest

    from lab.eval.report import _mde_by_category

    def pair(cid, category, event, p_yes, y):
        return {"condition_id": cid, "category": category, "event_id": event,
                "p_yes": p_yes, "p_market_at_ts": 0.5, "payout_yes": y}

    rows = [pair("a", "economics", "E", 0.6, 1.0), pair("b", "economics", "E", 0.7, 1.0),
            pair("c", "economics", None, 0.4, 1.0), pair("d", "weather", None, 0.9, 1.0),
            pair("e", None, None, 0.2, 0.0)]
    gain = {r["condition_id"]: 0.25 - (r["p_yes"] - r["payout_yes"]) ** 2 for r in rows}
    event_mean = (gain["a"] + gain["b"]) / 2

    def expected(values):
        return 2.8 * np.std(values, ddof=1) / np.sqrt(len(values))

    got = _mde_by_category(rows)
    assert got["economics"] == pytest.approx(expected([event_mean, gain["c"]]))
    assert got["ALL"] == pytest.approx(expected([event_mean, gain["c"], gain["d"], gain["e"]]))
    assert set(got) == {"economics", "ALL"}, "one cluster has no spread to measure"
