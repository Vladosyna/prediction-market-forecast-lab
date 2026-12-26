"""Phase 15 addendum (v2.8): automated weekly `lab export --paper` snapshot,
committed and pushed to the public repo -- closes the gap where the manual
`lab export --paper` CLI flow (Phase 15) was never scheduled or auto-committed
anywhere. Writes docs/paper_exports/YYYY-MM-DD.partNN.jsonl.gz files + a
YYYY-MM-DD.meta.json manifest that lists them, reusing export.py's
write_paper_export_stream / paper_export_manifest. Committed to
the SAME public repo docs/ledger_commitments.jsonl already lives in, for the
same independent-verifiability rationale (see ledger_commitment.py's own
docstring).

Design notes:
- A local _run_git mirrors ledger_commitment.py's and publish.py's own copies
  of the same three-line subprocess wrapper rather than importing either --
  this codebase's own precedent (publish.py already duplicates it rather than
  sharing with ledger_commitment.py) is to keep this trivial, well-understood
  helper local to each caller instead of introducing a shared abstraction.
- Revert-on-failure differs from ledger_commitment.py on purpose:
  ledger_commitment reverts by trimming N appended JSONL lines from one
  ever-growing file; this module instead deletes the whole files it just
  created, since each week's export is its own dated set of files, not an
  append.
- Idempotent per calendar date: if today's manifest already exists,
  the job is a no-op -- the health check's overdue-service catch-up must not
  produce a second, conflicting export for a date already snapshotted.
"""

from __future__ import annotations

import gzip
import io
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

from lab.gitutil import push_with_rebase
from lab.util import PROJECT_ROOT, now_utc

log = logging.getLogger(__name__)


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


# A part is closed at the first row boundary past this many compressed bytes.
# GitHub refuses a file over 100MB and warns over 50MB.
PART_BYTES = 45_000_000


def paper_export_manifest_path(config: dict[str, Any], dt=None) -> Path:
    """docs/paper_exports/YYYY-MM-DD.meta.json for "today" (or dt).

    From 2027-01-03 the dataset is written as YYYY-MM-DD.partNN.jsonl.gz files
    that this manifest lists (PAP 9.55): the single .jsonl.gz was 66.6MB on
    2026-12-20 and heading for GitHub's 100MB limit, which in September had
    blocked every push from the VPS (PAP 9.28). Earlier exports keep the names
    they were published under.
    """
    dt = dt or now_utc()
    out_dir = PROJECT_ROOT / config.get("paper_export", {}).get("dir", "docs/paper_exports")
    return out_dir / f"{dt.date().isoformat()}.meta.json"


class _PartWriter:
    """Text sink for write_paper_export_stream that spreads rows over gzip parts.

    Written as `<part>.tmp`; the caller renames once the manifest exists.
    mtime=0 and a fixed internal filename keep two exports of the same rows
    byte-identical (gzip otherwise stamps the clock into its header).
    """

    def __init__(self, out_dir: Path, stamp: str):
        self._out_dir, self._stamp = out_dir, stamp
        self._text: io.TextIOWrapper | None = None
        self.parts: list[dict[str, Any]] = []

    def write(self, chunk: str) -> None:
        if self._text is None:
            name = f"{self._stamp}.part{len(self.parts) + 1:02d}.jsonl.gz"
            self.parts.append({"file": name, "rows": 0})
            self._raw = open(self._out_dir / f"{name}.tmp", "wb")
            self._text = io.TextIOWrapper(
                gzip.GzipFile(filename=name[:-3], mode="wb", fileobj=self._raw,
                              compresslevel=9, mtime=0),
                encoding="utf-8", newline="\n")
        self._text.write(chunk)
        if chunk == "\n":  # the stream ends every row with its own write("\n")
            self.parts[-1]["rows"] += 1
            if self._raw.tell() >= PART_BYTES:
                self.close()

    def close(self) -> None:
        if self._text is not None:
            self._text.close()  # closes the gzip stream, not the file under it
            self._raw.close()
            self._text = None


