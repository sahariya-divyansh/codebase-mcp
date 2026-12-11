"""Structure-aware chunking (cAST) with deterministic contextual headers.

Algorithm (Zhang et al., 2025, "cAST"): walk the syntax tree top-down; greedily pack sibling
nodes into a chunk while the non-whitespace size stays under budget; a node that is too large on
its own is split by recursing into its children. Chunks therefore end on syntactic boundaries
instead of cutting a function in half.

Each chunk also gets a short header (path, enclosing scope, defined symbols). This is the cheap,
LLM-free version of Anthropic's Contextual Retrieval: a chunk from the middle of a class still
says which class it belongs to, both for BM25 and for the embedding model.
"""

from __future__ import annotations

from dataclasses import dataclass

import tree_sitter as ts

from repomind.merkle import hash_bytes
from repomind.parsing.symbols import ParsedFile, Symbol
from repomind.text import expand_identifiers, non_ws_len


@dataclass(frozen=True)
class Chunk:
    path: str
    language: str
    start_line: int
    end_line: int
    content: str
    header: str
    symbols: tuple[str, ...]  # qualnames defined inside the chunk
    scope: str | None  # innermost enclosing definition

    @property
    def content_hash(self) -> str:
        return hash_bytes(f"{self.header}\n{self.content}".encode())

    @property
    def embedding_text(self) -> str:
        return f"{self.header}\n{self.content}"

    @property
    def search_text(self) -> str:
        """What goes into the BM25 index: header, code, and split identifiers."""
        body = f"{self.header}\n{self.content}"
        return f"{body}\n{expand_identifiers(body)}"


Span = tuple[int, int]  # byte offsets [start, end)


def _pack(nodes: list[ts.Node], source: bytes, budget: int) -> list[Span]:
    spans: list[Span] = []
    group: list[ts.Node] = []
    size = 0

    def flush() -> None:
        nonlocal group, size
        if group:
            spans.append((group[0].start_byte, group[-1].end_byte))
        group, size = [], 0

    for node in nodes:
        node_size = non_ws_len(source[node.start_byte : node.end_byte])
        if node_size == 0:
            continue
        if node_size > budget:
            flush()
            if node.child_count:
                spans.extend(_pack(list(node.children), source, budget))
            else:
                spans.extend(_split_lines(node.start_byte, node.end_byte, source, budget))
        elif size + node_size > budget:
            flush()
            group, size = [node], node_size
        else:
            group.append(node)
            size += node_size
    flush()
    return spans


def _split_lines(start: int, end: int, source: bytes, budget: int) -> list[Span]:
    """Last resort for a single huge leaf (e.g. a giant string literal)."""
    spans: list[Span] = []
    cursor = start
    acc = 0
    line_start = start
    for i in range(start, end):
        if source[i : i + 1] == b"\n":
            acc += non_ws_len(source[line_start:i])
            line_start = i + 1
            if acc >= budget:
                spans.append((cursor, i))
                cursor, acc = i + 1, 0
    if cursor < end:
        spans.append((cursor, end))
    return spans


def _line_of(source: bytes, byte: int) -> int:
    return source.count(b"\n", 0, byte) + 1


def _merge_small(spans: list[Span], source: bytes, budget: int) -> list[Span]:
    """Merge adjacent fragments left behind by recursion (e.g. a lone closing brace)."""
    merged: list[Span] = []
    for span in spans:
        if merged:
            prev = merged[-1]
            combined = non_ws_len(source[prev[0] : span[1]])
            if combined <= budget and non_ws_len(source[span[0] : span[1]]) < budget // 8:
                merged[-1] = (prev[0], span[1])
                continue
        merged.append(span)
    return merged


def chunk_file(path: str, parsed: ParsedFile, budget: int) -> list[Chunk]:
    source = parsed.source
    root = parsed.tree.root_node
    spans = _merge_small(_pack(list(root.children), source, budget), source, budget)
    if not spans and source.strip():
        spans = [(0, len(source))]

    chunks: list[Chunk] = []
    for start, end in spans:
        # Extend to whole lines so line numbers and displayed code agree.
        start = source.rfind(b"\n", 0, start) + 1
        nl = source.find(b"\n", end)
        end = len(source) if nl == -1 else nl
        content = source[start:end].decode("utf-8", errors="replace")
        if not content.strip():
            continue
        start_line, end_line = _line_of(source, start), _line_of(source, end)
        defined = tuple(
            s.qualname for s in parsed.symbols if s.start_byte >= start and s.end_byte <= end + 1
        )
        enclosing = _enclosing(parsed.symbols, start, end)
        chunks.append(
            Chunk(
                path=path,
                language=parsed.language,
                start_line=start_line,
                end_line=end_line,
                content=content,
                header=_header(path, enclosing, defined),
                symbols=defined,
                scope=enclosing.qualname if enclosing else None,
            )
        )
    return chunks


def chunk_lines(
    path: str, parsed: ParsedFile, lines_per_chunk: int = 40, overlap: int = 5
) -> list[Chunk]:
    """Baseline: fixed-size line windows, the default in most RAG tutorials.

    Kept for the evaluation harness so the benefit of AST chunking is measured, not assumed.
    No contextual header is added, matching what a naive pipeline would do.
    """
    text = parsed.source.decode("utf-8", errors="replace")
    lines = text.splitlines()
    chunks: list[Chunk] = []
    step = max(1, lines_per_chunk - overlap)
    for start in range(0, max(1, len(lines)), step):
        window = lines[start : start + lines_per_chunk]
        if not "".join(window).strip():
            continue
        s, e = start + 1, start + len(window)
        defined = tuple(
            sym.qualname for sym in parsed.symbols if sym.start_line >= s and sym.end_line <= e
        )
        chunks.append(
            Chunk(path, parsed.language, s, e, "\n".join(window), f"# file: {path}", defined, None)
        )
        if start + lines_per_chunk >= len(lines):
            break
    return chunks


def _enclosing(symbols: list[Symbol], start: int, end: int) -> Symbol | None:
    """Smallest definition that strictly contains the span."""
    containing = [
        s
        for s in symbols
        if s.start_byte <= start
        and s.end_byte >= end
        and (s.start_byte, s.end_byte) != (start, end)
    ]
    return min(containing, key=lambda s: s.end_byte - s.start_byte, default=None)


def _header(path: str, enclosing: Symbol | None, defined: tuple[str, ...]) -> str:
    lines = [f"# file: {path}"]
    if enclosing is not None:
        lines.append(f"# in {enclosing.kind} {enclosing.qualname}: {enclosing.signature}")
    if defined:
        shown = ", ".join(defined[:8]) + (" ..." if len(defined) > 8 else "")
        lines.append(f"# defines: {shown}")
    return "\n".join(lines)
