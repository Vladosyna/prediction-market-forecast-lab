"""Analytics services never run concurrently with each other.

Regression cover for the gap a 2026-07-27 OOM kill exposed: each of the six
SERVICE_NAMES batch jobs had its own asyncio.Lock, which stopped a service
overlapping *itself* but did nothing to stop two DIFFERENT services running at
once. Only the spacing of their cron times kept them apart, informally -- and
on a 967MB VPS two heavy jobs at once is enough to get the process killed.

The cron times are now spaced generously (config.yaml's schedule block), but
spacing degrades silently as jobs grow; the shared mutex is what makes
"never overlap" a guarantee instead of a schedule that happens to work.
"""

from __future__ import annotations

import asyncio

import pytest

from lab.collect.runner import _build_analytics_services
from lab.util import load_config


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
    cfg.setdefault("collect", {})["pause_file"] = str(tmp_path / "PAUSE")
    return cfg


def _instrument(monkeypatch, config, durations):
    """Replace every analytics job body with a tracked async sleep, and record
    the concurrency actually observed."""
    from lab import jobs as analytics

    state = {"active": 0, "peak": 0, "order": []}

    def _make(name):
        def _job(_config, *args, **kwargs):
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
            state["order"].append(name)
            # Blocking sleep: these run via asyncio.to_thread in production, so
            # a thread-blocking body is the faithful stand-in.
            import time

            time.sleep(durations.get(name, 0.05))
            state["active"] -= 1
            return {}

        return _job

    for attr, name in [
        ("run_forecast_job", "forecast"), ("run_eval_job", "forecast"),
        ("run_report_job", "forecast"), ("run_publish_job", "publish"),
        ("run_ledger_commitment_job", "ledger"), ("run_shadow_job", "shadow"),
        ("run_map_propose_job", "map_propose"),
        ("run_pmxt_verify_job", "pmxt_verify"),
    ]:
        monkeypatch.setattr(analytics, attr, _make(name))

    # report, forecast and eval no longer call a jobs.* function at all -- they
    # spawn `lab <cmd>` in a child process (runner._run_lab_command_out_of_process,
    # after each took the host down: report 2026-07-28, forecast/eval
    # 2026-10-07 and 10-09; the paper export from 2027-01; learn has had its
    # own systemd unit since 08-05).
    # Patch that path too, or they run real subprocesses here and, worse, drop
    # out of the serialization check entirely -- which is exactly how report
    # silently stopped being covered by this test on 2026-07-28.
    from lab.collect import runner as runner_mod

    async def _fake_out_of_process(*args):
        _make("paper_export" if args[0] == "export" else args[0])(config)

    monkeypatch.setattr(runner_mod, "_run_lab_command_out_of_process", _fake_out_of_process)

    monkeypatch.setattr("lab.schedule_state.record_job_run", lambda *a, **k: None)
    return state


def test_two_different_services_never_overlap(config, monkeypatch):
    """THE regression test. Before the shared mutex, firing two services at
    once let both bodies run simultaneously -- peak concurrency 2, which on
    the production VPS meant two report-sized memory footprints at once."""
    state = _instrument(monkeypatch, config, {"map_propose": 0.15, "shadow": 0.15})
    services = _build_analytics_services(config)

    async def scenario():
        await asyncio.gather(services["shadow"](), services["map_propose"]())

    asyncio.run(scenario())

    assert state["peak"] == 1, (
        f"two analytics services ran concurrently (peak={state['peak']}) -- "
        "the shared mutex is not serializing them"
    )


def test_all_services_fired_at_once_still_serialize(config, monkeypatch):
    """The worst realistic case: a 1st-of-month that is also a Sunday, with
    every cron landing together. All must still run, one at a time."""
    state = _instrument(monkeypatch, config, {})
    services = _build_analytics_services(config)

    async def scenario():
        await asyncio.gather(*(svc() for svc in services.values()))

    asyncio.run(scenario())

    assert state["peak"] == 1, f"peak concurrency {state['peak']}, expected 1"
    # Every service still got its turn -- serializing must not drop work.
    assert set(state["order"]) >= {
        "forecast", "shadow", "map_propose", "pmxt_verify", "paper_export"}


def test_serialization_does_not_deadlock_on_repeat_calls(config, monkeypatch):
    """The mutex is taken inside the per-service lock; calling the same
    service repeatedly must not wedge either lock."""
    _instrument(monkeypatch, config, {})
    services = _build_analytics_services(config)

    async def scenario():
        for _ in range(3):
            await services["shadow"]()

    asyncio.run(asyncio.wait_for(scenario(), timeout=10))


def test_pause_file_still_short_circuits_before_the_mutex(config, monkeypatch, tmp_path):
    """Guardrail 8 unchanged: PAUSE must skip the job outright, not queue it
    behind the mutex."""
    state = _instrument(monkeypatch, config, {})
    (tmp_path / "PAUSE").write_text("", encoding="utf-8")
    services = _build_analytics_services(config)

    asyncio.run(services["shadow"]())
    assert state["order"] == [], "PAUSE did not stop the service from running"


