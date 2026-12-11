from __future__ import annotations

import pytest

from repomind.sqlguard import validate_read_only_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select path from files limit 3",
        "WITH t AS (SELECT 1 AS n) SELECT n FROM t",
        "SELECT count(*) FROM symbols WHERE docstring = ''",
        "SELECT 1;",
    ],
)
def test_read_only_statements_pass(sql: str) -> None:
    assert validate_read_only_sql(sql)


@pytest.mark.parametrize(
    ("sql", "because"),
    [
        ("DELETE FROM files", "read-only"),
        ("UPDATE files SET path = 'x'", "read-only"),
        ("DROP TABLE files", "read-only"),
        ("PRAGMA table_info(files)", "read-only"),
        ("ATTACH DATABASE '/etc/passwd' AS leak", "read-only"),
        ("SELECT 1; DROP TABLE files", "one statement"),
        ("SELECT load_extension('evil.so')", "load_extension"),
        ("", "Empty"),
        ("SELECT " + "x" * 5000, "too long"),
    ],
)
def test_dangerous_statements_are_refused(sql: str, because: str) -> None:
    with pytest.raises(ValueError, match=because):
        validate_read_only_sql(sql)


def test_keywords_hidden_in_comments_or_strings_do_not_confuse_the_guard() -> None:
    # A literal or comment containing "drop" is harmless and must not be refused...
    assert validate_read_only_sql("SELECT path FROM files WHERE path LIKE '%drop%' -- delete")
    # ...while a real second statement hidden behind a comment still is.
    with pytest.raises(ValueError, match="one statement"):
        validate_read_only_sql("SELECT 1 /* ok */ ; DELETE FROM files")
