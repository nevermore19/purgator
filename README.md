# Purgator

App for purging stale cache files, temp files and project build artifacts.
Qt (PySide6) GUI with background workers and an in-app cron scheduler.

## Setup

    scripts/setup.sh           # Arch / Debian 13+: distro PySide6, native theme
    scripts/setup.sh --pip-qt  # anywhere else: PySide6 from PyPI (Fusion look)

## Run

    .venv/bin/purgator                  # GUI
    .venv/bin/purgator --run user_cache # headless dry run, prints what would be removed
    .venv/bin/purgator --run project_builds --root ~/Development --delete

Tasks: user_cache, stale_files, project_builds. Everything is a dry run unless
"Dry run" is unchecked in the GUI or --delete is passed.

## Build a binary

    scripts/build.sh           # single file: dist/purgator
    scripts/build.sh --onedir  # folder dist/purgator/, starts faster

The binary bundles its own Qt (Fusion look, no native theme) and only runs on
distros with a glibc at least as new as the one it was built on.

Linux executables cannot embed an icon, so the app icon is provided by a
desktop entry. Both `setup.sh` and `build.sh` install one (plus the icon) for
the current user; rerun `scripts/install-desktop.sh [executable]` to point it at
a different binary, or set `PURGATOR_SKIP_DESKTOP=1` when building to skip it.

## Schedule

Tasks added on the Schedule page are stored in the database, shown in the table
and installed into your user crontab (between the `# >>> purgator >>>` markers).
Disabling or removing a task updates the crontab too; everything outside those
markers is left alone. The cron command calls `purgator --fire-job <id>`, which
re-reads the job from the database so the start date, repeat interval and saved
scan root are respected. Enabled jobs run with deletion, like the in-app timer.
A short guard prevents the timer, cron and the headless daemon from running the
same job twice.

Jobs can also run with no GUI at all:

    .venv/bin/purgator --daemon          # or --schedule; stops on Ctrl-C / SIGTERM
    scripts/enable-scheduler.sh          # installs a systemd --user service
    scripts/enable-scheduler.sh --remove

The daemon polls the database, uses a lock so only one instance runs, and keeps
the crontab block in sync. System cron and the daemon are alternatives; running
both is safe but unnecessary.

The Applications page lists the programs that are installed: the desktop entries
of the menu, the flatpaks and the snaps. Every row says when the program was
used for the last time, and the ones that were not used for a long time (or
never) come first. Removing one of the system asks for the root password.

## Layout

    src/purgator/
      tasks/       purge task definitions (PurgeTask subclasses)
      workers.py   QThreadPool-based runner; GUI updates only via signals
      jobs.py      shared job logic (no Qt), used by GUI, cron and daemon
      scheduler.py Qt timer -> TaskRunner, jobs stored in SQLite
      crontab.py   keeps the user's crontab in sync with scheduled jobs
      headless.py  background scheduler without a GUI
      apps.py      the installed applications: desktop entries, flatpak, snap
      host.py      the way to the host when the app itself lives in a sandbox
      usage.py     when every program was used for the last time
      ui/          main window
