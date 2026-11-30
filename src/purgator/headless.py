"""Run scheduled tasks in the background, with no GUI and no system cron."""

from __future__ import annotations

import fcntl
import logging
import os
import signal
import sys
import threading
from datetime import datetime

from purgator.crontab import Crontab, CrontabError
from purgator.database import Database, default_db_path
from purgator.jobs import Job, claim_fire, is_due, load_jobs
from purgator.tasks import create_task_from_db, load_task_types

CHECK_INTERVAL = 30.0  # seconds; short enough to catch a one-minute cron slot


def _logger() -> logging.Logger:
    log = logging.getLogger("purgator.scheduler")
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    formatter = logging.Formatter("[%(asctime)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    log.addHandler(stream)
    try:
        path = default_db_path().with_name("scheduled.log")
        file_handler = logging.FileHandler(path)
        file_handler.setFormatter(formatter)
        log.addHandler(file_handler)
    except OSError:
        pass
    return log


def _execute(job: Job, store: Database, log: logging.Logger, now: datetime, stop: threading.Event) -> None:
    if not claim_fire(job, store, now):
        return
    load_task_types(store)
    try:
        task = create_task_from_db(store, job.task_id, dry_run=False)
    except KeyError:
        log.error("scheduled task %s no longer exists", job.task_id)
        return
    try:
        result = task.run(lambda pct, msg: None, stop.is_set)
    except Exception:
        log.exception("scheduled task %s failed", job.task_id)
        return
    log.info("%s: %s", job.describe(), result.summary())
    store.add_history(
        "Schedule:run", "-", "Successfull", now.strftime("%Y-%m-%d %H:%M:%S")
    )


def _fingerprint(jobs: list[Job]) -> tuple:
    return tuple(
        (j.job_id, j.cron, j.task_id, j.enabled, j.start, j.every, j.unit)
        for j in jobs
    )


def run_daemon(check_interval: float = CHECK_INTERVAL) -> int:
    """Poll the saved jobs and run the ones due; returns an exit code."""
    store = Database()
    lock_path = store.path.with_name("daemon.lock")
    lock = lock_path.open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Purgator scheduler is already running", file=sys.stderr)
        return 1

    log = _logger()
    stop = threading.Event()

    def _stop(signum, frame) -> None:
        stop.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    log.info("Purgator scheduler started (pid %s)", os.getpid())
    last_fingerprint = None
    try:
        while not stop.is_set():
            try:
                jobs = load_jobs(store)
                fingerprint = _fingerprint(jobs)
                if fingerprint != last_fingerprint:
                    try:
                        Crontab().sync(jobs)
                    except CrontabError as exc:
                        log.warning("crontab not updated: %s", exc)
                    last_fingerprint = fingerprint
                now = datetime.now()
                for job in jobs:
                    if job.enabled and is_due(job, now):
                        _execute(job, store, log, now, stop)
            except Exception:
                log.exception("scheduler tick failed")
            stop.wait(check_interval)
    finally:
        log.info("Purgator scheduler stopped")
    return 0
