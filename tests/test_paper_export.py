"""Phase 15 addendum (v2.8): automated weekly `lab export --paper` snapshot,
committed and pushed to the public repo.

Covers: dated path naming, byte-identical reuse of export_paper_jsonl, same-day
idempotency, real git commit creation, revert-on-commit-failure + retry, and
the never-raise job boundary (mirrors tests/test_ledger_commitment.py's
git-orchestration pattern and tests/test_export_paper.py's fixture seeding).
"""

from __future__ import annotations

import gzip
import json
import subprocess
from datetime import datetime, timezone

import pytest

from lab import paper_export as pe
from lab.export import export_paper_jsonl
from lab.store import db
from lab.util import load_config

FIXED_NOW = datetime(2026, 7, 10, 5, 0, 0, tzinfo=timezone.utc)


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
    cfg["paper_export"] = {"enabled": True, "dir": "docs/paper_exports", "push": False}
    return cfg


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "lab.db")
    yield c
    c.close()


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr(pe, "now_utc", lambda: FIXED_NOW)


@pytest.fixture(autouse=True)
def sandbox_project_root(monkeypatch, tmp_path):
    """Never let a test write into the real repo's docs/paper_exports --
    tests that need a real git repo explicitly re-monkeypatch this to their
    own temp repo path afterward."""
    monkeypatch.setattr(pe, "PROJECT_ROOT", tmp_path)


def _seed(conn, n_markets: int = 3):
    for i in range(n_markets):
        cid = f"0x{i}"
        conn.execute(
            """INSERT INTO markets (condition_id, slug, question, category, tier,
                                    active, closed, end_date_iso, venue, event_id)
               VALUES (?, ?, ?, 'politics', 'liquid', 1, 1, '2026-12-31T00:00:00+00:00',
                       'polymarket', ?)""",
            (cid, f"market-{i}", f"Question {i}?", f"evt-{i}"),
        )
        outcome = float(i % 2)
        db.record_resolution(conn, cid, "2026-07-01T00:00:00+00:00", outcome, False, "gamma")
        db.append_forecast(conn, {
            "ts": "2026-06-01T00:00:00+00:00",
            "condition_id": cid,
            "model_id": "m_test",
            "p_yes": 0.7 if outcome else 0.3,
            "p_market_at_ts": 0.5,
            "spread_at_ts": 0.02,
        })
    conn.commit()


def _read_parts(meta_path) -> list[str]:
    """Every line of an export, read the way a consumer would: parts in manifest order."""
    parts = json.loads(meta_path.read_text(encoding="utf-8"))["parts"]
    lines = []
    for part in parts:
        with gzip.open(meta_path.parent / part["file"], "rt", encoding="utf-8") as fh:
            got = fh.read().splitlines()
        assert len(got) == part["rows"]
        lines += got
    return lines


def _verify(path):
    import sys

    from lab.util import PROJECT_ROOT

    return subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "verify_paper_export.py"), str(path)],
        capture_output=True, text=True)


