#!/usr/bin/env python3
"""Shared root resolution and live-file traversal for wiki maintenance scripts."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from pathlib import Path

ENV_ROOT = "OBSIDIAN_VAULT_PATH"
CORE_FILES = frozenset({"index.md", "log.md", "SCHEMA.md"})
SKIP_DIR_PARTS = frozenset({".git", ".pytest_cache", "__pycache__"})
ROOT_IGNORED_DIRS = frozenset({"_backups", ".wiki-state"})


def repository_root(script_file: str | Path = __file__) -> Path:
    return Path(script_file).resolve().parents[2]


def resolve_root(
    explicit: str | Path | None = None,
    *,
    environ: Mapping[str, str] = os.environ,
    script_file: str | Path = __file__,
) -> Path:
    """Resolve explicit --root, then the existing env var, then this repository."""
    selected = explicit if explicit is not None else environ.get(ENV_ROOT)
    return Path(selected).expanduser().resolve() if selected else repository_root(script_file)


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def is_live_file(root: Path, path: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return False
    if SKIP_DIR_PARTS.intersection(parts):
        return False
    # Root .wiki-state/ is local runtime state, not Wiki content; the public
    # content check separately reports it if tracked. Other hidden directories
    # such as .github/ stay in scope.
    if parts and parts[0] in ROOT_IGNORED_DIRS:
        return False
    if ".bak." in path.name:
        return False
    return True


def is_backup_candidate(root: Path, path: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return False
    return ".bak." in path.name or bool(parts and parts[0] == "_backups")


def is_formal_page(root: Path, path: Path) -> bool:
    r = rel(root, path)
    return not (r in CORE_FILES or r.startswith("_meta/") or r.startswith("raw/"))


def iter_live_files(
    root: Path,
    *,
    suffix: str | None = None,
    reject_symlinks: bool = False,
    onerror: Callable[[OSError], None] | None = None,
) -> list[Path]:
    """Walk live repository files with directory-level pruning."""
    root = root.expanduser().resolve()
    collected: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=onerror):
        parent = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if is_live_file(root, parent / d))
        if reject_symlinks and any((parent / d).is_symlink() for d in dirnames):
            raise ValueError(f"symlinked Wiki directory is not supported: {dirpath}")
        for fname in filenames:
            if suffix is not None and not fname.endswith(suffix):
                continue
            path = parent / fname
            if is_live_file(root, path):
                collected.append(path)
    collected.sort(key=lambda p: rel(root, p))
    if reject_symlinks and any(p.resolve() != p or not p.resolve().is_relative_to(root) for p in collected):
        raise ValueError("symlinked Markdown is not supported")
    return collected


def iter_markdown_files(
    root: Path,
    *,
    reject_symlinks: bool = False,
    onerror: Callable[[OSError], None] | None = None,
) -> list[Path]:
    return iter_live_files(root, suffix=".md", reject_symlinks=reject_symlinks, onerror=onerror)


def scan_live_and_backups(root: Path) -> tuple[list[Path], list[Path]]:
    """Collect live files and backup candidates in one pruned os.walk pass."""
    root = root.expanduser().resolve()
    live_files: list[Path] = []
    backups: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        parent = Path(dirpath)
        at_root = parent == root
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIR_PARTS and not (at_root and d == ".wiki-state")
        )
        for fname in filenames:
            path = parent / fname
            if is_backup_candidate(root, path):
                backups.append(path)
            if is_live_file(root, path):
                live_files.append(path)
    live_files.sort(key=lambda p: rel(root, p))
    backups.sort(key=lambda p: rel(root, p))
    return live_files, backups
