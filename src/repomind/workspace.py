"""One indexed repository: wires store, embedder, graph and retriever together.

The MCP server and the CLI both go through this class, so behaviour is identical in both.
"""

from __future__ import annotations

import threading
from functools import cached_property
from pathlib import Path

from repomind.config import Settings
from repomind.context import ContextBuilder, TaskContext
from repomind.embeddings import Embedder, Reranker, load_embedder, load_reranker
from repomind.graph import CodeGraph
from repomind.indexer import Indexer, IndexReport, ProgressFn
from repomind.retrieval import Hit, RetrievalConfig, Retriever
from repomind.store import Store


class Workspace:
    def __init__(
        self, root: Path, settings: Settings | None = None, embedder: Embedder | None = None
    ) -> None:
        self.root = root.resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"Not a directory: {self.root}")
        self.settings = settings or Settings()
        self.store = Store(self.settings.db_path(self.root))
        self._embedder = embedder
        self._graph: tuple[int, CodeGraph] | None = None
        self._index_lock = threading.Lock()

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = load_embedder(self.settings, self.store.get_meta("embedder"))
        return self._embedder

    @cached_property
    def reranker(self) -> Reranker | None:
        return load_reranker(self.settings)

    @property
    def graph(self) -> CodeGraph:
        gen = self.store._generation
        if self._graph is None or self._graph[0] != gen:
            self._graph = (gen, CodeGraph(self.store))
        return self._graph[1]

    @property
    def is_indexed(self) -> bool:
        return self.store.get_meta("indexed_at") is not None

    def index(self, progress: ProgressFn | None = None) -> IndexReport:
        with self._index_lock:
            return Indexer(self.root, self.store, self.embedder, self.settings).run(progress)

    def search(
        self,
        query: str,
        k: int = 8,
        path_glob: str | None = None,
        language: str | None = None,
        config: RetrievalConfig | None = None,
    ) -> list[Hit]:
        retriever = Retriever(self.store, self.embedder, self.reranker, self.graph)
        return retriever.search(query, k=k, path_glob=path_glob, language=language, config=config)

    def task_context(
        self, task: str, budget: int = 6000, max_files: int = 5, position_aware: bool = True
    ) -> TaskContext:
        return ContextBuilder(self).build(task, budget, max_files, position_aware)

    def resolve_path(self, rel: str) -> Path:
        """Resolve a user-supplied path, refusing anything outside the repository."""
        path = (self.root / rel).resolve()
        if not path.is_relative_to(self.root):
            raise PermissionError(f"Path escapes the repository: {rel}")
        return path
