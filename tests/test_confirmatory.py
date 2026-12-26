"""The confirmatory analysis of PAP 9.52-9.55 (eval/confirmatory.py) and its
independent recomputation (scripts/independent_check.py).

The interval's scale error survived a year of tests because the simulated
differences there had a standard deviation of 0.17 where the real ones have
0.012, and because they checked coverage only, which a too-wide interval always
passes. So: realistic spread, planted effects, and a second program that shares
no code with the first.
"""

from __future__ import annotations

import json
import math
import random
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from lab.eval import confirmatory as cf
from lab.eval.anytime import _optimal_rho, confidence_sequence
from lab.eval.run import CONFIRMATORY_AS_OF
from lab.store import db
from lab.util import PROJECT_ROOT, load_config

SCRIPT = PROJECT_ROOT / "scripts" / "independent_check.py"


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


# --- the interval at the size the data have ----------------------------------

def _paired_differences(rng, n: int, true_slope: float):
    """Paired Brier differences of a mild recalibration (slope 0.9, the size of
    the production curves) when prices really have calibration slope `true_slope`."""
    p = rng.uniform(0.06, 0.94, n)
    logit = np.log(p / (1 - p))
    model = _sigmoid(0.9 * logit)
    y = (rng.random(n) < _sigmoid(true_slope * logit)).astype(float)
    design_sd = 2 * np.abs(p - model) * np.sqrt(p * (1 - p))
    return (p - y) ** 2 - (model - y) ** 2, float(np.mean(design_sd ** 2))


def test_the_old_interval_misses_a_real_effect_and_the_new_one_finds_it():
    """1,400 clusters, differences with sd ~0.012, prices with slope 0.7: skill
    is there, a tenth of the spread. The interval as coded cannot see it."""
    rng = np.random.default_rng(7)
    found_new = found_old = 0
    spreads = []
    for _ in range(200):
        diffs, s2 = _paired_differences(rng, 1400, true_slope=0.7)
        spreads.append(diffs.std())
        rho = s2 * _optimal_rho(0.05, len(diffs))
        found_new += cf.interval(diffs, rho, 0.05)[0] > 0
        found_old += confidence_sequence(diffs[-1:]).lo > 0 or \
            cf.interval(diffs, _optimal_rho(0.05, len(diffs)), 0.05)[0] > 0
    assert 0.009 < np.mean(spreads) < 0.016, "the premise: the spread the real cells have"
    assert found_old == 0
    assert found_new >= 180


def test_the_new_interval_holds_its_level_at_every_look():
    """Truth equal to the price: the mean of the differences is known exactly, and
    the fixed-rho sequence may miss it at any look from 200 on in at most 5% of runs."""
    rng = np.random.default_rng(11)
    runs, missed = 400, 0
    for _ in range(runs):
        p = rng.uniform(0.06, 0.94, 1400)
        logit = np.log(p / (1 - p))
        model = _sigmoid(0.9 * logit)
        y = (rng.random(1400) < p).astype(float)
        noise = (p - y) ** 2 - (model - y) ** 2 + (p - model) ** 2    # mean zero
        s2 = float(np.mean(4 * (p - model) ** 2 * p * (1 - p)))
        rho = s2 * _optimal_rho(0.05, 1400)
        t = np.arange(1, 1401)
        mean = np.cumsum(noise) / t
        v = np.cumsum(noise ** 2) - t * mean ** 2
        width = np.sqrt((v + rho) * np.log((v + rho) / (0.05 ** 2 * rho))) / t
        missed += bool((np.abs(mean) > width)[199:].any())
    assert missed / runs <= 0.05


def test_the_interval_as_coded_is_what_the_nightly_evaluation_computes():
    diffs = np.random.default_rng(3).normal(0.001, 0.012, 500)
    nightly = confidence_sequence(diffs)
    assert cf.interval(diffs, _optimal_rho(0.05, 500), 0.05) == pytest.approx(
        [nightly.lo, nightly.hi])


# --- a small ledger with every kind of row the rules name ----------------------

@pytest.fixture(scope="module")
def config():
    return load_config()


def _iso(t):
    return t.isoformat(timespec="seconds")


