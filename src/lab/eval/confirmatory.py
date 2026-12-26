"""The confirmatory analysis as amended by PAP 9.52-9.55, run by hand once.

`lab confirm-constants` fixes the interval scale of every cell from prices and
stated end dates alone; `lab confirm --as-of 2027-01-31T00:00:00+00:00` computes
the results with those constants and writes one JSON file. Nothing here runs in
the nightly evaluation, the weekly report or the dashboard, nothing is written
to eval_runs, and a database holding real outcomes is refused before the
analysis instant (PAP 9.40): the analysis is blind until then.

What each addendum adds to the matrix `lab eval --as-of` computes:
9.52  the confidence sequence with rho = n * s^2 / m, one constant per cell,
      with the interval as originally coded beside it;
9.53  the calibration slope of the market's own price, per venue;
9.54  the cells that decide H1 and H2, and alpha = 0.05/6 for H2's six;
9.55  the `committed_before_resolution` and `frozen_horizon` checks (their row
      filters live with the others, in eval/run.py).

scripts/independent_check.py recomputes the deciding numbers from the published
export without importing anything from this package.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Iterable, Iterator

import numpy as np

from lab.eval.anytime import _normal_mixture_radius, _optimal_rho
from lab.eval.net_of_cost import row_growth
from lab.eval.run import (
    ALL_CATEGORIES, CONFIRMATORY_AS_OF, CONFIRMATORY_END, CONFIRMATORY_START,
    KALSHI_EXCLUSION_WINDOWS, ROBUSTNESS_CHECKS, SCOREABLE_SQL, _event_cluster_ids,
    _realized_horizon_bucket, _stated_horizon_bucket, challenger_registered_ts,
    resolved_forecast_rows,
)
from lab.eval.scoring import brier, honesty_tier
from lab.eval.stratified import precision_weighted_skill
from lab.store.db import get_meta
from lab.util import PROJECT_ROOT, now_utc_iso

ALPHA = 0.05
LONG_HORIZON = "hs:ge30d"          # both >=30-day buckets as one stratum (PAP 9.54)
_LONG_BUCKETS = ("30to90d", "gt90d")
NULL_CONTROL = "null_control"
SIMULATED_META_KEY = "simulated_outcomes"

H1_CELL = ("m1_debiased", "polymarket", LONG_HORIZON)
H2_CELLS = tuple(
    (model, venue, category)
    for model, venue in (("m1_debiased", "polymarket"), ("m1_debiased", "kalshi"),
                         ("m1_hier@kalshi", "kalshi"))
    for category in ("economics", "weather"))
MIN_CLUSTERS = 200                 # PAP section 3: below it, INSUFFICIENT


def cell_key(model: str, venue: str, stratum: str) -> str:
    return f"{model}|{venue}|{stratum}"


def cell_alpha(model: str, venue: str, stratum: str) -> float:
    return ALPHA / len(H2_CELLS) if (model, venue, stratum) in H2_CELLS else ALPHA


def _strata(row, null_control: set[str]) -> list[str]:
    """Every cell of its model and venue that a row belongs to."""
    if row["condition_id"] in null_control:
        return [NULL_CONTROL]
    out = [ALL_CATEGORIES] + ([row["category"]] if row["category"] else [])
    bucket = _stated_horizon_bucket(row)
    if bucket:
        out.append(f"hs:{bucket}")
    if bucket in _LONG_BUCKETS:
        out.append(LONG_HORIZON)
    return out


# --- constants, fixed without outcomes ----------------------------------------

def _forecast_rows(conn, model_id: str, venue: str, as_of: str) -> Iterator[list[dict]]:
    """Every confirmatory forecast whose stated end is seven days before `as_of`,
    resolved or not. The resolutions table is deliberately not in this query."""
    query = f"""
        SELECT f.condition_id, f.p_yes, f.p_market_at_ts, f.spread_at_ts, f.ts AS forecast_ts,
               f.days_to_resolution_at_ts, m.venue, m.category, m.event_id, m.end_date_iso
        FROM forecasts f JOIN markets m ON m.condition_id = f.condition_id
        WHERE f.model_id = ? AND m.venue = ? AND f.ts >= ? AND f.ts <= ? AND {SCOREABLE_SQL}
    """
    params: list[Any] = [model_id, venue, CONFIRMATORY_START, CONFIRMATORY_END, as_of]
    if venue == "kalshi":
        for lo, hi in KALSHI_EXCLUSION_WINDOWS:
            query += " AND NOT date(f.ts) BETWEEN ? AND ?"
            params += [lo, hi]
    registered_ts = challenger_registered_ts(conn, model_id)
    if registered_ts is not None:
        query += " AND f.ts >= ?"
        params.append(registered_ts)
    cur = conn.execute(query, params)
    while batch := cur.fetchmany(50_000):
        yield [dict(r) for r in batch]


def _design_sds(rows: list[dict], config: dict[str, Any],
                schedule: dict[str, Any] | None) -> tuple[np.ndarray, np.ndarray]:
    """Per row, the standard deviation of its paired Brier difference and of its
    net growth if the market's price is the true probability. Each takes two
    values, one per outcome, so its sd is |difference| * sqrt(p(1-p))."""
    p_market = np.array([r["p_market_at_ts"] for r in rows], dtype=float)
    p_model = np.array([r["p_yes"] for r in rows], dtype=float)
    spread = np.sqrt(p_market * (1.0 - p_market))
    if_yes, _ = row_growth([{**r, "payout_yes": 1.0} for r in rows], config, schedule)
    if_no, _ = row_growth([{**r, "payout_yes": 0.0} for r in rows], config, schedule)
    return 2.0 * np.abs(p_market - p_model) * spread, np.abs(if_yes - if_no) * spread


def design_constants(conn, config: dict[str, Any], as_of: str) -> dict[str, dict[str, float]]:
    """{cell: n, s2, s2_net, alpha, rho, rho_net}. s2 is the mean over clusters of
    the squared cluster average of the row sds, i.e. rows of one event count as
    perfectly correlated (PAP 9.52). Cells whose model never departs from the
    price have s2 = 0 and are left out: their skill is exactly zero."""
    from lab.forecast import null_control_ids_by_venue
    from lab.shadow.fees import load_fee_schedule

    schedule = load_fee_schedule()
    out: dict[str, dict[str, float]] = {}
    models = [r["model_id"] for r in conn.execute(
        "SELECT DISTINCT model_id FROM forecasts ORDER BY model_id")]
    null_control = null_control_ids_by_venue(conn, config)
    for model_id in models:
        for venue in sorted(null_control):
            # stratum -> cluster -> [sum of sd, sum of net sd, rows]
            sums: dict[str, dict[str, list[float]]] = {}
            for rows in _forecast_rows(conn, model_id, venue, as_of):
                sd, sd_net = _design_sds(rows, config, schedule)
                for row, a, b in zip(rows, sd.tolist(), sd_net.tolist()):
                    cluster = row["event_id"] or row["condition_id"]
                    for stratum in _strata(row, null_control[venue]):
                        t = sums.setdefault(stratum, {}).setdefault(cluster, [0.0, 0.0, 0])
                        t[0] += a
                        t[1] += b
                        t[2] += 1
            for stratum, clusters in sorted(sums.items()):
                t = np.array(list(clusters.values()))
                n = len(t)
                s2 = float(np.mean((t[:, 0] / t[:, 2]) ** 2))
                s2_net = float(np.mean((t[:, 1] / t[:, 2]) ** 2))
                if s2 == 0.0:
                    continue
                alpha = cell_alpha(model_id, venue, stratum)
                unit = _optimal_rho(alpha, n)      # n / m; the coded rho stopped here
                out[cell_key(model_id, venue, stratum)] = {
                    "n": n, "s2": s2, "s2_net": s2_net, "alpha": alpha,
                    "rho": unit * s2, "rho_net": unit * s2_net}
    return out


# --- statistics ---------------------------------------------------------------

def _cluster_means(values: np.ndarray, clusters: np.ndarray) -> np.ndarray:
    _, idx = np.unique(clusters, return_inverse=True)
    return np.bincount(idx, weights=values) / np.bincount(idx)


def interval(cluster_values: np.ndarray, rho: float, alpha: float) -> list[float] | None:
    """The normal-mixture confidence sequence at the full sample, for a fixed rho."""
    n = len(cluster_values)
    if n < 2 or rho <= 0.0:
        return None
    center = float(np.mean(cluster_values))
    radius = _normal_mixture_radius(n * float(np.var(cluster_values, ddof=1)), n, alpha, rho)
    return [center - radius, center + radius]


def score_cell(rows: list[dict], constants: dict[str, float], config: dict[str, Any],
               schedule: dict[str, Any] | None) -> dict[str, Any]:
    p_model = np.array([r["p_yes"] for r in rows], dtype=float)
    p_market = np.array([r["p_market_at_ts"] for r in rows], dtype=float)
    y = np.array([r["payout_yes"] for r in rows], dtype=float)
    clusters = _event_cluster_ids(rows)
    diffs = brier(p_market, y) - brier(p_model, y)
    skill = _cluster_means(diffs, clusters)
    growth, bet = row_growth(rows, config, schedule)
    net = _cluster_means(growth, clusters)
    pw = precision_weighted_skill(diffs, p_market, clusters,
                                  iterations=config["eval"]["bootstrap_iterations"])
    n, alpha = len(skill), constants["alpha"]
    coded_rho = _optimal_rho(ALPHA, n)
    return {
        "n_rows": len(rows), "n_clusters": n, "tier": honesty_tier(n), "alpha": alpha,
        "skill": float(np.mean(skill)),
        "skill_cs": interval(skill, constants["rho"], alpha),
        "skill_cs_as_coded": interval(skill, coded_rho, ALPHA),
        "skill_pw": pw.skill_pw, "skill_pw_ci": None if pw.ci_lo is None else [pw.ci_lo, pw.ci_hi],
        "n_strata_pw": pw.n_strata,
        "net_growth": float(np.mean(net)),
        "net_growth_cs": interval(net, constants["rho_net"], alpha),
        "net_growth_cs_as_coded": interval(net, coded_rho, ALPHA),
        "net_bet_share": float(np.mean(bet)),
    }


def _above_zero(ci: list[float] | None) -> bool:
    return ci is not None and ci[0] > 0.0


def supported(cell: dict[str, Any], net_leg: bool, as_coded: bool = False) -> bool:
    """PAP section 3 with 9.41 and 9.54: enough clusters, the sequence and the
    precision-weighted check above zero, and for H2 the net-of-cost sequence too."""
    tag = "_as_coded" if as_coded else ""
    return (cell["n_clusters"] >= MIN_CLUSTERS and _above_zero(cell["skill_cs" + tag])
            and _above_zero(cell["skill_pw_ci"])
            and (not net_leg or _above_zero(cell["net_growth_cs" + tag])))


def calibration_slope(rows: list[dict]) -> dict[str, float] | None:
    """Logistic regression of the outcome on logit(p_market). Every event has
    total weight 1; the 95% interval is normal, from the event-clustered
    sandwich variance with the G/(G-1) factor (PAP 9.53)."""
    if not rows:
        return None
    p = np.array([r["p_market_at_ts"] for r in rows], dtype=float)
    y = np.array([r["payout_yes"] for r in rows], dtype=float)
    _, idx = np.unique(_event_cluster_ids(rows), return_inverse=True)
    n_clusters = int(idx.max()) + 1
    weight = 1.0 / np.bincount(idx)[idx]
    x = np.column_stack([np.ones(len(p)), np.log(p / (1.0 - p))])
    theta = np.array([0.0, 1.0])
    try:
        for _ in range(50):
            q = 1.0 / (1.0 + np.exp(-x @ theta))
            hessian = (x * (weight * q * (1.0 - q))[:, None]).T @ x
            step = np.linalg.solve(hessian, x.T @ (weight * (y - q)))
            theta = theta + step
            if np.abs(step).max() < 1e-10:
                break
        else:
            return None
        q = 1.0 / (1.0 + np.exp(-x @ theta))
        hessian = (x * (weight * q * (1.0 - q))[:, None]).T @ x
        scores = (weight * (y - q))[:, None] * x
        by_cluster = np.column_stack(
            [np.bincount(idx, weights=scores[:, k], minlength=n_clusters) for k in (0, 1)])
        bread = np.linalg.inv(hessian)
        variance = bread @ (by_cluster.T @ by_cluster) @ bread * n_clusters / (n_clusters - 1)
    except (np.linalg.LinAlgError, ZeroDivisionError):
        return None
    se = float(np.sqrt(variance[1, 1]))
    return {"n_rows": len(rows), "n_clusters": n_clusters, "intercept": float(theta[0]),
            "slope": float(theta[1]), "se": se,
            "ci": [float(theta[1]) - 1.959963984540054 * se,
                   float(theta[1]) + 1.959963984540054 * se]}


# --- the run ------------------------------------------------------------------

def identify_copy(db_path: str) -> dict[str, Any]:
    """SHA-256 and size of the database file, written beside whatever is computed
    from it. Only a finished copy has one: a live database keeps recent rows in its
    -wal file, so its main file alone is not what the queries read."""
    path = PROJECT_ROOT / db_path      # an absolute db_path stays as it is
    wal = Path(f"{path}-wal")
    if wal.exists() and wal.stat().st_size > 0:
        raise RuntimeError(f"{path} is in use: work on a finished copy of it (PAP 9.56)")
    with open(path, "rb") as fh:
        return {"sha256": hashlib.file_digest(fh, "sha256").hexdigest(),
                "bytes": path.stat().st_size}

def is_simulated(conn) -> bool:
    return get_meta(conn, SIMULATED_META_KEY) == "1"


def refuse_if_it_would_unblind(conn, as_of: str) -> None:
    """Real outcomes may be scored only at the pre-registered instant, once it
    has passed. A copy whose outcomes were replaced says so in `meta`
    (scripts/make_rehearsal_db.py) and may be scored at any time."""
    if is_simulated(conn):
        return
    if as_of != CONFIRMATORY_AS_OF:
        raise RuntimeError(f"the confirmatory analysis is fixed at {CONFIRMATORY_AS_OF} (PAP 9.40)")
    if now_utc_iso() < CONFIRMATORY_AS_OF:
        raise RuntimeError(
            f"refusing to score real outcomes before {CONFIRMATORY_AS_OF}: the analysis is blind "
            "until then. Rehearse on a copy from scripts/make_rehearsal_db.py")


def run_confirmatory(conn, config: dict[str, Any], as_of: str,
                     constants: dict[str, dict[str, float]],
                     checks: Iterable[str] = tuple(ROBUSTNESS_CHECKS)) -> dict[str, Any]:
    from lab.forecast import null_control_ids_by_venue
    from lab.jobs import _log_phase
    from lab.shadow.fees import load_fee_schedule

    refuse_if_it_would_unblind(conn, as_of)
    schedule = load_fee_schedule()
    null_control = null_control_ids_by_venue(conn, config)

    def fetch(model_id: str, venue: str, **spec) -> list[dict]:
        rows = resolved_forecast_rows(
            conn, model_id, None, venue=venue, since_ts=CONFIRMATORY_START,
            until_ts=min(CONFIRMATORY_END, as_of), apply_exclusions=True, recorded_by=as_of,
            scoreable_at=as_of if spec.get("censor", True) else None,
            include_disputed=spec.get("include_disputed", False))
        return spec["filter"](rows) if "filter" in spec else rows

    pairs = sorted({tuple(key.split("|")[:2]) for key in constants})

    def score_matrix(label: str, **spec) -> dict[str, dict[str, Any]]:
        """Every cell that has constants, one model and venue in memory at a time."""
        out: dict[str, dict[str, Any]] = {}
        for model_id, venue in pairs:
            if spec.get("models") and model_id not in spec["models"]:
                continue
            _log_phase("confirm", f"{label} {model_id} {venue}")
            cells: dict[str, list[dict]] = {}
            for row in fetch(model_id, venue, **spec):
                for stratum in _strata(row, null_control[venue]):
                    cells.setdefault(cell_key(model_id, venue, stratum), []).append(row)
            for key, rows in cells.items():
                if key in constants:
                    out[key] = score_cell(rows, constants[key], config, schedule)
        return out

    matrix = score_matrix("primary")
    # The same matrix and the same constants under every pre-registered check.
    robustness = {name: score_matrix(name, **ROBUSTNESS_CHECKS[name]) for name in checks}

    slopes: dict[str, dict[str, Any]] = {}
    for venue in sorted(null_control):
        rows = [r for r in fetch("m0_market", venue)
                if r["condition_id"] not in null_control[venue]]
        slopes[venue] = {
            name: calibration_slope([r for r in rows if bucket(r) in _LONG_BUCKETS])
            for name, bucket in (("stated", _stated_horizon_bucket),
                                 ("realized", _realized_horizon_bucket))}

    h1 = matrix.get(cell_key(*H1_CELL))
    h2 = {cell_key(*c): matrix[cell_key(*c)] for c in H2_CELLS if cell_key(*c) in matrix}
    return {
        "as_of": as_of, "simulated": is_simulated(conn), "computed_at": now_utc_iso(),
        "H1": {"cell": cell_key(*H1_CELL), "result": h1,
               "supported": h1 is not None and supported(h1, net_leg=False),
               "supported_as_coded": h1 is not None and supported(h1, False, as_coded=True)},
        "H2": {"cells": h2,
               "supported_by": [k for k, c in h2.items() if supported(c, net_leg=True)],
               "supported_by_as_coded": [k for k, c in h2.items()
                                         if supported(c, True, as_coded=True)]},
        "slopes": slopes, "robustness": robustness, "matrix": matrix,
    }
