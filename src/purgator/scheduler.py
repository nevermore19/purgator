"""In-app cron: fires tasks on cron expressions while the app is running."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from purgator.crontab import Crontab, CrontabError
from purgator.database import Database
from purgator.jobs import (
    Job,
    claim_fire,
    load_jobs,
    next_time,
    save_jobs,
    validate_cron,
    validate_interval as check_interval,
)
from purgator.tasks import PurgeTask
from purgator.workers import TaskRunner

# Re-check at least this often so sleep/suspend or clock changes can't make us miss a run
MAX_SLEEP_MS = 60_000


class CronScheduler(QObject):
    """Qt timer wrapper around the shared, headless job logic."""

    jobs_changed = Signal()
    job_fired = Signal(object, bool)  # Job, started (False if task was already running)
    crontab_error = Signal(str)

    validate = staticmethod(validate_cron)
    validate_interval = staticmethod(check_interval)

    def __init__(
        self,
        runner: TaskRunner,
        task_factory: Callable[[str], PurgeTask],
        store: Database | None = None,
        parent: QObject | None = None,
        crontab: Crontab | None = None,
        sync_crontab: bool = True,
    ) -> None:
        super().__init__(parent)
        self.runner = runner
        self.task_factory = task_factory
        self.store = store or Database()
        self.sync_crontab = sync_crontab
        self.crontab = crontab or Crontab()
        self.jobs: list[Job] = []
        self._next: dict[int, datetime] = {}  # id(job) -> next fire time
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)
        self._load()

    def add_job(self, cron: str, task_id: str) -> Job:
        if error := self.validate(cron, task_id):
            raise ValueError(error)
        job = Job(cron.strip(), task_id, job_id=uuid.uuid4().hex)
        self.jobs.append(job)
        self._changed()
        return job

    def add_interval_job(
        self, start: datetime, every: int, unit: str, task_id: str
    ) -> Job:
        """Add a job that starts on a date and repeats every N days or months."""
        if error := self.validate_interval(start, every, unit, task_id):
            raise ValueError(error)
        start = start.replace(second=0, microsecond=0)
        job = Job(
            task_id=task_id,
            start=start.isoformat(timespec="minutes"),
            every=every,
            unit=unit,
            job_id=uuid.uuid4().hex,
        )
        self.jobs.append(job)
        self._changed()
        return job

    def remove_job(self, index: int) -> None:
        job = self.jobs.pop(index)
        self._next.pop(id(job), None)
        self._changed()

    def remove_task_jobs(self, task_id: str) -> None:
        jobs = [job for job in self.jobs if job.task_id != task_id]
        if len(jobs) == len(self.jobs):
            return
        self.jobs = jobs
        self._changed()

    def set_enabled(self, index: int, enabled: bool) -> None:
        self.jobs[index].enabled = enabled
        self._changed()

    def next_run(self, job: Job) -> datetime | None:
        return self._next.get(id(job)) if job.enabled else None

    def _changed(self) -> None:
        self._save()
        self._rearm()
        self._sync_crontab()
        self.jobs_changed.emit()

    def _sync_crontab(self) -> None:
        if not self.sync_crontab:
            return
        try:
            self.crontab.sync(self.jobs)
        except CrontabError as exc:
            self.crontab_error.emit(str(exc))

    def _next_time(self, job: Job, now: datetime) -> datetime:
        return next_time(job, now)

    def _rearm(self) -> None:
        now = datetime.now()
        live = {id(j) for j in self.jobs if j.enabled}
        self._next = {k: v for k, v in self._next.items() if k in live}
        for job in self.jobs:
            if job.enabled and id(job) not in self._next:
                self._next[id(job)] = self._next_time(job, now)
        if not self._next:
            self._timer.stop()
            return
        soonest = min(self._next.values())
        delay_ms = int((soonest - now).total_seconds() * 1000)
        self._timer.start(max(0, min(delay_ms, MAX_SLEEP_MS)))

    def _tick(self) -> None:
        now = datetime.now()
        for job in self.jobs:
            due = self._next.get(id(job))
            if job.enabled and due is not None and due <= now:
                if claim_fire(job, self.store, now):
                    started = self.runner.run(self.task_factory(job.task_id))
                    self.job_fired.emit(job, started)
                self._next[id(job)] = self._next_time(job, now)
        self._rearm()
        self.jobs_changed.emit()

    def _load(self) -> None:
        self.jobs = load_jobs(self.store)
        self._rearm()
        if self.sync_crontab:
            # Restore the managed block if the app was closed when a job changed.
            try:
                self.crontab.sync(self.jobs)
            except CrontabError:
                pass

    def _save(self) -> None:
        save_jobs(self.store, self.jobs)