def _ledger(path, true_slope: float = 0.2, simulated: bool = True):
    conn = db.connect(path)
    rng = random.Random(5)
    start = datetime(2026, 6, 25, 2, tzinfo=timezone.utc)      # before the window opens
    cut = datetime(2027, 1, 24, tzinfo=timezone.utc)           # seven days before as-of
    k = 0
    for venue in ("polymarket", "kalshi"):
        for category in ("economics", "weather", "politics", "sports"):
            for i in range(520 if category in ("economics", "weather") else 120):
                k += 1
                cid = f"{venue}:{k}"
                price = rng.uniform(0.06, 0.94)
                made = start + timedelta(days=rng.randrange(200))   # some after the freeze
                end = made + timedelta(days=rng.choice([1, 5, 20, 45, 45, 80, 120]))
                if i % 40 < 4:
                    end = cut                 # exactly on the boundary, horizon frozen or not
                conn.execute(
                    """INSERT INTO markets (condition_id, slug, question, category, tier, active,
                                            closed, end_date_iso, venue, event_id, neg_risk)
                       VALUES (?, 's', 'q', ?, 'tail', 0, 1, ?, ?, ?, ?)""",
                    (cid, category, None if i % 57 == 1 else _iso(end).replace("+00:00", "Z"),
                     venue, f"{venue}-e{k // 3}" if i % 4 == 0 else None, i % 2))
                logit = math.log(price / (1 - price))
                for day in range(rng.randrange(1, 4)):
                    ts = made + timedelta(days=day)
                    p = min(max(price + rng.uniform(-0.02, 0.02), 0.051), 0.949)
                    lg = math.log(p / (1 - p))
                    models = {"m0_market": p, "m1_debiased": _sigmoid(0.6 * lg)}
                    if venue == "kalshi":
                        models["m1_hier@kalshi"] = _sigmoid(0.02 + 0.55 * lg)
                    for model, p_yes in models.items():
                        db.append_forecast(conn, {
                            "ts": _iso(ts), "condition_id": cid, "model_id": model,
                            "p_yes": float(p_yes), "p_market_at_ts": p,
                            "spread_at_ts": rng.choice([0.0, 0.01, 0.02]) if i % 9 else None,
                            "days_to_resolution_at_ts":
                                (end - ts).total_seconds() / 86400 if i % 2 else None})
                if i % 11 == 3:
                    continue                                   # never resolved
                late = i % 23 == 5
                resolved = datetime(2027, 2, 2, tzinfo=timezone.utc) if late else \
                    end + timedelta(hours=rng.randrange(1, 60))
                db.record_resolution(
                    conn, cid, _iso(resolved), float(rng.random() < _sigmoid(true_slope * logit)),
                    i % 29 == 7, "test", _iso(resolved - timedelta(hours=1)) if i % 3 else None)
    if simulated:
        db.set_meta(conn, cf.SIMULATED_META_KEY, "1")
    conn.commit()
    return conn


@pytest.fixture(scope="module")
def ledger(tmp_path_factory, config):
    path = tmp_path_factory.mktemp("confirm") / "lab.db"
    conn = _ledger(path)
    constants = cf.design_constants(conn, config, CONFIRMATORY_AS_OF)
    result = cf.run_confirmatory(conn, config, CONFIRMATORY_AS_OF, constants)
    yield {"conn": conn, "dir": path.parent, "constants": constants, "result": result}
    conn.close()


@pytest.fixture(scope="module")
def files(ledger):
    """What the independent program is given: the export, the constants, the results."""
    from lab.export import paper_export_manifest, write_paper_export_stream

    d = ledger["dir"]
    with open(d / "export.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        n, digest = write_paper_export_stream(ledger["conn"], fh)
    (d / "export.jsonl.meta.json").write_text(
        json.dumps(paper_export_manifest(ledger["conn"], n, digest)), encoding="utf-8")
    (d / "constants.json").write_text(
        json.dumps({"as_of": CONFIRMATORY_AS_OF, "cells": ledger["constants"]}), encoding="utf-8")
    (d / "lab.json").write_text(json.dumps(ledger["result"]), encoding="utf-8")
    return d


def _independent(d, compare="lab.json", constants="constants.json", export="export.jsonl"):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(d / export), "--constants", str(d / constants),
         "--as-of", CONFIRMATORY_AS_OF, "--compare", str(d / compare)],
        capture_output=True, text=True)


# --- the two programs agree, and disagreement is noticed -------------------------

def test_an_independent_program_reproduces_every_deciding_number(files, ledger):
    r = _independent(files)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK: 7 cells and 4 slopes agree" in r.stdout
    # The comparison has something to compare: a decision that went each way.
    result = ledger["result"]
    assert result["H1"]["supported"] and result["H2"]["supported_by"]
    assert not result["H1"]["supported_as_coded"]


