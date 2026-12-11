"""SQLite persistence: files, chunks, symbols, references, an FTS5 index and an embedding cache.

One file, no server. FTS5 gives us BM25 ranking natively, and WAL mode lets the MCP server read
while a re-index writes.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

import numpy as np

from repomind.chunking import Chunk
from repomind.parsing.symbols import ParsedFile

SCHEMA_VERSION = "2"

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL,
    hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    content TEXT NOT NULL,
    header TEXT NOT NULL,
    scope TEXT,
    symbols TEXT NOT NULL,
    content_hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_id);
CREATE INDEX IF NOT EXISTS idx_chunks_hash ON chunks(content_hash);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, tokenize = 'unicode61 remove_diacritics 2');

CREATE TABLE IF NOT EXISTS embeddings (
    content_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (content_hash, model)
);

-- Durable repository notes: facts an agent learned that are not recoverable from the code.
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    uses INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_notes_scope ON notes(scope);
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(text, tokenize = 'unicode61 remove_diacritics 2');

CREATE TABLE IF NOT EXISTS symbols (
    id INTEGER PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    qualname TEXT NOT NULL,
    kind TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    signature TEXT NOT NULL,
    docstring TEXT NOT NULL,
    parent TEXT
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_qualname ON symbols(qualname);

CREATE TABLE IF NOT EXISTS refs (
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    line INTEGER NOT NULL,
    scope TEXT
);
CREATE INDEX IF NOT EXISTS idx_refs_name ON refs(name);
CREATE INDEX IF NOT EXISTS idx_refs_file ON refs(file_id);
"""


class IndexStats(TypedDict):
    files: int
    chunks: int
    symbols: int
    references: int
    embeddings: int
    languages: dict[str, int]


@dataclass(frozen=True)
class ChunkRow:
    id: int
    path: str
    language: str
    start_line: int
    end_line: int
    content: str
    header: str
    scope: str | None
    symbols: tuple[str, ...]


@dataclass(frozen=True)
class Note:
    id: int
    scope: str
    text: str
    updated_at: str
    uses: int


@dataclass(frozen=True)
class SymbolRow:
    name: str
    qualname: str
    kind: str
    path: str
    start_line: int
    end_line: int
    signature: str
    docstring: str


@dataclass(frozen=True)
class RefRow:
    name: str
    path: str
    line: int
    scope: str | None


