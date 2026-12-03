from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from purgator.tasks import TASKS, Cancelled, create_task


def run_headless(task_id: str, delete: bool, root: str | None) -> int:
    """Run one task synchronously without a GUI (for system cron / scripts)."""
    kwargs = {"dry_run": not delete}
    if root:
        kwargs["root"] = Path(root).expanduser()
    task = create_task(task_id, **kwargs)
    try:
        result = task.run(lambda pct, msg: None, lambda: False)
    except Cancelled:
        return 1
    for path in result.paths:
        print(path)
    print(result.summary())
    return 0


def run_scheduled_job(job_id: str) -> int:
    """Run one job installed in the crontab, if it is actually due."""
    from purgator.database import Database
    from purgator.jobs import Job, claim_fire, is_due
    from purgator.tasks import create_task_from_db, load_task_types

    store = Database()
    raw = next((j for j in store.load_jobs() if j.get("job_id") == job_id), None)
    if raw is None:
        print(f"Unknown scheduled job {job_id!r}", file=sys.stderr)
        return 1
    job = Job(**raw)
    now = datetime.now()
    # With a raw cron expression cron itself decides when to call us; interval
    # jobs are polled daily and need the date checked here.
    if (
        not job.enabled
        or (job.is_interval and not is_due(job, now))
        or not claim_fire(job, store, now)
    ):
        return 0
    load_task_types(store)
    try:
        task = create_task_from_db(store, job.task_id, dry_run=False)
    except KeyError:
        print(f"Scheduled task {job.task_id!r} no longer exists", file=sys.stderr)
        return 1
    try:
        result = task.run(lambda pct, msg: None, lambda: False)
    except Cancelled:
        return 1
    for path in result.paths:
        print(path)
    print(result.summary())
    store.add_history(
        "Schedule:run", "-", "Successfull", now.strftime("%Y-%m-%d %H:%M:%S")
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="purgator")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--run", choices=sorted(TASKS), help="run a task headless and exit")
    actions.add_argument(
        "--daemon", "--schedule", dest="daemon", action="store_true",
        help="run scheduled tasks in the background without the GUI",
    )
    actions.add_argument("--fire-job", help=argparse.SUPPRESS)
    parser.add_argument("--delete", action="store_true", help="actually delete (default is dry run)")
    parser.add_argument("--root", help="directory to operate on (task-specific)")
    args, qt_args = parser.parse_known_args(argv)

    if args.fire_job:
        return run_scheduled_job(args.fire_job)
    if args.run:
        return run_headless(args.run, args.delete, args.root)
    if args.daemon:
        from purgator.headless import run_daemon

        return run_daemon()

    from PySide6.QtCore import QLoggingCategory
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    # Third-party app icons with heavy masks/filters make QtSvg spam warnings
    QLoggingCategory.setFilterRules("qt.svg.draw.warning=false")
    app = QApplication([sys.argv[0], *qt_args])
    app.setOrganizationName("purgator")
    app.setApplicationName("purgator")
    app.setApplicationDisplayName("Purgator")
    # KDE matches a window to its .desktop file through this name (Wayland
    # app_id) and StartupWMClass (X11), which is what gives the taskbar icon.
    app.setDesktopFileName("purgator")

    # The pages read the colours while they are imported, so the theme has to
    # be in place before the main window is built.
    from purgator.ui import theme

    theme.apply()

    from purgator.ui import MainWindow
    from purgator.ui.assets import app_icon

    font = QFont("Noto Sans")
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)
    app.setStyleSheet("QWidget { font-family: 'Noto Sans', sans-serif; }")

    icon = app_icon()
    app.setWindowIcon(icon)

    window = MainWindow()
    window.setWindowIcon(icon)
    window.show()
    return app.exec()
