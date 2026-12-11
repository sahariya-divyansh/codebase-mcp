"""Content-addressed change detection for incremental indexing.

Each file is a leaf hashed by content; each directory hashes its sorted children. Comparing two
trees walks only the branches whose hashes differ, so a re-index of an unchanged repository is a
single root comparison, and a one-file edit touches one path from leaf to root. This is the same
idea Cursor describes for syncing its codebase index.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Node:
    hash: str = ""
    children: dict[str, Node] = field(default_factory=dict)

    @property
    def is_file(self) -> bool:
        return not self.children


@dataclass(frozen=True)
class Diff:
    added: list[str]
    modified: list[str]
    removed: list[str]

    @property
    def changed(self) -> bool:
        return bool(self.added or self.modified or self.removed)


def build_tree(file_hashes: dict[str, str]) -> Node:
    """Build a tree from {relative posix path: content hash}."""
    root = Node()
    for rel, digest in file_hashes.items():
        node = root
        parts = rel.split("/")
        for part in parts[:-1]:
            node = node.children.setdefault(part, Node())
        node.children[parts[-1]] = Node(hash=digest)
    _seal(root)
    return root


def _seal(node: Node) -> str:
    if node.is_file and node.hash:
        return node.hash
    joined = "".join(f"{name}:{_seal(child)};" for name, child in sorted(node.children.items()))
    node.hash = hash_bytes(joined.encode())
    return node.hash


def diff_trees(old: Node, new: Node) -> Diff:
    added: list[str] = []
    modified: list[str] = []
    removed: list[str] = []

    def files_under(node: Node, prefix: str) -> list[str]:
        if node.is_file:
            return [prefix]
        out: list[str] = []
        for name, child in node.children.items():
            out.extend(files_under(child, f"{prefix}/{name}" if prefix else name))
        return out

    def walk(a: Node, b: Node, prefix: str) -> None:
        if a.hash == b.hash:
            return
        if a.is_file and b.is_file:
            modified.append(prefix)
            return
        for name in a.children.keys() | b.children.keys():
            path = f"{prefix}/{name}" if prefix else name
            left, right = a.children.get(name), b.children.get(name)
            if left is None and right is not None:
                added.extend(files_under(right, path))
            elif right is None and left is not None:
                removed.extend(files_under(left, path))
            elif left is not None and right is not None:
                if left.is_file != right.is_file:
                    removed.extend(files_under(left, path))
                    added.extend(files_under(right, path))
                else:
                    walk(left, right, path)

    walk(old, new, "")
    return Diff(sorted(added), sorted(modified), sorted(removed))


def snapshot(root: Path, files: list[Path]) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hash_bytes(p.read_bytes()) for p in files}
