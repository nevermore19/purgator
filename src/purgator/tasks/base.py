from __future__ import annotations

import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

# report(percent, message); percent is -1 when progress is indeterminate
Reporter = Callable[[int, str], None]
CancelCheck = Callable[[], bool]

APP_NAME = "purgator"


def _xdg_dir(env: str, fallback: Path) -> Path:
    value = os.environ.get(env)
    return Path(value) if value else fallback


@lru_cache(maxsize=1)
def purgator_paths() -> tuple[Path, ...]:
    """Paths belonging to this app, which cleanup must never touch."""
    home = Path.home()
    package = Path(__file__).resolve().parent.parent
    source_parent = package.parent
    app_root = source_parent.parent if source_parent.name == "src" else package
    data = _xdg_dir("XDG_DATA_HOME", home / ".local" / "share")

    executable = Path(sys.executable)
    paths = [
        app_root,
        executable,
        data / APP_NAME,
        data / "applications" / f"{APP_NAME}.desktop",
        _xdg_dir("XDG_CACHE_HOME", home / ".cache") / APP_NAME,
        _xdg_dir("XDG_CONFIG_HOME", home / ".config") / APP_NAME,
    ]
    icons = data / "icons" / "hicolor"
    paths.append(icons / "scalable" / "apps" / f"{APP_NAME}.svg")
    for edge in (16, 24, 32, 48, 64, 128, 256, 512):
        paths.append(icons / f"{edge}x{edge}" / "apps" / f"{APP_NAME}.png")
    for prefix in {sys.prefix, sys.exec_prefix, os.environ.get("VIRTUAL_ENV", "")}:
        if not prefix:
            continue
        prefix_path = Path(prefix)
        if prefix_path != Path(getattr(sys, "base_prefix", sys.prefix)):
            paths.append(prefix_path)
    if bundle := getattr(sys, "_MEIPASS", None):
        bundle_path = Path(bundle)
        paths.append(bundle_path)
        if bundle_path.is_relative_to(executable.parent):
            paths.append(executable.parent)
    return tuple(dict.fromkeys(Path(os.path.abspath(p)) for p in paths))


@lru_cache(maxsize=256)
def _is_purgator_project_dir(path: Path) -> bool:
    """True when the directory is a Purgator source checkout."""
    try:
        pyproject = path / "pyproject.toml"
        if pyproject.is_file():
            text = pyproject.read_text(encoding="utf-8", errors="replace")
            if 'name = "purgator"' in text or "name = 'purgator'" in text:
                return True
        return (path / "src" / APP_NAME / "__main__.py").is_file()
    except OSError:
        return False


def _path_variants(path: Path) -> tuple[Path, ...]:
    absolute = Path(os.path.abspath(path))
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        return (absolute,)
    return (absolute,) if resolved == absolute else (absolute, resolved)


def is_purgator_path(path: Path) -> bool:
    """True for the app's own files and everything inside its directories."""
    variants = _path_variants(path)
    for root in purgator_paths():
        for root_variant in _path_variants(root):
            if any(v == root_variant or v.is_relative_to(root_variant) for v in variants):
                return True
    for variant in variants:
        probe = variant
        while True:
            if _is_purgator_project_dir(probe):
                return True
            parent = probe.parent
            if parent == probe:
                break
            probe = parent
    return False


class Cancelled(Exception):
    pass


@dataclass
class TaskResult:
    task_id: str
    files: int = 0
    bytes: int = 0
    dry_run: bool = True
    paths: list[Path] = field(default_factory=list)
    # the paths that are directories; the rest are plain files
    directories: set[Path] = field(default_factory=set)
    # size of every single path
    sizes: dict[Path, int] = field(default_factory=dict)

    def summary(self) -> str:
        verb = "would free" if self.dry_run else "freed"
        return f"{self.task_id}: {self.files} files, {verb} {human_size(self.bytes)}"


class PurgeTask(ABC):
    id: str
    name: str

    def __init__(self, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        # When set, the task works on exactly these paths instead of looking
        # for candidates itself; used when the user picked what to delete.
        self.only: set[Path] | None = None

    @abstractmethod
    def run(self, report: Reporter, is_cancelled: CancelCheck) -> TaskResult: ...


def human_size(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PiB"


def dir_size(path: Path, is_cancelled: CancelCheck) -> tuple[int, int]:
    """Return (file_count, total_bytes) under path without following symlinks."""
    files = total = 0
    stack = [path]
    while stack:
        if is_cancelled():
            raise Cancelled
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            files += 1
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return files, total