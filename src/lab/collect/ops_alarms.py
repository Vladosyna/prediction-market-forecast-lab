"""Hourly operational alarms: disk, the weekly report, skipped collection rounds.

Added 2026-12-24. That day's audit found a disk due to fill within five weeks,
a weekly report that had died on its last run, and Kalshi rounds skipped at
three times their usual rate for four days. All three were visible to anyone
who looked, and none of them reached the heartbeat (see heartbeat.set_alarm).

Only conditions this lab can act on belong here. An active alarm holds the
external monitor in its failed state, and the monitor reports a change of
state, so one that can never clear would hide every later one. The pmxt
service, down since mid-December, is left out for that reason.
"""

from __future__ import annotations

import logging
import shutil
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from apscheduler.events import EVENT_JOB_MAX_INSTANCES, EVENT_JOB_MISSED, EVENT_JOB_SUBMITTED

from lab.util import PROJECT_ROOT, now_utc

log = logging.getLogger(__name__)

DISK_FREE_MIN_SHARE = 0.10
SKIP_WINDOW = timedelta(hours=6)
SKIP_MAX_SHARE = 1 / 3
SKIP_MIN_FIRINGS = 12


class RoundTally:
    """Which scheduled firings ran and which were dropped, per job.

    APScheduler drops a firing in two ways: the previous run is still going
    (MAX_INSTANCES), or the firing was picked up later than its grace time
    (MISSED, which follows a SUBMITTED for the same firing)."""

    EVENTS = EVENT_JOB_SUBMITTED | EVENT_JOB_MAX_INSTANCES | EVENT_JOB_MISSED

    def __init__(self) -> None:
        self._events: deque[tuple[datetime, str, int]] = deque()

    def listen(self, scheduler) -> "RoundTally":
        def on_event(event) -> None:
            job = scheduler.get_job(event.job_id)
            self.add(job.name if job is not None else event.job_id, event.code)

        scheduler.add_listener(on_event, self.EVENTS)
        return self

    def add(self, name: str, code: int, now: datetime | None = None) -> None:
        self._events.append((now or now_utc(), name, code))

    def skipped_shares(self, now: datetime | None = None) -> dict[str, tuple[int, int]]:
        """{job: (firings dropped, firings due)} over the last SKIP_WINDOW."""
        cutoff = (now or now_utc()) - SKIP_WINDOW
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()
        out: dict[str, tuple[int, int]] = {}
        for _, name, code in list(self._events):
            dropped, due = out.get(name, (0, 0))
            out[name] = (dropped + (code != EVENT_JOB_SUBMITTED), due + (code != EVENT_JOB_MISSED))
        return out


def disk_reason(path: Path) -> str | None:
    usage = shutil.disk_usage(path)
    if usage.free >= DISK_FREE_MIN_SHARE * usage.total:
        return None
    return (f"disk {usage.free / 2**30:.1f} GB free of {usage.total / 2**30:.0f} GB "
            f"(alarm under {DISK_FREE_MIN_SHARE:.0%})")


def report_reason(age_seconds: float | None, max_age_hours: float) -> str | None:
    if age_seconds is not None and age_seconds <= max_age_hours * 3600:
        return None
    since = "never" if age_seconds is None else f"{age_seconds / 86400:.0f} days ago"
    return f"weekly report last rendered {since}"


def rounds_reason(shares: dict[str, tuple[int, int]]) -> str | None:
    bad = [f"{name} {dropped}/{due}" for name, (dropped, due) in sorted(shares.items())
           if due >= SKIP_MIN_FIRINGS and dropped > SKIP_MAX_SHARE * due]
    if not bad:
        return None
    hours = SKIP_WINDOW.total_seconds() / 3600
    return f"collection rounds skipped in the last {hours:.0f}h: " + ", ".join(bad)


def update_ops_alarms(config: dict[str, Any], tally: RoundTally,
                      report_max_age_hours: float) -> dict[str, str]:
    """Raise or clear the three alarms; returns the ones now active."""
    from lab.heartbeat import set_alarm
    from lab.schedule_state import last_run_age_seconds
    from lab.store import db

    db_path = Path(config["storage"]["db_path"])
    db_path = db_path if db_path.is_absolute() else PROJECT_ROOT / db_path
    shares = tally.skipped_shares()
    reasons = {
        "disk": disk_reason(db_path.parent),
        "report": report_reason(last_run_age_seconds(config, "report"), report_max_age_hours),
        "rounds": rounds_reason(shares),
    }
    conn = db.connect(config["storage"]["db_path"])
    try:
        for name, reason in reasons.items():
            set_alarm(conn, name, reason)
        conn.commit()
    finally:
        conn.close()
    active = {k: v for k, v in reasons.items() if v}
    log.info("ops alarms checked", extra={"ctx": {
        "active": active,
        "rounds_skipped": {k: f"{d}/{n}" for k, (d, n) in shares.items() if d}}})
    return active