class Store:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._readonly: sqlite3.Connection | None = None
        self._conn.executescript(_SCHEMA)
        self._migrate()
        self._vector_cache: tuple[str, int, np.ndarray, np.ndarray] | None = None
        self._generation = 0

    def _migrate(self) -> None:
        """Schema changes so far have only added tables, which the script above creates."""
        found = self.get_meta("schema_version")
        if found not in (None, "1", SCHEMA_VERSION):
            raise RuntimeError(
                f"Index at {self.path} uses an unknown schema; delete it and re-index."
            )
        self.set_meta("schema_version", SCHEMA_VERSION)

    def close(self) -> None:
        self._conn.close()
        if self._readonly is not None:
            self._readonly.close()

    # -- meta ---------------------------------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # -- writes -------------------------------------------------------------------------------

    def file_hashes(self) -> dict[str, str]:
        return {r["path"]: r["hash"] for r in self._conn.execute("SELECT path, hash FROM files")}

    def delete_file(self, path: str) -> None:
        with self._lock, self._conn:
            self._delete_file(path)
        self._generation += 1

    def _delete_file(self, path: str) -> None:
        row = self._conn.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()
        if row is None:
            return
        ids = [
            r["id"]
            for r in self._conn.execute("SELECT id FROM chunks WHERE file_id = ?", (row["id"],))
        ]
        self._conn.executemany("DELETE FROM chunks_fts WHERE rowid = ?", [(i,) for i in ids])
        self._conn.execute("DELETE FROM files WHERE id = ?", (row["id"],))

    def replace_file(
        self, path: str, language: str, file_hash: str, chunks: Sequence[Chunk], parsed: ParsedFile
    ) -> list[int]:
        """Atomically swap everything stored for one file. Returns the new chunk ids."""
        with self._lock, self._conn:
            self._delete_file(path)
            file_id = self._conn.execute(
                "INSERT INTO files(path, language, hash) VALUES(?, ?, ?)",
                (path, language, file_hash),
            ).lastrowid
            chunk_ids: list[int] = []
            for ch in chunks:
                cid = self._conn.execute(
                    "INSERT INTO chunks(file_id, start_line, end_line, content, header, scope, symbols, content_hash)"
                    " VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        file_id,
                        ch.start_line,
                        ch.end_line,
                        ch.content,
                        ch.header,
                        ch.scope,
                        json.dumps(ch.symbols),
                        ch.content_hash,
                    ),
                ).lastrowid
                assert cid is not None
                self._conn.execute(
                    "INSERT INTO chunks_fts(rowid, text) VALUES(?, ?)", (cid, ch.search_text)
                )
                chunk_ids.append(cid)
            self._conn.executemany(
                "INSERT INTO symbols(file_id, name, qualname, kind, start_line, end_line, signature, docstring, parent)"
                " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        file_id,
                        s.name,
                        s.qualname,
                        s.kind,
                        s.start_line,
                        s.end_line,
                        s.signature,
                        s.docstring,
                        s.parent,
                    )
                    for s in parsed.symbols
                ],
            )
            self._conn.executemany(
                "INSERT INTO refs(file_id, name, line, scope) VALUES(?, ?, ?, ?)",
                [(file_id, r.name, r.line, r.scope) for r in parsed.references],
            )
        self._generation += 1
        return chunk_ids

    # -- embeddings ---------------------------------------------------------------------------

    def missing_embeddings(self, model: str) -> list[tuple[str, str]]:
        """(content_hash, text) for chunks with no cached vector under this model."""
        rows = self._conn.execute(
            "SELECT c.content_hash, c.header, c.content FROM chunks c"
            " LEFT JOIN embeddings e ON e.content_hash = c.content_hash AND e.model = ?"
            " WHERE e.content_hash IS NULL GROUP BY c.content_hash",
            (model,),
        ).fetchall()
        return [(r["content_hash"], f"{r['header']}\n{r['content']}") for r in rows]

    def put_embeddings(self, model: str, items: Iterable[tuple[str, np.ndarray]]) -> None:
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT OR REPLACE INTO embeddings(content_hash, model, vector) VALUES(?, ?, ?)",
                [(h, model, np.asarray(v, dtype=np.float32).tobytes()) for h, v in items],
            )
        self._generation += 1

    def vector_matrix(self, model: str) -> tuple[np.ndarray, np.ndarray]:
        """(chunk_ids, L2-normalised matrix) for every chunk with a vector. Cached per write."""
        cache = self._vector_cache
        if cache and cache[0] == model and cache[1] == self._generation:
            return cache[2], cache[3]
        rows = self._conn.execute(
            "SELECT c.id, e.vector FROM chunks c JOIN embeddings e"
            " ON e.content_hash = c.content_hash AND e.model = ? ORDER BY c.id",
            (model,),
        ).fetchall()
        if not rows:
            ids, mat = np.zeros(0, dtype=np.int64), np.zeros((0, 0), dtype=np.float32)
        else:
            # One buffer and one array, not one array per row: on a 17k-chunk index building the
            # matrix row by row took about ten seconds, which is the first query a user sees.
            ids = np.fromiter((r["id"] for r in rows), dtype=np.int64, count=len(rows))
            flat = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32)
            raw = flat.reshape(len(rows), -1)
            norms = np.linalg.norm(raw, axis=1, keepdims=True)
            mat = (raw / np.where(norms == 0, 1, norms)).astype(np.float32)
        self._vector_cache = (model, self._generation, ids, mat)
        return ids, mat

    def prune_embeddings(self) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM embeddings WHERE content_hash NOT IN (SELECT content_hash FROM chunks)"
            )
        return cur.rowcount

    # -- reads --------------------------------------------------------------------------------

    def bm25(self, terms: list[str], limit: int) -> list[tuple[int, float]]:
        if not terms:
            return []
        match = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
        rows = self._conn.execute(
            "SELECT rowid, bm25(chunks_fts) AS score FROM chunks_fts WHERE chunks_fts MATCH ?"
            " ORDER BY score LIMIT ?",
            (match, limit),
        ).fetchall()
        # FTS5 bm25() is negative; flip so larger is better.
        return [(r["rowid"], -r["score"]) for r in rows]

    def chunks(self, ids: Sequence[int]) -> dict[int, ChunkRow]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = self._conn.execute(
            "SELECT c.id, f.path, f.language, c.start_line, c.end_line, c.content, c.header, c.scope, c.symbols"
            f" FROM chunks c JOIN files f ON f.id = c.file_id WHERE c.id IN ({marks})",
            list(ids),
        ).fetchall()
        return {
            r["id"]: ChunkRow(
                r["id"],
                r["path"],
                r["language"],
                r["start_line"],
                r["end_line"],
                r["content"],
                r["header"],
                r["scope"],
                tuple(json.loads(r["symbols"])),
            )
            for r in rows
        }

    def chunks_covering(self, path: str, line: int, limit: int = 2) -> list[int]:
        rows = self._conn.execute(
            "SELECT c.id FROM chunks c JOIN files f ON f.id = c.file_id"
            " WHERE f.path = ? AND c.start_line <= ? AND c.end_line >= ? ORDER BY c.start_line LIMIT ?",
            (path, line, line, limit),
        )
        return [r["id"] for r in rows]

    def find_symbols(self, name: str, limit: int = 20) -> list[SymbolRow]:
        """Exact match on name or qualified name first, then a case-insensitive prefix match."""
        q = (
            "SELECT s.*, f.path FROM symbols s JOIN files f ON f.id = s.file_id WHERE {} "
            "ORDER BY length(s.qualname), f.path LIMIT ?"
        )
        rows = self._conn.execute(
            q.format("s.name = ? OR s.qualname = ?"), (name, name, limit)
        ).fetchall()
        if not rows:
            rows = self._conn.execute(
                q.format("s.name LIKE ? OR s.qualname LIKE ?"), (f"{name}%", f"%{name}%", limit)
            ).fetchall()
        return [self._symbol(r) for r in rows]

    def symbols_in_file(self, path: str) -> list[SymbolRow]:
        rows = self._conn.execute(
            "SELECT s.*, f.path FROM symbols s JOIN files f ON f.id = s.file_id WHERE f.path = ? ORDER BY s.start_line",
            (path,),
        ).fetchall()
        return [self._symbol(r) for r in rows]

    def all_symbols(self) -> list[SymbolRow]:
        rows = self._conn.execute(
            "SELECT s.*, f.path FROM symbols s JOIN files f ON f.id = s.file_id"
        ).fetchall()
        return [self._symbol(r) for r in rows]

    def references_to(self, name: str, limit: int = 50) -> list[RefRow]:
        rows = self._conn.execute(
            "SELECT r.name, f.path, r.line, r.scope FROM refs r JOIN files f ON f.id = r.file_id"
            " WHERE r.name = ? ORDER BY f.path, r.line LIMIT ?",
            (name, limit),
        ).fetchall()
        return [RefRow(r["name"], r["path"], r["line"], r["scope"]) for r in rows]

    def references_from(self, path: str, scope: str) -> list[RefRow]:
        rows = self._conn.execute(
            "SELECT r.name, f.path, r.line, r.scope FROM refs r JOIN files f ON f.id = r.file_id"
            " WHERE f.path = ? AND (r.scope = ? OR r.scope LIKE ?) ORDER BY r.line",
            (path, scope, f"{scope}.%"),
        ).fetchall()
        return [RefRow(r["name"], r["path"], r["line"], r["scope"]) for r in rows]

    def all_references(self) -> list[RefRow]:
        rows = self._conn.execute(
            "SELECT r.name, f.path, r.line, r.scope FROM refs r JOIN files f ON f.id = r.file_id"
        ).fetchall()
        return [RefRow(r["name"], r["path"], r["line"], r["scope"]) for r in rows]

    def add_note(self, scope: str, text: str) -> int:
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO notes(scope, text, created_at, updated_at) VALUES(?, ?, ?, ?)",
                (scope, text, now, now),
            )
            note_id = cur.lastrowid
            assert note_id is not None
            self._conn.execute(
                "INSERT INTO notes_fts(rowid, text) VALUES(?, ?)", (note_id, f"{scope} {text}")
            )
        self._generation += 1
        return note_id

    def update_note(self, note_id: int, text: str, scope: str | None = None) -> None:
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        with self._lock, self._conn:
            if scope is None:
                self._conn.execute(
                    "UPDATE notes SET text = ?, updated_at = ? WHERE id = ?", (text, now, note_id)
                )
            else:
                self._conn.execute(
                    "UPDATE notes SET text = ?, scope = ?, updated_at = ? WHERE id = ?",
                    (text, scope, now, note_id),
                )
            row = self._conn.execute(
                "SELECT scope, text FROM notes WHERE id = ?", (note_id,)
            ).fetchone()
            self._conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))
            if row is not None:
                self._conn.execute(
                    "INSERT INTO notes_fts(rowid, text) VALUES(?, ?)",
                    (note_id, f"{row['scope']} {row['text']}"),
                )
        self._generation += 1

    def delete_note(self, note_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            self._conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))
        self._generation += 1
        return cur.rowcount > 0

    def mark_note_used(self, note_ids: Sequence[int]) -> None:
        if not note_ids:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                "UPDATE notes SET uses = uses + 1 WHERE id = ?", [(i,) for i in note_ids]
            )

    def notes(self, scopes: Sequence[str] | None = None) -> list[Note]:
        if scopes is None:
            rows = self._conn.execute("SELECT * FROM notes ORDER BY scope, id").fetchall()
        else:
            marks = ",".join("?" * len(scopes))
            rows = self._conn.execute(
                f"SELECT * FROM notes WHERE scope IN ({marks}) ORDER BY scope, id", list(scopes)
            ).fetchall()
        return [Note(r["id"], r["scope"], r["text"], r["updated_at"], r["uses"]) for r in rows]

    def search_notes(self, terms: Sequence[str], limit: int = 10) -> list[Note]:
        if not terms:
            return []
        match = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
        rows = self._conn.execute(
            "SELECT n.* FROM notes_fts f JOIN notes n ON n.id = f.rowid WHERE notes_fts MATCH ?"
            " ORDER BY bm25(notes_fts) LIMIT ?",
            (match, limit),
        ).fetchall()
        return [Note(r["id"], r["scope"], r["text"], r["updated_at"], r["uses"]) for r in rows]

    # -- ad-hoc read-only queries ---------------------------------------------------------------

    def read_only_query(
        self, sql: str, limit: int, timeout_s: float = 5.0
    ) -> tuple[list[str], list[tuple]]:
        """Run one SELECT on a connection opened read-only. Callers must validate the SQL first."""
        if self._readonly is None:
            self._conn.commit()
            self._readonly = sqlite3.connect(
                f"file:{self.path}?mode=ro", uri=True, check_same_thread=False
            )
        conn = self._readonly
        deadline = time.monotonic() + timeout_s
        conn.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        try:
            cur = conn.execute(sql)
            rows = cur.fetchmany(limit)
            columns = [d[0] for d in cur.description] if cur.description else []
        finally:
            conn.set_progress_handler(None, 0)
        return columns, [tuple(r) for r in rows]

    def stats(self) -> IndexStats:
        one = lambda sql: self._conn.execute(sql).fetchone()[0]  # noqa: E731
        langs = self._conn.execute(
            "SELECT language, count(*) n FROM files GROUP BY language ORDER BY n DESC"
        )
        return {
            "files": one("SELECT count(*) FROM files"),
            "chunks": one("SELECT count(*) FROM chunks"),
            "symbols": one("SELECT count(*) FROM symbols"),
            "references": one("SELECT count(*) FROM refs"),
            "embeddings": one("SELECT count(*) FROM embeddings"),
            "languages": {r["language"]: r["n"] for r in langs},
        }

    @staticmethod
    def _symbol(r: sqlite3.Row) -> SymbolRow:
        return SymbolRow(
            r["name"],
            r["qualname"],
            r["kind"],
            r["path"],
            r["start_line"],
            r["end_line"],
            r["signature"],
            r["docstring"],
        )
