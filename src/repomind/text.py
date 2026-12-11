"""Code-aware text helpers shared by indexing and querying."""

from __future__ import annotations

import re

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|[A-Z]+|\d+")

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "this",
        "to",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "do",
        "can",
        "should",
        "we",
        "our",
        "my",
        "me",
        "find",
        "show",
        "get",
        "code",
        "function",
        "method",
        "class",
        "file",
    ]
)


def split_identifier(token: str) -> list[str]:
    """``getHTTPResponse_v2`` -> ``['get', 'http', 'response', 'v', '2']``."""
    parts: list[str] = []
    for piece in token.split("_"):
        parts.extend(m.group(0).lower() for m in _CAMEL.finditer(piece))
    return [p for p in parts if p]


def expand_identifiers(text: str) -> str:
    """Return sub-tokens of compound identifiers so BM25 can match ``user id`` to ``getUserId``.

    Only identifiers that actually split are expanded; plain words are already indexed.
    """
    seen: set[str] = set()
    out: list[str] = []
    for match in _IDENT.finditer(text):
        ident = match.group(0)
        if ident in seen:
            continue
        seen.add(ident)
        parts = split_identifier(ident)
        if len(parts) > 1:
            out.extend(parts)
    return " ".join(out)


def query_terms(query: str) -> list[str]:
    terms: list[str] = []
    for match in _IDENT.finditer(query):
        ident = match.group(0)
        parts = split_identifier(ident)
        candidates = [ident.lower(), *parts] if len(parts) > 1 else parts
        for term in candidates:
            if term not in STOPWORDS and len(term) > 1 and term not in terms:
                terms.append(term)
    return terms


def looks_like_identifier(query: str) -> bool:
    """True for queries such as ``Flask.wsgi_app`` or ``useAuthStore`` rather than prose."""
    q = query.strip()
    return bool(q) and " " not in q and bool(re.fullmatch(r"[A-Za-z_][\w.:]*", q))


def estimate_tokens(text: str) -> int:
    # ~4 chars per token is close enough for budgeting; avoids a tokenizer dependency.
    return max(1, len(text) // 4)


def non_ws_len(text: str | bytes) -> int:
    if isinstance(text, bytes):
        return len(re.sub(rb"\s+", b"", text))
    return len(re.sub(r"\s+", "", text))