def _init_git_repo(path):
    for args in (
        ["git", "init"],
        ["git", "config", "user.email", "test@test.local"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(args, cwd=path, capture_output=True, text=True, check=True)
    (path / "README.md").write_text("test repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, capture_output=True, text=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, capture_output=True, text=True, check=True)


def _install_failing_precommit_hook(repo):
    hooks_dir = repo / ".git" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook = hooks_dir / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)


# --- paths ------------------------------------------------------------

def test_paper_export_paths_use_today_by_default(config):
    meta_path = pe.paper_export_manifest_path(config)
    assert meta_path.name == "2026-07-10.meta.json"
    assert meta_path.parent.name == "paper_exports"


def test_paper_export_paths_honor_explicit_dt(config):
    dt = datetime(2026, 1, 5, tzinfo=timezone.utc)
    assert pe.paper_export_manifest_path(config, dt=dt).name == "2026-01-05.meta.json"


# --- write_paper_export -------------------------------------------------

def test_write_paper_export_matches_export_paper_jsonl(config, conn):
    _seed(conn)
    result = pe.write_paper_export(conn, config)
    assert result["written"] is True
    assert result["row_count"] == 3

    meta_path = pe.paper_export_manifest_path(config)
    written_lines = _read_parts(meta_path)
    direct_lines = list(export_paper_jsonl(conn))
    assert written_lines == direct_lines
    for line in written_lines:
        json.loads(line)  # valid JSON

    manifest = json.loads(meta_path.read_text(encoding="utf-8"))
    assert manifest["row_count"] == 3
    assert manifest["fields"]


def test_write_paper_export_is_idempotent_same_day(config, conn):
    _seed(conn)
    first = pe.write_paper_export(conn, config)
    assert first["written"] is True

    second = pe.write_paper_export(conn, config)
    assert second == {"written": False, "reason": "already_exists",
                      "path": second["path"]}
    assert second["path"] == str(pe.paper_export_manifest_path(config))


# --- git orchestration -----------------------------------------------------

def test_commit_and_push_creates_real_git_commit(config, conn, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    monkeypatch.setattr(pe, "PROJECT_ROOT", repo)

    _seed(conn)
    result = pe.commit_and_push_paper_export(config, conn)
    assert result["committed"] is True
    assert result["row_count"] == 3

    log = subprocess.run(["git", "log", "--name-only", "-1"], cwd=repo, capture_output=True, text=True)
    assert "docs/paper_exports/2026-07-10.part01.jsonl.gz" in log.stdout
    assert "docs/paper_exports/2026-07-10.meta.json" in log.stdout


def test_commit_and_push_reverts_files_on_commit_failure_then_retry_succeeds(
    config, conn, tmp_path, monkeypatch
):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    _install_failing_precommit_hook(repo)
    monkeypatch.setattr(pe, "PROJECT_ROOT", repo)

    _seed(conn)
    out_dir = pe.paper_export_manifest_path(config).parent

    result = pe.commit_and_push_paper_export(config, conn)
    assert "error" in result
    # Every newly-written file must be gone -- otherwise a retry would think
    # today's date was already exported and skip it, permanently orphaning it.
    assert not list(out_dir.iterdir())

    (repo / ".git" / "hooks" / "pre-commit").unlink()
    retry = pe.commit_and_push_paper_export(config, conn)
    assert retry["committed"] is True

    log_count = subprocess.run(
        ["git", "log", "--oneline"], cwd=repo, capture_output=True, text=True
    )
    # init commit + exactly one paper-export commit
    assert len(log_count.stdout.strip().splitlines()) == 2


# --- job wrapper ------------------------------------------------------

def test_job_skipped_when_disabled(config):
    from lab import jobs

    config["paper_export"]["enabled"] = False
    result = jobs.run_paper_export_job(config)
    assert result == {"skipped": "disabled"}


def test_job_never_raises_when_commit_and_push_raises(config, monkeypatch):
    from lab import jobs

    def boom(_config, _conn):
        raise RuntimeError("boom")

    monkeypatch.setattr("lab.paper_export.commit_and_push_paper_export", boom)
    result = jobs.run_paper_export_job(config)
    assert result == {"error": "paper_export_failed"}


# --- gzip container (2026-09-08, PAP 9.28) ---------------------------------

def test_the_gz_round_trips_to_exactly_export_paper_jsonl(config, conn):
    """The container changed; the dataset did not."""
    _seed(conn)
    pe.write_paper_export(conn, config)
    assert _read_parts(pe.paper_export_manifest_path(config)) == list(export_paper_jsonl(conn))


def test_two_exports_of_the_same_rows_are_byte_identical(config, conn, tmp_path):
    """gzip stamps time.time() and a basename into its header unless told not
    to. §15 exists so a reviewer can re-derive an artifact and get the same
    bytes back; a refactor to a bare gzip.open() would silently end that, and
    this is the test that would notice."""
    _seed(conn)
    pe.write_paper_export(conn, config)
    out_dir = pe.paper_export_manifest_path(config).parent

    def parts():
        return {p.name: p.read_bytes() for p in out_dir.glob("*.jsonl.gz")}

    first = parts()
    assert first
    for p in out_dir.iterdir():
        p.unlink()
    pe.write_paper_export(conn, config)
    assert parts() == first


def test_a_manifest_failure_leaves_no_payload_behind(config, conn, monkeypatch):
    """The manifest is what says a date is complete and lists its parts, so
    parts without one are litter a consumer's glob would still pick up."""
    _seed(conn)

    def boom(*a, **kw):
        raise RuntimeError("code_version failed")

    monkeypatch.setattr("lab.export.paper_export_manifest", boom)
    with pytest.raises(RuntimeError):
        pe.write_paper_export(conn, config)

    assert not list(pe.paper_export_manifest_path(config).parent.iterdir())


@pytest.mark.parametrize("legacy", ["2026-07-10.jsonl", "2026-07-10.jsonl.gz"])
def test_an_export_under_an_older_name_still_counts_as_exported(config, conn, legacy):
    """Deploy-day only: without this a catch-up run would export the same date
    twice, once under each naming."""
    _seed(conn)
    out_dir = pe.paper_export_manifest_path(config).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / legacy).write_bytes(b"{}\n")

    result = pe.commit_and_push_paper_export(config, conn)
    assert result["committed"] is False and result["reason"] == "already_exists"
    assert [p.name for p in out_dir.iterdir()] == [legacy]


# --- parts (PAP 9.55) --------------------------------------------------------

def test_the_dataset_splits_at_row_boundaries_under_one_digest(config, conn, monkeypatch):
    """GitHub refuses files over 100MB. The parts are cut between rows, each is
    readable alone, and together they are the same rows under the same digest."""
    _seed(conn, n_markets=5)
    whole = list(export_paper_jsonl(conn))
    monkeypatch.setattr(pe, "PART_BYTES", 1)  # a new part after every row
    result = pe.write_paper_export(conn, config)
    meta_path = pe.paper_export_manifest_path(config)
    manifest = json.loads(meta_path.read_text(encoding="utf-8"))

    assert result["parts"] == len(manifest["parts"]) == 5
    assert [p["rows"] for p in manifest["parts"]] == [1] * 5
    assert _read_parts(meta_path) == whole
    # Name order is manifest order, so `zcat DATE.part*.jsonl.gz` is the dataset.
    assert sorted(p["file"] for p in manifest["parts"]) == [p["file"] for p in manifest["parts"]]
    r = _verify(meta_path)
    assert r.returncode == 0 and "5 rows in 5 file(s)" in r.stdout, r.stdout + r.stderr


def test_a_part_stays_well_under_the_size_it_is_cut_at(config, tmp_path, monkeypatch):
    """The size is read from the compressed file, which trails what was written
    by the buffers in between. That overshoot has to stay far below the 5MB
    between PART_BYTES and the 50MB the plan promises."""
    import random

    monkeypatch.setattr(pe, "PART_BYTES", 300_000)
    writer = pe._PartWriter(tmp_path, "d")
    rng = random.Random(0)
    for _ in range(8000):
        writer.write("%0200x" % rng.getrandbits(800))
        writer.write("\n")
    writer.close()
    sizes = [(tmp_path / f"{p['file']}.tmp").stat().st_size for p in writer.parts]
    assert len(sizes) >= 3 and sum(p["rows"] for p in writer.parts) == 8000
    assert all(s >= 300_000 for s in sizes[:-1])
    assert max(sizes) < 300_000 + 1_000_000


def test_the_real_part_size_is_under_the_promised_50mb():
    assert pe.PART_BYTES + 1_000_000 < 50_000_000


def test_a_missing_part_fails_verification(config, conn, monkeypatch):
    _seed(conn, n_markets=3)
    monkeypatch.setattr(pe, "PART_BYTES", 1)
    pe.write_paper_export(conn, config)
    meta_path = pe.paper_export_manifest_path(config)
    (meta_path.parent / "2026-07-10.part02.jsonl.gz").unlink()
    assert _verify(meta_path).returncode == 2


def test_leftovers_of_a_killed_run_are_replaced(config, conn):
    """A run killed before its manifest leaves parts nothing refers to."""
    _seed(conn)
    out_dir = pe.paper_export_manifest_path(config).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "2026-07-10.part07.jsonl.gz").write_bytes(b"stale")
    (out_dir / "2026-07-10.part08.jsonl.gz.tmp").write_bytes(b"stale")
    assert pe.write_paper_export(conn, config)["written"] is True
    assert sorted(p.name for p in out_dir.iterdir()) == [
        "2026-07-10.meta.json", "2026-07-10.part01.jsonl.gz"]


def test_an_export_no_commit_holds_is_published_by_the_next_run(
    config, conn, tmp_path, monkeypatch
):
    """The job runs in a child the kernel may kill between the manifest and the
    commit; "already exported" must then not mean "already published"."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    monkeypatch.setattr(pe, "PROJECT_ROOT", repo)
    _seed(conn)
    pe.write_paper_export(conn, config)

    result = pe.commit_and_push_paper_export(config, conn)
    assert result["committed"] is True and result["row_count"] == 3
    again = pe.commit_and_push_paper_export(config, conn)
    assert again["committed"] is False and again["reason"] == "already_exists"


def test_rows_come_out_in_full_canonical_order_within_a_model(config, conn):
    """rows_sha256 is defined over this order; sorting market by market has to
    give exactly what sorting the whole model at once gave, whatever the
    categories are -- a missing one and one that is a prefix of another included."""
    from lab.export import canonical_row, export_paper_rows

    _seed(conn, n_markets=8)
    for i, cat in enumerate(["econ", "economics", None, "z", 'a"b', "éco", "econ", None]):
        conn.execute("UPDATE markets SET category = ? WHERE condition_id = ?", (cat, f"0x{i}"))
        for day in ("03", "02"):
            db.append_forecast(conn, {
                "ts": f"2026-06-{day}T00:00:00+00:00", "condition_id": f"0x{i}",
                "model_id": "m_test", "p_yes": 0.4, "p_market_at_ts": 0.5})
    rows = list(export_paper_rows(conn))
    assert len(rows) == 24
    assert rows == sorted(rows, key=canonical_row)


def test_the_cli_publishes_and_fails_loudly(monkeypatch):
    """The scheduler runs `lab export --paper --publish` in a child and records
    success only on exit 0."""
    from typer.testing import CliRunner

    from lab import cli, jobs

    monkeypatch.setattr(jobs, "run_paper_export_job", lambda config: {"committed": True})
    assert CliRunner().invoke(cli.app, ["export", "--paper", "--publish"]).exit_code == 0
    monkeypatch.setattr(jobs, "run_paper_export_job", lambda config: {"error": "x"})
    assert CliRunner().invoke(cli.app, ["export", "--paper", "--publish"]).exit_code == 1
    assert CliRunner().invoke(cli.app, ["export", "--publish"]).exit_code == 2


# --- content digest + validation script (2026-09-08) -----------------------

def test_the_manifest_carries_a_content_digest(config, conn):
    """Until this existed a published export was checkable only by counting
    its lines, and Phase 15's own acceptance criterion ("round-trips through a
    validation script") had no script."""
    import hashlib

    from lab.export import canonical_row, export_paper_rows

    _seed(conn)
    pe.write_paper_export(conn, config)
    meta_path = pe.paper_export_manifest_path(config)
    manifest = json.loads(meta_path.read_text(encoding="utf-8"))

    expected = hashlib.sha256(
        "\n".join(canonical_row(r) for r in export_paper_rows(conn)).encode("utf-8")
    ).hexdigest()
    assert manifest["rows_sha256"] == expected


def test_the_export_row_order_is_deterministic(config, conn):
    """The digest is only meaningful if two dumps of the same data agree, and
    `resolved_forecast_rows` has no ORDER BY -- so the ordering has to be
    imposed here."""
    from lab.export import export_paper_rows

    _seed(conn)
    first = list(export_paper_rows(conn))
    assert first == list(export_paper_rows(conn))
    assert first == sorted(first, key=lambda r: __import__("json").dumps(
        r, sort_keys=True, separators=(",", ":"))) or len({r["model_id"] for r in first}) > 1


def test_the_shared_eval_query_was_not_given_an_order_by(config, conn):
    """The sort belongs to the export alone. `run_eval` clusters with
    np.argsort(resolved_ts) -- quicksort, unstable -- so ties break on input
    order; an ORDER BY on the shared query would move the pre-registered
    anytime-valid confidence sequence with no change in data."""
    import inspect

    from lab.eval import run as eval_run

    src = inspect.getsource(eval_run.resolved_forecast_rows)
    assert "ORDER BY" not in src.upper(), (
        "resolved_forecast_rows must stay unordered -- see export_paper_rows"
    )


def test_the_validation_script_verifies_a_real_export(config, conn):
    _seed(conn)
    pe.write_paper_export(conn, config)
    r = _verify(pe.paper_export_manifest_path(config))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "rows_sha256 verified" in r.stdout


def test_the_validation_script_still_reads_a_single_file_export(config, conn):
    """Everything published before 2027-01-03: one file, its manifest beside it."""
    _seed(conn)
    pe.write_paper_export(conn, config)
    meta_path = pe.paper_export_manifest_path(config)
    single = meta_path.parent / "2026-12-20.jsonl.gz"
    (meta_path.parent / "2026-07-10.part01.jsonl.gz").rename(single)
    manifest = json.loads(meta_path.read_text(encoding="utf-8"))
    del manifest["parts"]
    single_meta = meta_path.parent / "2026-12-20.jsonl.gz.meta.json"
    single_meta.write_text(json.dumps(manifest), encoding="utf-8")
    for named in (single, single_meta):
        r = _verify(named)
        assert r.returncode == 0 and "rows_sha256 verified" in r.stdout, r.stdout + r.stderr


def test_the_validation_script_catches_a_tampered_row(config, conn):
    _seed(conn)
    pe.write_paper_export(conn, config)
    meta_path = pe.paper_export_manifest_path(config)
    part = meta_path.parent / "2026-07-10.part01.jsonl.gz"

    lines = _read_parts(meta_path)
    row = json.loads(lines[0])
    row["p_yes"] = 0.999999
    lines[0] = json.dumps(row, ensure_ascii=False)
    with gzip.open(part, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    r = _verify(meta_path)
    assert r.returncode == 1 and "rows_sha256" in r.stderr


def test_the_validation_script_refuses_to_pass_a_manifest_with_no_digest(config, conn):
    """The pre-2026-09-08 exports have no digest. A verifier that silently
    passed on a missing one would be worse than no verifier."""
    _seed(conn)
    pe.write_paper_export(conn, config)
    meta_path = pe.paper_export_manifest_path(config)
    manifest = json.loads(meta_path.read_text(encoding="utf-8"))
    del manifest["rows_sha256"]
    meta_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    r = _verify(meta_path)
    assert r.returncode == 0 and "SKIP" in r.stdout, "must say so out loud, not pass quietly"