def test_it_reads_an_export_split_into_parts(files):
    """From January 2027 the export is several .gz files behind one manifest (9.55)."""
    import gzip

    lines = (files / "export.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    parts = []
    for i, chunk in enumerate((lines[:1000], lines[1000:]), 1):
        name = f"split.part{i:02d}.jsonl.gz"
        with gzip.open(files / name, "wt", encoding="utf-8", newline="\n") as fh:
            fh.writelines(chunk)
        parts.append({"file": name, "rows": len(chunk)})
    (files / "split.meta.json").write_text(json.dumps({"parts": parts}), encoding="utf-8")
    r = _independent(files, export="split.meta.json")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("damage, named", [
    # The error of 9.52 itself: rho as the code had it, n / m.
    (lambda r: r["H1"]["result"].update(skill_cs=r["H1"]["result"]["skill_cs_as_coded"]),
     "hs:ge30d skill_cs"),
    (lambda r: r["slopes"]["kalshi"]["stated"].update(slope=r["slopes"]["kalshi"]["stated"]["slope"]
                                                      + 1e-5), "slope kalshi stated slope"),
    (lambda r: r["H1"]["result"].update(n_clusters=r["H1"]["result"]["n_clusters"] - 1),
     "n_clusters"),
    (lambda r: r["H2"].update(supported_by=[]), "which cells support H2"),
    (lambda r: r["H2"]["cells"].popitem(), "which cells exist"),
])
def test_the_comparison_names_what_differs(files, ledger, damage, named):
    damaged = json.loads(json.dumps(ledger["result"]))
    damage(damaged)
    (files / "damaged.json").write_text(json.dumps(damaged), encoding="utf-8")
    r = _independent(files, "damaged.json")
    assert r.returncode == 1 and named in r.stdout


def test_a_wrong_scale_in_the_constants_file_is_noticed(files, ledger, config):
    """The defect of 9.52 inside the constants themselves: both programs would then
    use the same wrong rho and agree on the interval, so the scale is checked too."""
    wrong = {k: {**c, "rho": c["rho"] / c["s2"]} for k, c in ledger["constants"].items()}
    (files / "wrong.json").write_text(json.dumps({"cells": wrong}), encoding="utf-8")
    result = cf.run_confirmatory(ledger["conn"], config, CONFIRMATORY_AS_OF, wrong, checks=())
    (files / "wrong_lab.json").write_text(json.dumps(result), encoding="utf-8")
    r = _independent(files, "wrong_lab.json", "wrong.json")
    assert r.returncode == 1 and "scale of the interval" in r.stdout
    assert "skill_cs" not in r.stdout


def test_the_independent_program_imports_nothing_from_the_lab():
    source = SCRIPT.read_text(encoding="utf-8")
    assert "import lab" not in source and "from lab" not in source


# --- rules -----------------------------------------------------------------------

def test_the_constants_do_not_read_outcomes(ledger, config, tmp_path):
    """Same constants with the resolutions table gone."""
    import sqlite3

    copy = tmp_path / "copy.db"
    target = sqlite3.connect(copy)
    ledger["conn"].backup(target)
    target.execute("DROP TABLE resolutions")
    target.commit()
    target.row_factory = sqlite3.Row
    assert cf.design_constants(target, config, CONFIRMATORY_AS_OF) == ledger["constants"]
    target.close()


def test_h2_is_tested_at_a_sixth_and_h1_is_not(ledger):
    constants = ledger["constants"]
    assert len(cf.H2_CELLS) == 6
    for c in cf.H2_CELLS:
        assert constants[cf.cell_key(*c)]["alpha"] == pytest.approx(0.05 / 6)
    assert constants[cf.cell_key(*cf.H1_CELL)]["alpha"] == 0.05
    # 9.54: the correction widens the interval by a factor of 1.19.
    def width(alpha):
        s2, n = 0.012 ** 2, 1000
        return cf._normal_mixture_radius(n * s2, n, alpha, s2 * _optimal_rho(alpha, n))
    assert width(0.05 / 6) / width(0.05) == pytest.approx(1.19, abs=0.005)


def test_the_long_horizon_cell_is_both_buckets_together(ledger):
    m = ledger["result"]["matrix"]
    rows = [m[f"m1_debiased|polymarket|hs:{b}"]["n_rows"] for b in ("30to90d", "gt90d", "ge30d")]
    assert rows[0] and rows[1] and rows[0] + rows[1] == rows[2]


def test_support_needs_every_leg(ledger):
    good = {"n_clusters": 200, "skill_cs": [0.1, 0.2], "skill_pw_ci": [0.1, 0.2],
            "net_growth_cs": [0.1, 0.2]}
    assert cf.supported(good, net_leg=True)
    for broken in ({"n_clusters": 199}, {"skill_cs": [-0.1, 0.2]}, {"skill_pw_ci": None},
                   {"net_growth_cs": None}):
        assert not cf.supported({**good, **broken}, net_leg=True)
    assert cf.supported({**good, "net_growth_cs": None}, net_leg=False)


def test_real_outcomes_are_refused_before_the_instant(tmp_path, config, monkeypatch):
    conn = db.connect(tmp_path / "real.db")
    monkeypatch.setattr(cf, "now_utc_iso", lambda: "2027-01-30T23:59:59+00:00")
    with pytest.raises(RuntimeError, match="blind"):
        cf.run_confirmatory(conn, config, CONFIRMATORY_AS_OF, {})
    monkeypatch.setattr(cf, "now_utc_iso", lambda: "2027-01-31T06:00:00+00:00")
    with pytest.raises(RuntimeError, match="9.40"):
        cf.run_confirmatory(conn, config, "2027-01-30T00:00:00+00:00", {})
    cf.run_confirmatory(conn, config, CONFIRMATORY_AS_OF, {})
    conn.close()


def test_the_independent_program_refuses_real_outcomes_too(files, ledger):
    if datetime.now(timezone.utc) >= datetime(2027, 1, 31, tzinfo=timezone.utc):
        pytest.skip("the instant has passed")
    (files / "real.json").write_text(json.dumps({**ledger["result"], "simulated": False}),
                                     encoding="utf-8")
    r = _independent(files, "real.json")
    assert r.returncode == 2 and "refused" in r.stderr


def test_the_checks_of_9_55_keep_the_rows_they_promise(ledger, monkeypatch):
    """Hash public before the venue resolved; stated horizon frozen in the row."""
    from lab.eval import run

    day = datetime(2026, 9, 2, 3, tzinfo=timezone.utc)
    monkeypatch.setattr(run, "_commitment_times", lambda: {"2026-09-01": day})
    at = lambda h: _iso(day + timedelta(hours=h))
    rows = [{"forecast_ts": "2026-09-01T02:00:00+00:00", "venue_resolved_ts": venue,
             "resolved_ts": lab} for venue, lab in (
        (at(1), at(5)), (at(-1), at(5)), (None, at(5)), (None, at(-1)), (at(0), at(5)))]
    rows.append({**rows[0], "forecast_ts": "2026-08-31T02:00:00+00:00"})    # no commitment
    keep = run.ROBUSTNESS_CHECKS["committed_before_resolution"]["filter"](rows)
    assert keep == [rows[0], rows[2]]

    frozen = run.ROBUSTNESS_CHECKS["frozen_horizon"]["filter"]
    assert frozen([{"days_to_resolution_at_ts": 0.0}, {"days_to_resolution_at_ts": None}]) == [
        {"days_to_resolution_at_ts": 0.0}]
    # Both re-run the whole matrix, as the addendum says, not only the deciding cells.
    result = ledger["result"]
    assert set(result["robustness"]["frozen_horizon"]) == set(result["matrix"])


def test_of_two_commitments_for_a_date_the_verifying_one_counts():
    """PAP 9.56. Which record verifies is read from the incident log's table, whose
    rows name each record by its id range, not assumed from the order."""
    import re

    from lab.eval.run import _commitment_times

    log = (PROJECT_ROOT / "docs" / "ledger_commitment_incidents.md").read_text(encoding="utf-8")
    verifies = {(day, int(first), int(last)): answer.strip("*") == "yes"
                for day, first, last, answer in re.findall(
                    r"^\| (\S+) \| (\d+)\.\.(\d+) \| \d+ \| (\S+) \|$", log, re.M)}
    assert len(verifies) == 6 and sum(verifies.values()) == 3
    ledger = [json.loads(line) for line in (PROJECT_ROOT / "docs" / "ledger_commitments.jsonl")
              .read_text(encoding="utf-8").splitlines() if line.strip()]
    records: dict[str, list[dict]] = {}
    for r in ledger:
        records.setdefault(r["date"], []).append(r)
    twice = {day: rs for day, rs in records.items() if len(rs) > 1}
    assert set(twice) == {day for day, _, _ in verifies}
    for day, rs in twice.items():
        good, = [r for r in rs if verifies[day, r["first_id"], r["last_id"]]]
        assert _commitment_times()[day] == datetime.fromisoformat(good["committed_ts"])


def test_nothing_that_runs_on_a_schedule_uses_it():
    """The user's rule until 2027-01-31: not in the nightly evaluation, the weekly
    report or the dashboard. By hand only."""
    users = [p.relative_to(PROJECT_ROOT).as_posix()
             for p in (PROJECT_ROOT / "src" / "lab").rglob("*.py")
             if "eval.confirmatory" in p.read_text(encoding="utf-8")]
    assert users == ["src/lab/cli.py"]
    for scheduler in ("jobs.py", "collect/runner.py"):
        source = (PROJECT_ROOT / "src" / "lab" / scheduler).read_text(encoding="utf-8")
        assert '"confirm"' not in source and "confirm-constants" not in source


def test_the_rehearsal_copy_holds_no_real_outcome(ledger, tmp_path):
    """Every payout is redrawn, derived results are gone, and the copy says so."""
    source = tmp_path / "source.db"
    conn = _ledger(source, simulated=False)
    conn.execute("UPDATE resolutions SET payout_yes = 1.0")
    conn.execute("INSERT INTO eval_runs (ts, model_id, window_label, n, skill) "
                 "VALUES ('t', 'm', 'w', 1, 0.5)")
    conn.commit()
    unresolved = conn.execute(
        "SELECT COUNT(*) FROM markets WHERE condition_id NOT IN "
        "(SELECT condition_id FROM resolutions)").fetchone()[0]
    conn.close()
    copy = tmp_path / "rehearsal.db"
    r = subprocess.run([sys.executable, str(PROJECT_ROOT / "scripts" / "make_rehearsal_db.py"),
                        str(source), str(copy)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    conn = db.connect(copy)
    assert cf.is_simulated(conn)
    assert 0.3 < conn.execute("SELECT AVG(payout_yes) FROM resolutions").fetchone()[0] < 0.7
    assert conn.execute("SELECT COUNT(*) FROM eval_runs").fetchone()[0] == 0
    left = conn.execute("SELECT COUNT(*) FROM markets WHERE condition_id NOT IN "
                        "(SELECT condition_id FROM resolutions)").fetchone()[0]
    assert left < unresolved
    conn.close()


def test_the_commands_run_once_and_print_no_result(ledger, tmp_path, monkeypatch):
    import hashlib
    import re
    import sqlite3

    from typer.testing import CliRunner

    import lab.cli
    import lab.util

    copy = tmp_path / "copy.db"
    target = sqlite3.connect(copy)
    ledger["conn"].backup(target)
    target.close()
    digest = hashlib.sha256(copy.read_bytes()).hexdigest()
    config = load_config()
    config["storage"]["db_path"] = str(copy)
    monkeypatch.setattr(lab.cli, "load_config", lambda: config)
    fixed, results = tmp_path / "constants.json", tmp_path / "results.json"

    def call(*args):
        return CliRunner().invoke(lab.cli.app, [*args])

    monkeypatch.setattr(lab.util, "now_utc_iso", lambda: "2026-12-31T23:59:59+00:00")
    assert call("confirm-constants", "--out", str(fixed)).exit_code == 1    # window still open
    assert not fixed.exists()
    monkeypatch.setattr(lab.util, "now_utc_iso", lambda: "2027-01-01T00:00:00+00:00")
    assert call("confirm-constants", "--out", str(fixed)).exit_code == 0
    written = json.loads(fixed.read_text(encoding="utf-8"))
    assert written["cells"] == ledger["constants"]
    assert written["database"] == {"sha256": digest, "bytes": copy.stat().st_size}
    assert call("confirm-constants", "--out", str(fixed)).exit_code == 1    # once

    r = call("confirm", "--as-of", CONFIRMATORY_AS_OF, "--constants", str(fixed),
             "--out", str(results))
    assert r.exit_code == 0, r.output
    line = r.output.strip().splitlines()[-1]
    assert re.fullmatch(r"confirm: \d+ cells, \d+ checks -> .+ in \d+ s", line), line
    written = json.loads(results.read_text(encoding="utf-8"))
    assert written["H1"] == ledger["result"]["H1"] and written["database"]["sha256"] == digest
    # Running on a copy does not change it: the hash still names the file that is kept.
    assert hashlib.sha256(copy.read_bytes()).hexdigest() == digest

    # A database that something is writing to is refused by both commands.
    other = sqlite3.connect(copy)
    other.execute("INSERT INTO meta (key, value) VALUES ('x', 'y')")
    other.commit()
    fixed.rename(tmp_path / "first.json")
    results.unlink()
    assert call("confirm-constants", "--out", str(fixed)).exit_code == 1
    assert call("confirm", "--as-of", CONFIRMATORY_AS_OF, "--constants",
                str(tmp_path / "first.json"), "--out", str(results)).exit_code == 1
    assert not fixed.exists() and not results.exists()
    other.close()
