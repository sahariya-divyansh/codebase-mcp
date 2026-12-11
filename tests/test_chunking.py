from __future__ import annotations

import textwrap

from repomind.chunking import chunk_file, chunk_lines
from repomind.parsing.languages import get_spec
from repomind.parsing.symbols import parse_source


def _module(n_functions: int, body_lines: int = 6) -> bytes:
    parts = []
    for i in range(n_functions):
        body = "\n".join(f"    value_{j} = compute_{i}({j})" for j in range(body_lines))
        parts.append(f'def function_{i}(x):\n    """Doc {i}."""\n{body}\n    return x\n')
    return "\n\n".join(parts).encode()


def test_chunks_never_split_a_function_that_fits() -> None:
    src = _module(20)
    parsed = parse_source(src, get_spec("python"))
    chunks = chunk_file("m.py", parsed, budget=600)
    assert len(chunks) > 1
    for sym in parsed.symbols:
        covering = [
            c for c in chunks if c.start_line <= sym.start_line and c.end_line >= sym.end_line
        ]
        assert covering, f"{sym.name} was split across chunks"


def test_oversized_function_is_split_and_keeps_scope_header() -> None:
    src = _module(1, body_lines=200)
    parsed = parse_source(src, get_spec("python"))
    chunks = chunk_file("m.py", parsed, budget=500)
    assert len(chunks) > 2
    inner = [c for c in chunks if c.scope == "function_0"]
    assert inner, "body fragments should know which function they belong to"
    assert all("# in function function_0: def function_0(x)" in c.header for c in inner)


def test_chunks_cover_every_non_blank_line() -> None:
    src = _module(15)
    parsed = parse_source(src, get_spec("python"))
    chunks = chunk_file("m.py", parsed, budget=400)
    covered = set()
    for c in chunks:
        covered.update(range(c.start_line, c.end_line + 1))
    lines = src.decode().splitlines()
    missing = [i + 1 for i, line in enumerate(lines) if line.strip() and i + 1 not in covered]
    assert not missing


def test_search_text_expands_compound_identifiers() -> None:
    src = textwrap.dedent(
        """
        def getUserById(user_id):
            return fetchUserRecord(user_id)
        """
    ).encode()
    chunk = chunk_file("u.py", parse_source(src, get_spec("python")), budget=1000)[0]
    assert "get user by id" in chunk.search_text
    assert "fetch user record" in chunk.search_text


def test_line_chunker_baseline_windows() -> None:
    src = _module(30)
    chunks = chunk_lines(
        "m.py", parse_source(src, get_spec("python")), lines_per_chunk=40, overlap=5
    )
    assert chunks[0].start_line == 1 and chunks[0].end_line == 40
    assert chunks[1].start_line == 36
