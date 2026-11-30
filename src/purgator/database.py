"""SQLite storage for application data (settings, scheduled jobs, history)."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def default_db_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    if base:
        root = Path(base)
    else:
        root = Path.home() / ".local" / "share"
    return root / "purgator" / "purgator.db"


class Database:
    """Application storage backed by SQLite.

    Provides a key/value settings store plus structured tables for scheduled
    jobs and run history.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                position INTEGER NOT NULL,
                job_id TEXT NOT NULL DEFAULT '',
                cron TEXT NOT NULL DEFAULT '',
                task_id TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                start TEXT NOT NULL DEFAULT '',
                every INTEGER NOT NULL DEFAULT 0,
                unit TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        # Databases created before jobs had stable ids need a one-time upgrade.
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(jobs)")}
        if "job_id" not in columns:
            self.conn.execute(
                "ALTER TABLE jobs ADD COLUMN job_id TEXT NOT NULL DEFAULT ''"
            )
        blanks = self.conn.execute(
            "SELECT id FROM jobs WHERE job_id = ''"
        ).fetchall()
        self.conn.executemany(
            "UPDATE jobs SET job_id = ? WHERE id = ?",
            [(uuid.uuid4().hex, row[0]) for row in blanks],
        )
        self.conn.commit()

    def get(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except (TypeError, ValueError):
            return default

    def set(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        self.conn.commit()

    def remove(self, key: str) -> None:
        self.conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        self.conn.commit()

    # -- jobs -----------------------------------------------------------------

    def load_jobs(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT job_id, cron, task_id, enabled, start, every, unit "
            "FROM jobs ORDER BY position, id"
        ).fetchall()
        return [
            {
                "job_id": job_id,
                "cron": cron,
                "task_id": task_id,
                "enabled": bool(enabled),
                "start": start,
                "every": every,
                "unit": unit,
            }
            for job_id, cron, task_id, enabled, start, every, unit in rows
        ]

    def save_jobs(self, jobs: list[dict[str, Any]]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM jobs")
            self.conn.executemany(
                "INSERT INTO jobs(position, job_id, cron, task_id, enabled, start, every, unit) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        index,
                        job.get("job_id") or uuid.uuid4().hex,
                        job.get("cron", ""),
                        job.get("task_id", ""),
                        1 if job.get("enabled", True) else 0,
                        job.get("start", ""),
                        int(job.get("every", 0) or 0),
                        job.get("unit", ""),
                    )
                    for index, job in enumerate(jobs)
                ],
            )

    # -- history --------------------------------------------------------------

    def add_history(self, task: str, action: str, status: str, created_at: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO history(task, action, status, created_at) VALUES (?, ?, ?, ?)",
            (task, action, status, created_at),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def load_history(self, limit: int = 500) -> list[dict[str, str]]:
        rows = self.conn.execute(
            "SELECT task, action, status, created_at FROM history "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {"task": task, "action": action, "status": status, "created_at": created_at}
            for task, action, status, created_at in rows
        ]

    def close(self) -> None:
        self.conn.close()