def test_failed_eval_retries_eval_only_once_forecast_succeeded_today(config, monkeypatch):
    """2026-12-04: when eval failed, every hourly catch-up re-ran forecast
    first (1-1.5 h each) and then hit the same eval OOM -- up to 12 kills a
    day. Forecast now runs once per UTC day; a retry runs eval alone."""
    from lab.collect import runner as runner_mod
    from lab.schedule_state import record_job_run as real_record

    calls: list[str] = []
    fail_eval = {"on": True}

    async def _fake(*args):
        calls.append(args[0])
        if args[0] == "eval" and fail_eval["on"]:
            raise RuntimeError("lab eval exited -9")

    monkeypatch.setattr(runner_mod, "_run_lab_command_out_of_process", _fake)
    monkeypatch.setattr("lab.schedule_state.record_job_run", real_record)
    from lab import jobs as analytics
    monkeypatch.setattr(analytics, "run_publish_job", lambda *a, **k: {})
    monkeypatch.setattr(analytics, "run_ledger_commitment_job", lambda *a, **k: {})
    services = _build_analytics_services(config)

    asyncio.run(services["forecast"]())          # forecast ok, eval killed
    asyncio.run(services["forecast"]())          # the catch-up: eval only
    fail_eval["on"] = False
    asyncio.run(services["forecast"]())          # eval finally succeeds
    assert calls == ["forecast", "eval", "eval", "eval"]

    from lab.schedule_state import last_run_age_seconds
    assert last_run_age_seconds(config, "forecast") is not None   # bundle recorded


def test_nightly_alarm_raised_without_a_complete_bundle_and_cleared_after(config):
    """The coverage watchdog lives at the end of the forecast step, so a step
    killed earlier never raised it: 12 days without forecasts and 47 without a
    complete bundle went unalarmed. The orchestrator's hourly check now does."""
    from datetime import timedelta

    from lab.collect.runner import _update_nightly_alarm
    from lab.heartbeat import active_alarms
    from lab.schedule_state import _meta_key
    from lab.store import db
    from lab.util import now_utc

    assert "no complete" in _update_nightly_alarm(config)          # never run
    conn = db.connect(config["storage"]["db_path"])
    db.set_meta(conn, _meta_key("forecast"),
                (now_utc() - timedelta(hours=40)).isoformat(timespec="seconds"))
    conn.commit()
    assert "40h" in _update_nightly_alarm(config)
    assert "nightly" in active_alarms(conn)
    db.set_meta(conn, _meta_key("forecast"),
                (now_utc() - timedelta(hours=3)).isoformat(timespec="seconds"))
    conn.commit()
    assert _update_nightly_alarm(config) is None
    assert "nightly" not in active_alarms(conn)
    conn.close()


def test_ops_alarms_raise_and_clear(config, monkeypatch):
    """2026-12-24: a filling disk, a dead weekly report and a run of skipped
    Kalshi rounds were each found by an audit and not by the monitor."""
    from collections import namedtuple
    from datetime import timedelta

    from apscheduler.events import (EVENT_JOB_MAX_INSTANCES, EVENT_JOB_MISSED,
                                    EVENT_JOB_SUBMITTED)

    from lab.collect import ops_alarms
    from lab.heartbeat import active_alarms
    from lab.schedule_state import record_job_run
    from lab.store import db
    from lab.util import now_utc

    usage = namedtuple("usage", "total used free")
    free = [5]
    monkeypatch.setattr(ops_alarms.shutil, "disk_usage",
                        lambda p: usage(100 * 2**30, 0, free[0] * 2**30))
    tally = ops_alarms.RoundTally()
    now = now_utc()
    for i in range(20):
        # half the liquid firings find the previous round still running
        tally.add("snap", EVENT_JOB_MAX_INSTANCES if i % 2 else EVENT_JOB_SUBMITTED, now)
        tally.add("fine", EVENT_JOB_SUBMITTED, now)
    # a misfire is reported on top of its own submission: one firing, dropped
    for _ in range(15):
        tally.add("late", EVENT_JOB_SUBMITTED, now)
        tally.add("late", EVENT_JOB_MISSED, now)
    assert tally.skipped_shares(now) == {"snap": (10, 20), "fine": (0, 20), "late": (15, 15)}

    active = ops_alarms.update_ops_alarms(config, tally, 192)
    assert set(active) == {"disk", "report", "rounds"}
    assert "snap 10/20" in active["rounds"] and "late 15/15" in active["rounds"]
    assert "fine" not in active["rounds"]
    conn = db.connect(config["storage"]["db_path"])
    assert set(active_alarms(conn)) == {"disk", "report", "rounds"}

    free[0] = 50
    record_job_run(config, "report")
    assert tally.skipped_shares(now + timedelta(hours=7)) == {}      # the window moved on
    assert ops_alarms.update_ops_alarms(config, tally, 192) == {}
    assert active_alarms(conn) == {}
    conn.close()


def test_the_tally_hears_a_real_scheduler():
    """A round longer than its interval must show up as skipped firings."""
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    from lab.collect.ops_alarms import RoundTally

    async def slow_round():
        await asyncio.sleep(0.5)

    async def drive():
        scheduler = AsyncIOScheduler(timezone="UTC")
        tally = RoundTally().listen(scheduler)
        scheduler.add_job(slow_round, "interval", seconds=0.1, max_instances=1)
        scheduler.start()
        await asyncio.sleep(1.2)
        scheduler.shutdown(wait=False)
        return tally.skipped_shares()

    dropped, due = asyncio.run(drive())["test_the_tally_hears_a_real_scheduler.<locals>.slow_round"]
    assert due > dropped > 0
