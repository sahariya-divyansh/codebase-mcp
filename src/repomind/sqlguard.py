"""Validation for agent-written SQL.

``query_index`` lets an agent ask questions that retrieval cannot answer -- counts, rankings,
joins across the whole index -- in the spirit of Recursive Language Models (Zhang, Kraska and
Khattab, MIT CSAIL, 2026), where the model inspects a large environment programmatically instead
of reading all of it into its context.

Handing a language model a SQL connection needs a hard boundary. Defence runs at three levels:
the statement is parsed and rejected unless it is a single read-only SELECT, it executes on a
connection opened with SQLite's read-only URI flag, and a progress handler stops a query that
runs too long. The guard below is the first of those.
"""

from __future__ import annotations

import re

FORBIDDEN = frozenset(
    {
        "alter",
        "analyze",
        "attach",
        "begin",
        "commit",
        "create",
        "delete",
        "detach",
        "drop",
        "insert",
        "pragma",
        "reindex",
        "release",
        "replace",
        "rollback",
        "savepoint",
        "update",
        "vacuum",
    }
)
FORBIDDEN_FUNCTIONS = ("load_extension", "readfile", "writefile", "edit(")
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_STRING = re.compile(r"'[^']*'|\"[^\"]*\"")
_WORD = re.compile(r"[a-z_]+")
MAX_LENGTH = 4000


def validate_read_only_sql(sql: str) -> str:
    """Return the statement to execute, or raise ValueError explaining why it was refused."""
    statement = sql.strip().rstrip(";").strip()
    if not statement:
        raise ValueError("Empty query.")
    if len(statement) > MAX_LENGTH:
        raise ValueError(f"Query is too long ({len(statement)} chars, limit {MAX_LENGTH}).")

    # Compare against a version with comments and string literals removed, so that neither a
    # comment nor a quoted value can smuggle a keyword past the checks.
    bare = _STRING.sub("''", _COMMENT.sub(" ", statement))
    if ";" in bare:
        raise ValueError("Only one statement is allowed; remove the ';'.")
    words = _WORD.findall(bare.lower())
    if not words or words[0] not in ("select", "with"):
        raise ValueError("Only read-only queries are allowed: start with SELECT or WITH.")
    banned = sorted(set(words) & FORBIDDEN)
    if banned:
        raise ValueError(f"This query is not read-only: it uses {', '.join(banned).upper()}.")
    lowered = bare.lower().replace(" ", "")
    for name in FORBIDDEN_FUNCTIONS:
        if name.replace(" ", "") in lowered:
            raise ValueError(f"The function {name.rstrip('(')} is not available here.")
    return statement
