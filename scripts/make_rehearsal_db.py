#!/usr/bin/env python3
"""Copy the lab's database and replace every outcome in the copy with a random one.

    python scripts/make_rehearsal_db.py data/lab.db /root/rehearsal/lab.db

For rehearsing `lab confirm` before 2027-01-31 while the analysis stays blind.
In the copy every resolved market gets a new payout, YES with probability
1/(1+exp(-slope*logit(p))) where p is the price of its first forecast; markets
stated to have ended seven days before --as-of but not resolved yet get one too,
so the rehearsal has the size of the real run. Tables that hold results computed
from real outcomes are emptied, and `meta` records simulated_outcomes = 1, which
is what lets `lab confirm` run on it. The source is opened read-only and no
payout is ever printed. Refuses an existing destination.
"""

from __future__ import annotations

import argparse
import math
import random
import sqlite3
from pathlib import Path

RESULT_TABLES = ("eval_runs", "wealth_ledger", "shadow_trades", "postmortems")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", type=Path)
    ap.add_argument("destination", type=Path)
    ap.add_argument("--as-of", default="2027-01-31T00:00:00+00:00")
    ap.add_argument("--slope", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    if args.destination.exists():
        raise SystemExit(f"{args.destination} exists")

    source = sqlite3.connect(f"{args.source.resolve().as_uri()}?mode=ro", uri=True)
    db = sqlite3.connect(args.destination)
    source.backup(db)
    source.close()
    for table in RESULT_TABLES:
        db.execute(f"DELETE FROM {table}")

    db.execute("CREATE TEMP TABLE first_price AS "
               "SELECT condition_id, p_market_at_ts AS p, MIN(id) FROM forecasts GROUP BY condition_id")
    db.execute(
        """INSERT INTO resolutions (condition_id, resolved_ts, payout_yes, disputed, source)
           SELECT m.condition_id, strftime('%Y-%m-%dT%H:%M:%S+00:00', m.end_date_iso, '+1 day'),
                  0.0, 0, 'simulated'
           FROM markets m JOIN first_price USING (condition_id)
           WHERE julianday(m.end_date_iso) <= julianday(?) - 7
             AND m.condition_id NOT IN (SELECT condition_id FROM resolutions)""", (args.as_of,))
    rng = random.Random(args.seed)
    db.create_function("simulated_payout", 1, lambda p: float(rng.random() < (
        0.5 if p is None else 1.0 / (1.0 + math.exp(-args.slope * math.log(p / (1.0 - p)))))))
    db.execute("CREATE INDEX temp.first_price_id ON first_price (condition_id)")
    db.execute("UPDATE resolutions SET payout_yes = simulated_payout("
               "(SELECT p FROM first_price f WHERE f.condition_id = resolutions.condition_id))")
    db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('simulated_outcomes', '1')")
    db.commit()
    n = db.execute("SELECT COUNT(*) FROM resolutions").fetchone()[0]
    db.close()
    print(f"{args.destination}: {n} resolutions, every payout simulated")


if __name__ == "__main__":
    main()
