"""Scheduled job definitions and the logic shared by the GUI and headless runs.

This module deliberately has no Qt imports so cron and the headless scheduler
can use it without starting a GUI.
"""

from __future__ import annotations

import calendar
import fcntl
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Iterable

from croniter import croniter

from purgator.database import Database
from purgator.tasks import TASKS, load_task_types

SETTINGS_KEY = "scheduler/jobs"


@dataclass
class Job:
    cron: str = ""
    task_id: str = ""
    enabled: bool = True
    start: str = ""
    every: int = 0
    unit: str = ""
    job_id: str = ""

    @property
    def is_interval(self) -> bool:
        return bool(self.start) and self.every > 0 and self.unit in ("day", "month")

    def start_datetime(self) -> datetime:
        return datetime.fromisoformat(self.start)

    def describe(self) -> str:
        """A readable form of the schedule for the table of jobs."""
        if not self.is_interval:
            return self.cron
        start = self.start_datetime()
        unit = self.unit if self.every == 1 else f"{self.unit}s"
        return f"Every {self.every} {unit} at {start:%H:%M}, from {start:%Y-%m-%d}"


def validate_cron(cron: str, task_id: str) -> str | None:
    """Return an error message, or None if the job is valid."""
    if task_id not in TASKS:
        return f"Unknown task {task_id!r}"
    if not croniter.is_valid(cron):
        return f"Invalid cron expression {cron!r}"
    return None


def validate_interval(start: datetime, every: int, unit: str, task_id: str) -> str | None:
    """Return an error message, or None if the interval job is valid."""
    if task_id not in TASKS:
        return f"Unknown task {task_id!r}"
    if every < 1:
        return "The frequency must be at least 1"
    if unit not in ("day", "month"):
        return f"Unknown frequency unit {unit!r}"
    return None


def _add_months(moment: datetime, months: int) -> datetime:
    """Move a moment by whole months, keeping the day where possible."""
    index = moment.month - 1 + months
    year = moment.year + index // 12
    month = index % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def next_time(job: Job, now: datetime) -> datetime:
    """The moment the job should run next, after now."""
    if not job.is_interval:
        return croniter(job.cron, now).get_next(datetime)
    start = job.start_datetime()
    if start > now:
        return start
    if job.unit == "day":
        steps = (now - start).days // job.every
        moment = start + timedelta(days=steps * job.every)
        while moment <= now:
            moment += timedelta(days=job.every)
        return moment
    steps = ((now.year - start.year) * 12 + now.month - start.month) // job.every
    moment = _add_months(start, steps * job.every)
    while moment <= now:
        steps += 1
        moment = _add_months(start, steps * job.every)
    return moment


def is_due(job: Job, now: datetime) -> bool:
    """Whether this moment is an occurrence of the job.

    The headless scheduler polls this; cron decides on its own for raw
    expressions, so the CLI only checks it for interval jobs.
    """
    minute = now.replace(second=0, microsecond=0)
    if not job.is_interval:
        return croniter(job.cron, minute - timedelta(minutes=1)).get_next(datetime) == minute
    start = job.start_datetime()
    if now < start or (now.hour, now.minute) != (start.hour, start.minute):
        return False
    if job.unit == "day":
        return (now.date() - start.date()).days % job.every == 0
    months = (now.year - start.year) * 12 + now.month - start.month
    if months % job.every:
        return False
    return now.day == _add_months(start, months).day


def claim_fire(job: Job, store: Database, now: datetime | None = None) -> bool:
    """Claim a run so the GUI timer, cron and the daemon never double-fire."""
    now = now or datetime.now()
    key = f"scheduler/last_fired/{job.job_id}"
    lock = store.path.with_name(f"{job.job_id}.lock")
    with lock.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        previous_raw = store.get(key, "")
        if previous_raw:
            try:
                previous = datetime.fromisoformat(previous_raw)
            except ValueError:
                previous = None
            if previous is not None:
                # The GUI timer, cron and the daemon may fire seconds apart in
                # the same minute; a later minute is a new, legitimate run.
                previous_minute = previous.replace(second=0, microsecond=0)
                if previous_minute == now.replace(second=0, microsecond=0):
                    return False
        store.set(key, now.isoformat())
    return True


def save_jobs(store: Database, jobs: Iterable[Job]) -> None:
    store.save_jobs([asdict(job) for job in jobs])


def load_jobs(store: Database) -> list[Job]:
    """Load and validate jobs, migrating the old JSON settings blob once."""
    # Jobs can point at tasks defined only in the database.
    load_task_types(store)
    items = store.load_jobs()
    if not items:
        legacy = store.get(SETTINGS_KEY, [])
        if isinstance(legacy, list) and legacy:
            items = legacy
            store.save_jobs([item for item in legacy if isinstance(item, dict)])
            store.remove(SETTINGS_KEY)
    jobs: list[Job] = []
    need_save = False
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            job = Job(**item)
        except TypeError:
            continue
        if job.is_interval:
            try:
                start = job.start_datetime()
            except ValueError:
                continue
            if validate_interval(start, job.every, job.unit, job.task_id):
                continue
        elif validate_cron(job.cron, job.task_id):
            continue
        if not job.job_id:
            job.job_id = uuid.uuid4().hex
            need_save = True
        jobs.append(job)
    if need_save:
        save_jobs(store, jobs)
    return jobs
