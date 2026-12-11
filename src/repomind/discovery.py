"""Find the source files worth indexing, respecting .gitignore."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pathspec

from repomind.parsing.languages import language_for_path

ALWAYS_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".repomind",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    ".next",
    ".tox",
    "vendor",
    "coverage",
}
SKIP_SUFFIXES = (".min.js", ".min.css", ".lock", ".map", ".pb.go", "_pb2.py")


def _load_gitignore(root: Path) -> pathspec.PathSpec:
    patterns: list[str] = []
    gitignore = root / ".gitignore"
    if gitignore.is_file():
        patterns = gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
    return pathspec.PathSpec.from_lines("gitignore", patterns)


def _looks_binary(path: Path) -> bool:
    with path.open("rb") as fh:
        return b"\x00" in fh.read(4096)


def iter_source_files(root: Path, max_bytes: int) -> Iterator[Path]:
    """Yield indexable files under root as absolute paths, in a stable order."""
    root = root.resolve()
    spec = _load_gitignore(root)
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in ALWAYS_SKIP_DIRS
            and not d.startswith(".")
            and not spec.match_file(f"{(rel_dir / d).as_posix()}/")
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            if name.endswith(SKIP_SUFFIXES) or spec.match_file(rel):
                continue
            if language_for_path(path) is None:
                continue
            try:
                if path.stat().st_size > max_bytes or _looks_binary(path):
                    continue
            except OSError:
                continue
            yield path
