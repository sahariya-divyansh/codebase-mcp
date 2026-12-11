"""Incremental indexing pipeline: discover -> diff -> parse -> chunk -> store -> embed."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from repomind.chunking import chunk_file, chunk_lines
from repomind.config import Settings
from repomind.discovery import iter_source_files
from repomind.embeddings import Embedder
from repomind.merkle import build_tree, diff_trees, snapshot
from repomind.parsing.languages import language_for_path
from repomind.parsing.symbols import parse_source
from repomind.store import Store

log = logging.getLogger(__name__)

ProgressFn = Callable[[int, int, str], None]
EMBED_BATCH = 64


@dataclass(frozen=True)
class IndexReport:
    added: int
    modified: int
    removed: int
    chunks_written: int
    vectors_computed: int
    failed: tuple[str, ...]
    seconds: float

    def summary(self) -> str:
        if not (self.added or self.modified or self.removed or self.vectors_computed):
            return f"Index already up to date ({self.seconds:.1f}s)."
        parts = [
            f"{self.added} added, {self.modified} modified, {self.removed} removed",
            f"{self.chunks_written} chunks written",
            f"{self.vectors_computed} embeddings computed",
        ]
        if self.failed:
            parts.append(f"{len(self.failed)} files failed to parse")
        return "; ".join(parts) + f" in {self.seconds:.1f}s."


class Indexer:
    def __init__(self, root: Path, store: Store, embedder: Embedder, settings: Settings) -> None:
        self.root = root.resolve()
        self.store = store
        self.embedder = embedder
        self.settings = settings

    def run(self, progress: ProgressFn | None = None) -> IndexReport:
        started = time.perf_counter()
        notify = progress or (lambda *_: None)

        files = list(iter_source_files(self.root, self.settings.max_file_bytes))
        current = snapshot(self.root, files)
        diff = diff_trees(build_tree(self.store.file_hashes()), build_tree(current))

        for rel in diff.removed:
            self.store.delete_file(rel)

        todo = diff.added + diff.modified
        chunks_written = 0
        failed: list[str] = []
        for i, rel in enumerate(todo, 1):
            notify(i, len(todo), f"parsing {rel}")
            try:
                chunks_written += self._index_file(rel, current[rel])
            except Exception as exc:  # one broken file must not abort the whole index
                log.warning("Failed to index %s: %s", rel, exc)
                failed.append(rel)

        vectors = self._embed_missing(notify)
        if diff.removed or diff.modified:
            self.store.prune_embeddings()
        self.store.set_meta("root", str(self.root))
        self.store.set_meta("embedder", self.embedder.name)
        self.store.set_meta("indexed_at", time.strftime("%Y-%m-%dT%H:%M:%S"))

        return IndexReport(
            added=len(diff.added),
            modified=len(diff.modified),
            removed=len(diff.removed),
            chunks_written=chunks_written,
            vectors_computed=vectors,
            failed=tuple(failed),
            seconds=time.perf_counter() - started,
        )

    def _index_file(self, rel: str, file_hash: str) -> int:
        path = self.root / rel
        spec = language_for_path(path)
        if spec is None:
            return 0
        parsed = parse_source(path.read_bytes(), spec)
        if self.settings.chunker == "lines":
            chunks = chunk_lines(rel, parsed)
        else:
            chunks = chunk_file(rel, parsed, self.settings.chunk_max_chars)
        self.store.replace_file(rel, spec.name, file_hash, chunks, parsed)
        return len(chunks)

    def _embed_missing(self, notify: ProgressFn) -> int:
        pending = self.store.missing_embeddings(self.embedder.name)
        for start in range(0, len(pending), EMBED_BATCH):
            batch = pending[start : start + EMBED_BATCH]
            notify(start + len(batch), len(pending), "embedding chunks")
            vectors = self.embedder.embed_documents([text for _, text in batch])
            self.store.put_embeddings(
                self.embedder.name, zip([h for h, _ in batch], vectors, strict=False)
            )
        return len(pending)
