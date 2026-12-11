"""Runtime settings, read from environment variables so MCP clients can configure them."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"REPOMIND_{name}", default)


@dataclass(frozen=True)
class Settings:
    # "auto" uses fastembed when it is installed and falls back to the offline hashing embedder.
    embedder: str = field(default_factory=lambda: _env("EMBEDDER", "auto"))
    embedding_model: str = field(
        default_factory=lambda: _env("EMBEDDING_MODEL", "jinaai/jina-embeddings-v2-base-code")
    )
    reranker_model: str = field(default_factory=lambda: _env("RERANKER_MODEL", ""))
    # Chunk budget counts non-whitespace characters, following cAST: line counts are a poor
    # proxy for how much code a chunk carries.
    chunk_max_chars: int = field(default_factory=lambda: int(_env("CHUNK_MAX_CHARS", "1200")))
    chunker: str = field(default_factory=lambda: _env("CHUNKER", "cast"))  # "cast" | "lines"
    max_file_bytes: int = field(default_factory=lambda: int(_env("MAX_FILE_BYTES", "1000000")))
    index_dir_name: str = ".repomind"

    def db_path(self, repo_root: Path) -> Path:
        override = os.environ.get("REPOMIND_DB")
        if override:
            return Path(override)
        return repo_root / self.index_dir_name / "index.sqlite3"
