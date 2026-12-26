#!/usr/bin/env python3
"""The deciding numbers of the confirmatory analysis, computed a second time.

    python scripts/independent_check.py EXPORT --constants docs/confirmatory_constants.json
        --as-of 2027-01-31T00:00:00+00:00 --compare results.json [--out mine.json]

EXPORT is a weekly paper export: its .meta.json manifest, or a single .jsonl(.gz).
Computes H1's cell, H2's six cells and the two calibration slopes from that file,
following docs/pre_analysis_plan.md (3, 9.17, 9.26, 9.30, 9.35, 9.40, 9.41,
9.52-9.54) and importing nothing from src/lab. Two formula errors in the lab's
code passed its tests because the tests repeated the code's own logic, so where
there is a choice this takes another road to the same number:

  interval   the set of means whose mixture martingale stays under 1/alpha,
             found by bisection, not the closed-form boundary;
  rho        checked by minimising that interval's width numerically;
  net growth from the bankroll after each outcome, contract by contract;
  slope      2x2 Newton steps written out, cluster by cluster.

It prints which numbers differ from the lab's results, never their values. Before
the analysis instant it runs only against results marked as simulated, so that a
rehearsal is possible and an early look is not. The precision-weighted check's interval is a bootstrap with other random
draws, so that one is compared within a tenth of its width.
Exit code 0 = everything agrees, 1 = something differs, 2 = refused or unreadable.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml

DAY = 86400.0
WINDOW = ("2026-07-06T00:00:00+00:00", "2026-12-31T23:59:59+00:00")
KALSHI_LOST_DAYS = [("2026-08-11", "2026-08-16"), ("2026-08-30", "2026-08-30"),
                    ("2026-09-02", "2026-09-07"), ("2026-09-18", "2026-09-25")]
H2 = [("m1_debiased", "polymarket"), ("m1_debiased", "kalshi"), ("m1_hier@kalshi", "kalshi")]
KELLY, CAP = 0.2, 0.05                      # section 8 of the brief, PAP 9.41
PRICE_BINS = (0.05, 0.2, 0.4, 0.6, 0.8, 0.95)


def unix(text: str) -> float:
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()


def read_export(path: Path):
    files = [path]
    if path.name.endswith(".meta.json"):
        parts = json.loads(path.read_text(encoding="utf-8")).get("parts")
        files = ([path.parent / p["file"] for p in parts] if parts
                 else [Path(str(path)[:-len(".meta.json")])])
    for f in files:
        with (gzip.open if f.suffix == ".gz" else open)(f, "rt", encoding="utf-8") as fh:
            for line in fh:
                # Cheap test first: most rows belong to other models.
                if '"m0_market"' in line or '"m1_debiased"' in line or '"m1_hier@kalshi"' in line:
                    yield json.loads(line)


def scored(row: dict, as_of: float) -> bool:
    """The confirmatory sample; sets the stated horizon and end on the way."""
    if row["category"] == "sports" or not WINDOW[0] <= row["forecast_ts"] <= WINDOW[1]:
        return False
    day = row["forecast_ts"][:10]
    if row["venue"] == "kalshi" and any(a <= day <= b for a, b in KALSHI_LOST_DAYS):
        return False
    made = unix(row["forecast_ts"])
    if row["days_to_resolution_at_ts"] is not None:
        end = made + row["days_to_resolution_at_ts"] * DAY
    elif row["end_date_iso"]:
        end = unix(row["end_date_iso"])
    else:
        return False
    row["horizon"] = (end - made) / DAY
    resolved = unix(row["venue_resolved_ts"] or row["resolved_ts"])
    row["realized"] = (resolved - made) / DAY
    return round(end) + 7 * DAY <= as_of and unix(row["resolved_ts"]) <= as_of


# --- the interval ---------------------------------------------------------------

def half_width(v: float, n: int, rho: float, alpha: float) -> float:
    """Largest |mean - mu| not rejected: the two-sided Gaussian mixture martingale
    sqrt(rho/(v+rho)) * exp(S^2 / (2(v+rho))), S = n * (mean - mu), at 1/alpha."""
    def log_martingale(gap: float) -> float:
        return 0.5 * math.log(rho / (v + rho)) + (n * gap) ** 2 / (2.0 * (v + rho))

    lo, hi = 0.0, 1.0
    while log_martingale(hi) < -math.log(alpha):
        hi *= 2.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if log_martingale(mid) < -math.log(alpha) else (lo, mid)
    return (lo + hi) / 2.0


def best_rho(v: float, alpha: float) -> float:
    """The rho that makes the interval narrowest when the variance process is v."""
    a, b = math.log(v) - 12.0, math.log(v) + 6.0
    g = (math.sqrt(5.0) - 1.0) / 2.0
    for _ in range(120):
        c, d = b - g * (b - a), a + g * (b - a)
        if half_width(v, 1, math.exp(c), alpha) < half_width(v, 1, math.exp(d), alpha):
            b = d
        else:
            a = c
    return math.exp((a + b) / 2.0)


def interval(means: list[float], rho: float, alpha: float):
    n = len(means)
    if n < 2 or rho <= 0.0:
        return None
    center = math.fsum(means) / n
    v = n * math.fsum((x - center) ** 2 for x in means) / (n - 1)
    w = half_width(v, n, rho, alpha)
    return [center - w, center + w]


# --- one forecast ---------------------------------------------------------------

def fee_rate(schedule: list[dict], venue: str, category: str, when: float) -> float:
    for wanted in (category, "default"):
        known = [(unix(e["effective_from"]), e["taker_rate"]) for e in schedule
                 if e["venue"] == venue and e["category"] == wanted]
        known = [k for k in known if k[0] <= when]
        if known:
            return float(max(known)[1])
    return 0.0


def bankroll_growth(row: dict, rate: float) -> tuple[float, float]:
    """log(bankroll after) if YES happens and if NO happens, from a bankroll of 1."""
    side_yes = row["p_yes"] > row["p_market_at_ts"]
    believed = row["p_yes"] if side_yes else 1.0 - row["p_yes"]
    ask = (row["p_market_at_ts"] if side_yes else 1.0 - row["p_market_at_ts"])
    ask += max(row["spread_at_ts"] or 0.0, 0.0) / 2.0
    price = ask + rate * ask * (1.0 - ask)      # one contract, taker fee included
    if not 0.0 < price < 1.0 or believed <= price:
        return 0.0, 0.0
    odds = (1.0 - price) / price                # Kelly: p - (1-p)/odds
    stake = min(KELLY * (believed - (1.0 - believed) / odds), CAP)
    contracts = stake / price
    win, lose = math.log(1.0 - stake + contracts), math.log(1.0 - stake)
    return (win, lose) if side_yes else (lose, win)


# --- cells ----------------------------------------------------------------------

def precision_weighted(rows: list[dict], diffs: list[float], seed: int = 20270131):
    """Inverse-variance pooling over price buckets of 30+ rows, at least three of
    them, with a bootstrap over events. Returns (estimate, [lo, hi])."""
    clusters = sorted({r["cluster"] for r in rows})
    where = {c: i for i, c in enumerate(clusters)}
    bucket = np.array([sum(r["p_market_at_ts"] >= b for b in PRICE_BINS) for r in rows])
    cluster = np.array([where[r["cluster"]] for r in rows])
    d = np.array(diffs)

    def pool(times: np.ndarray):
        num = den = 0.0
        used = 0
        for b in range(len(PRICE_BINS) + 1):
            here = bucket == b
            w = times[cluster[here]]
            n = w.sum()
            if n < 30:
                continue
            mean = (w * d[here]).sum() / n
            var = max((w * (d[here] - mean) ** 2).sum() / (n - 1) / n, 1e-12)
            num, den, used = num + mean / var, den + 1.0 / var, used + 1
        return num / den if used >= 3 else None

    estimate = pool(np.ones(len(clusters)))
    if estimate is None:
        return None, None
    rng = np.random.default_rng(seed)
    even = np.full(len(clusters), 1.0 / len(clusters))
    draws = [x for _ in range(2000)
             if (x := pool(rng.multinomial(len(clusters), even).astype(float))) is not None]
    return estimate, [float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))]


def cell(rows: list[dict], fixed: dict, schedule: list[dict]) -> dict:
    alpha = fixed["alpha"]
    skill, net, sd = defaultdict(list), defaultdict(list), defaultdict(list)
    diffs = []
    for r in rows:
        y, p, q = r["payout_yes"], r["p_yes"], r["p_market_at_ts"]
        diffs.append((q - y) ** 2 - (p - y) ** 2)
        skill[r["cluster"]].append(diffs[-1])
        rate = fee_rate(schedule, r["venue"], r["category"], unix(r["forecast_ts"]))
        net[r["cluster"]].append(bankroll_growth(r, rate)[0 if y == 1.0 else 1])
        # Two possible differences, (q-1)^2-(p-1)^2 and q^2-p^2, with odds q : 1-q.
        a, b = (q - 1) ** 2 - (p - 1) ** 2, q ** 2 - p ** 2
        m = q * a + (1 - q) * b
        sd[r["cluster"]].append(math.sqrt(max(q * (a - m) ** 2 + (1 - q) * (b - m) ** 2, 0.0)))
    average = {k: [math.fsum(v) / len(v) for v in table.values()]
               for k, table in (("skill", skill), ("net", net), ("sd", sd))}
    n = len(skill)
    pw, pw_ci = precision_weighted(rows, diffs)
    return {"n_rows": len(rows), "n_clusters": n,
            "skill": math.fsum(average["skill"]) / n,
            "skill_cs": interval(average["skill"], fixed["rho"], alpha),
            "skill_pw": pw, "skill_pw_ci": pw_ci,
            "net_growth": math.fsum(average["net"]) / n,
            "net_growth_cs": interval(average["net"], fixed["rho_net"], alpha),
            # The file's scale against this program's own, from the rows it can see.
            "rho_is_optimal": abs(best_rho(fixed["n"] * fixed["s2"], alpha) / fixed["rho"] - 1) < 1e-3,
            "s2_ratio": math.fsum(x * x for x in average["sd"]) / n / fixed["s2"]}


def above_zero(ci) -> bool:
    return ci is not None and ci[0] > 0.0


def slope(rows: list[dict]) -> dict:
    events = defaultdict(list)
    for r in rows:
        q = r["p_market_at_ts"]
        events[r["cluster"]].append((math.log(q) - math.log1p(-q), r["payout_yes"]))
    groups = [np.array(v).T for v in events.values()]
    a, b = 0.0, 1.0
    for step in range(100):
        g0 = g1 = h00 = h01 = h11 = m00 = m01 = m11 = 0.0
        for x, y in groups:
            q = 1.0 / (1.0 + np.exp(-(a + b * x)))
            e, w = y - q, q * (1.0 - q)
            s0, s1 = float(e.mean()), float((e * x).mean())    # an event weighs one
            g0, g1 = g0 + s0, g1 + s1
            m00, m01, m11 = m00 + s0 * s0, m01 + s0 * s1, m11 + s1 * s1
            h00 += float(w.mean())
            h01 += float((w * x).mean())
            h11 += float((w * x * x).mean())
        det = h00 * h11 - h01 * h01
        da, db = (h11 * g0 - h01 * g1) / det, (h00 * g1 - h01 * g0) / det
        if max(abs(da), abs(db)) < 1e-11:
            break
        a, b = a + da, b + db
    # Second diagonal element of H^-1 M H^-1: the row of H^-1 is (-h01, h00) / det.
    u0, u1 = -h01 / det, h00 / det
    n = len(groups)
    se = math.sqrt((u0 * u0 * m00 + 2 * u0 * u1 * m01 + u1 * u1 * m11) * n / (n - 1))
    return {"n_rows": len(rows), "n_clusters": n, "slope": b, "se": se,
            "ci": [b - 1.959963984540054 * se, b + 1.959963984540054 * se]}


def compare(mine: dict, lab: dict) -> list[str]:
    """Names of the numbers that differ."""
    wrong = []

    def same(name: str, x, y, tolerance: float) -> None:
        if x is None or y is None:
            ok = x is None and y is None
        elif isinstance(x, list):
            ok = all(abs(i - j) <= tolerance for i, j in zip(x, y))
        else:
            ok = abs(x - y) <= tolerance
        if not ok:
            wrong.append(name)

    cells = dict(lab["H2"]["cells"])
    cells[lab["H1"]["cell"]] = lab["H1"]["result"]
    if set(cells) != set(mine["cells"]):
        wrong.append("which cells exist")
    for key in sorted(set(cells) & set(mine["cells"])):
        a, b = mine["cells"][key], cells[key]
        for field in ("n_rows", "n_clusters"):
            same(f"{key} {field}", a[field], b[field], 0)
        for field in ("skill", "skill_cs", "skill_pw", "net_growth", "net_growth_cs"):
            same(f"{key} {field}", a[field], b[field], 1e-9)
        width = abs(b["skill_pw_ci"][1] - b["skill_pw_ci"][0]) if b["skill_pw_ci"] else 0.0
        same(f"{key} skill_pw_ci", a["skill_pw_ci"], b["skill_pw_ci"], 0.1 * width)
        if not a["rho_is_optimal"] or not 0.5 < a["s2_ratio"] < 2.0:
            wrong.append(f"{key} scale of the interval")
    for venue in sorted(lab["slopes"]):
        for kind, theirs in lab["slopes"][venue].items():
            ours = mine["slopes"].get(venue, {}).get(kind)
            for field in ("n_rows", "n_clusters", "slope", "se", "ci"):
                same(f"slope {venue} {kind} {field}", ours and ours[field],
                     theirs and theirs[field], 1e-7)
    if mine["H1_supported"] != lab["H1"]["supported"]:
        wrong.append("whether H1 is supported")
    if sorted(mine["H2_supported_by"]) != sorted(lab["H2"]["supported_by"]):
        wrong.append("which cells support H2")
    return wrong


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("export", type=Path)
    ap.add_argument("--constants", type=Path, required=True)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--fees", type=Path,
                    default=Path(__file__).resolve().parents[1] / "data" / "fee_schedule.yaml")
    ap.add_argument("--compare", type=Path, required=True, help="results of `lab confirm`")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    lab = json.loads(args.compare.read_text(encoding="utf-8"))
    if lab["as_of"] != args.as_of:
        print(f"refused: the lab's results are as of {lab['as_of']}", file=sys.stderr)
        return 2
    if not lab["simulated"] and datetime.now(timezone.utc).timestamp() < unix(args.as_of):
        print("refused: real outcomes may not be scored before the analysis instant",
              file=sys.stderr)
        return 2

    fixed = json.loads(args.constants.read_text(encoding="utf-8"))["cells"]
    schedule = yaml.safe_load(args.fees.read_text(encoding="utf-8"))["schedule"]
    as_of = unix(args.as_of)
    cells, prices = defaultdict(list), defaultdict(list)
    for row in read_export(args.export):
        if not scored(row, as_of):
            continue
        row["cluster"] = row["event_id"] or row["condition_id"]
        model, venue = row["model_id"], row["venue"]
        if model == "m0_market":
            for kind, days in (("stated", row["horizon"]), ("realized", row["realized"])):
                if days >= 30:
                    prices[venue, kind].append(row)
        else:
            if (model, venue) == ("m1_debiased", "polymarket") and row["horizon"] >= 30:
                cells["m1_debiased|polymarket|hs:ge30d"].append(row)
            if (model, venue) in H2 and row["category"] in ("economics", "weather"):
                cells[f"{model}|{venue}|{row['category']}"].append(row)

    done = {key: cell(rows, fixed[key], schedule) for key, rows in cells.items()}
    slopes: dict[str, dict] = defaultdict(dict)
    for (venue, kind), rows in prices.items():
        slopes[venue][kind] = slope(rows)

    def passes(c: dict, net: bool) -> bool:
        return (c["n_clusters"] >= 200 and above_zero(c["skill_cs"]) and above_zero(c["skill_pw_ci"])
                and (not net or above_zero(c["net_growth_cs"])))

    h1 = "m1_debiased|polymarket|hs:ge30d"
    mine = {"cells": done, "slopes": slopes, "H1_supported": h1 in done and passes(done[h1], False),
            "H2_supported_by": [k for k, c in done.items() if k != h1 and passes(c, True)]}
    if args.out:
        args.out.write_text(json.dumps(mine, indent=1), encoding="utf-8")
    wrong = compare(mine, lab)
    for name in wrong:
        print(f"DIFFERS: {name}")
    print("FAIL" if wrong else f"OK: {len(done)} cells and {len(prices)} slopes agree")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
