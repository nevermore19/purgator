"""Keep the user's crontab in sync with the jobs from the Schedule page.

Only the block between the markers below is touched; everything else in the
crontab is left exactly as it was. Each line runs the job through the CLI so
the start date, repeat interval and saved task root are all honoured.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Iterable

from purgator.database import default_db_path

if TYPE_CHECKING:
    from purgator.scheduler import Job

BEGIN = "# >>> purgator >>>"
END = "# <<< purgator <<<"


class CrontabError(RuntimeError):
    """The crontab could not be read or installed."""


def expression(job: Job) -> str:
    """The cron expression that calls a job at the right time of day.

    Interval jobs are checked again by the CLI because cron cannot express an
    arbitrary start date (or the clamping of month ends). Raw cron jobs use
    their expression as-is.
    """
    if not job.is_interval:
        return job.cron
    start = job.start_datetime()
    return f"{start.minute} {start.hour} * * *"


def command(job: Job) -> str:
    """The command cron runs for one job."""
    # A frozen binary is its own entry point
    launcher = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "purgator"]
    parts = [*launcher, "--fire-job", job.job_id]
    prefix = ""
    if xdg := os.environ.get("XDG_DATA_HOME"):
        prefix = f"XDG_DATA_HOME={shlex.quote(xdg)} "
    log = default_db_path().with_name("scheduled.log")
    return f"{prefix}{shlex.join(parts)} >> {shlex.quote(str(log))} 2>&1"


def render(jobs: Iterable[Job]) -> list[str]:
    """Build the managed block, or an empty list when there is nothing to do."""
    entries = [job for job in jobs if job.enabled]
    if not entries:
        return []
    lines = [BEGIN, "# Managed by Purgator - change these in the app."]
    for job in entries:
        lines.append(f"# {job.task_id}: {job.describe()}")
        lines.append(f"{expression(job)} {command(job)}")
    lines.append(END)
    return lines


def _merge(lines: list[str], block: list[str]) -> list[str]:
    """Replace an existing managed block, or append a new one."""
    result: list[str] = []
    index = 0
    replaced = False
    while index < len(lines):
        if lines[index].strip() == BEGIN:
            index += 1
            while index < len(lines) and lines[index].strip() != END:
                index += 1
            if index < len(lines):
                index += 1
            result.extend(block)
            replaced = True
        else:
            result.append(lines[index])
            index += 1
    if block and not replaced:
        while result and not result[-1].strip():
            result.pop()
        result.extend(block)
    return result


class Crontab:
    """Read and write the current user's crontab."""

    def __init__(self, binary: str = "crontab") -> None:
        self.binary = binary

    def read(self) -> str:
        return self._run(["-l"], allow_missing=True)

    def write(self, text: str) -> None:
        self._run(["-"], data=text)

    def sync(self, jobs: Iterable[Job]) -> None:
        current = self.read()
        block = render(jobs)
        lines = _merge(current.splitlines(), block)
        updated = "\n".join(lines) + ("\n" if lines else "")
        if updated == current:
            return
        self.write(updated)

    def _run(self, args: list[str], *, data: str | None = None, allow_missing: bool = False) -> str:
        command_name = shutil.which(self.binary)
        if command_name is None:
            raise CrontabError(
                f"{self.binary!r} was not found in PATH; install cron/cronie first"
            )
        try:
            proc = subprocess.run(
                [command_name, *args],
                input=data,
                text=True,
                capture_output=True,
                check=False,
            )
        except OSError as exc:
            raise CrontabError(f"cannot run {self.binary}: {exc}") from exc
        if proc.returncode == 0:
            return proc.stdout
        message = (proc.stderr or proc.stdout).strip()
        if allow_missing and "no crontab" in message.lower():
            return ""
        raise CrontabError(message or f"{self.binary} {' '.join(args)} failed")