def write_paper_export(conn, config: dict[str, Any]) -> dict[str, Any]:
    """Write today's parts + manifest; no-op if today is already exported."""
    from lab.export import paper_export_manifest, write_paper_export_stream

    meta_path = paper_export_manifest_path(config)
    out_dir, stamp = meta_path.parent, meta_path.name.split(".")[0]
    # The manifest is written last, so it alone says a date is complete. The
    # other two names are how exports were published before parts: without them
    # a catch-up run on deploy day would export the same date twice.
    if any(p.exists() for p in (meta_path, out_dir / f"{stamp}.jsonl.gz",
                                out_dir / f"{stamp}.jsonl")):
        return {"written": False, "reason": "already_exists", "path": str(meta_path)}

    out_dir.mkdir(parents=True, exist_ok=True)
    # Leftovers of a run killed before its manifest: nothing refers to them.
    _delete_parts(out_dir, stamp)
    writer = _PartWriter(out_dir, stamp)
    try:
        row_count, rows_sha256 = write_paper_export_stream(conn, writer)
        writer.close()
        # Built before any rename: it hashes src/lab and can raise.
        manifest = paper_export_manifest(conn, row_count, rows_sha256)
        manifest["parts"] = writer.parts
        for part in writer.parts:
            (out_dir / f"{part['file']}.tmp").replace(out_dir / part["file"])
        meta_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    except BaseException:
        writer.close()
        _delete_parts(out_dir, stamp)
        meta_path.unlink(missing_ok=True)
        raise
    return {"written": True, "path": str(meta_path), "row_count": row_count,
            "parts": len(writer.parts), "code_version": manifest["code_version"]}


def _delete_parts(out_dir: Path, stamp: str) -> None:
    for p in out_dir.glob(f"{stamp}.part*.jsonl.gz*"):
        p.unlink()


def _revert_new_files(meta_path: Path) -> None:
    """Undo file creation if the git add/commit step fails -- mirrors
    ledger_commitment._revert_ledger_append's contract (a retry must see this
    date as not-yet-exported, never permanently orphaned)."""
    meta_path.unlink(missing_ok=True)
    _delete_parts(meta_path.parent, meta_path.name.split(".")[0])


def commit_and_push_paper_export(config: dict[str, Any], conn) -> dict[str, Any]:
    """Write (if new) and commit+push today's paper-export snapshot."""
    written = write_paper_export(conn, config)
    meta_path = paper_export_manifest_path(config)
    stamp = meta_path.name.split(".")[0]
    if not written.get("written"):
        # A child killed between the manifest and the commit leaves a complete
        # export that no commit holds: publish it instead of calling it done.
        in_head = f"HEAD:{meta_path.relative_to(PROJECT_ROOT).as_posix()}"
        if not meta_path.exists() or _run_git(
                ["cat-file", "-e", in_head], PROJECT_ROOT).returncode == 0:
            return {"committed": False, **written}
        written["row_count"] = json.loads(meta_path.read_text(encoding="utf-8"))["row_count"]

    paths = [*sorted(meta_path.parent.glob(f"{stamp}.part*.jsonl.gz")), meta_path]
    rel_paths = [str(p.relative_to(PROJECT_ROOT)) for p in paths]

    try:
        add = _run_git(["add", *rel_paths], PROJECT_ROOT)
        if add.returncode != 0:
            _revert_new_files(meta_path)
            return {"error": "git_add_failed", "stderr": add.stderr}

        commit = _run_git(["commit", "-m", f"Paper export snapshot: {stamp}"], PROJECT_ROOT)
        if commit.returncode != 0:
            _revert_new_files(meta_path)
            return {"error": "git_commit_failed", "stderr": commit.stderr}
    except Exception as exc:
        _revert_new_files(meta_path)
        log.exception("paper export git step failed")
        return {"error": "git_step_exception", "detail": str(exc)}

    result: dict[str, Any] = {"committed": True, "path": str(meta_path),
                              "row_count": written["row_count"], "parts": len(paths) - 1}
    if config.get("paper_export", {}).get("push", True):
        try:
            pushed = push_with_rebase(PROJECT_ROOT)
            result["pushed"] = pushed.returncode == 0
            if not result["pushed"]:
                result["push_stderr"] = pushed.stderr
        except Exception as exc:
            result["pushed"] = False
            result["push_error"] = str(exc)
    return result
