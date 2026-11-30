from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from purgator.tasks.base import Cancelled, PurgeTask, TaskResult, human_size
from purgator.tasks.builtin import (
    ProjectBuildsTask,
    StaleFilesTask,
    UserCacheTask,
    make_custom_path_task,
)

if TYPE_CHECKING:
    from purgator.database import Database

BUILTIN_TASKS: dict[str, type[PurgeTask]] = {
    cls.id: cls for cls in (UserCacheTask, StaleFilesTask, ProjectBuildsTask)
}
TASKS: dict[str, type[PurgeTask]] = dict(BUILTIN_TASKS)

CUSTOM_TASK_PREFIX = "custom_"
CUSTOM_TASKS_KEY = "whitelist/custom_tasks"
REMOVED_TASKS_KEY = "whitelist/removed_tasks"


def create_task(task_id: str, **kwargs) -> PurgeTask:
    return TASKS[task_id](**kwargs)


def scan_root_key(task_id: str) -> str:
    return f"tasks/{task_id}/root"


def load_task_types(store: Database) -> None:
    """Populate the task registry from saved settings (for headless runs)."""
    for task_id in [tid for tid in TASKS if tid.startswith(CUSTOM_TASK_PREFIX)]:
        TASKS.pop(task_id, None)
    for task_id in store.get(REMOVED_TASKS_KEY, []):
        if isinstance(task_id, str):
            TASKS.pop(task_id, None)
    items = store.get(CUSTOM_TASKS_KEY, [])
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        task_id, name = item.get("id"), item.get("name")
        if (
            isinstance(task_id, str)
            and task_id.startswith(CUSTOM_TASK_PREFIX)
            and isinstance(name, str)
            and name.strip()
        ):
            TASKS[task_id] = make_custom_path_task(task_id, name)


def create_task_from_db(store: Database, task_id: str, *, dry_run: bool = True) -> PurgeTask:
    """Create a task using the root configured in the GUI."""
    kwargs: dict[str, object] = {"dry_run": dry_run}
    if root := store.get(scan_root_key(task_id)):
        kwargs["root"] = Path(root)
    return create_task(task_id, **kwargs)


__all__ = [
    "BUILTIN_TASKS",
    "TASKS",
    "CUSTOM_TASK_PREFIX",
    "CUSTOM_TASKS_KEY",
    "REMOVED_TASKS_KEY",
    "Cancelled",
    "PurgeTask",
    "TaskResult",
    "create_task",
    "create_task_from_db",
    "human_size",
    "load_task_types",
    "scan_root_key",
]
