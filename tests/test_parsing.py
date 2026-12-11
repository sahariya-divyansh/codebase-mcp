from __future__ import annotations

from pathlib import Path

import pytest

from repomind.parsing.languages import language_for_path
from repomind.parsing.symbols import parse_source

FIXTURE = Path(__file__).parent / "fixtures" / "sample_repo"


def parse(rel: str):
    path = FIXTURE / rel
    spec = language_for_path(path)
    assert spec is not None
    return parse_source(path.read_bytes(), spec)


@pytest.mark.parametrize(
    ("rel", "expected"),
    [
        (
            "api/users.py",
            {
                "UserService": "class",
                "UserService.create_user": "method",
                "hash_password": "function",
            },
        ),
        (
            "web/auth.ts",
            {
                "Session": "interface",
                "isExpired": "function",
                "refreshSession": "function",
                "AuthStore": "class",
                "AuthStore.currentToken": "method",
            },
        ),
        ("svc/cache.go", {"Cache": "type", "NewCache": "function", "Get": "method"}),
        (
            "core/lib.rs",
            {
                "TokenBucket": "struct",
                "TokenBucket.try_acquire": "method",
                "make_limiter": "function",
            },
        ),
        (
            "core/Billing.java",
            {
                "Billing": "class",
                "Billing.totalWithTax": "method",
                "Billing.Billing": "constructor",
            },
        ),
    ],
)
def test_definitions_across_languages(rel: str, expected: dict[str, str]) -> None:
    found = {(s.qualname, s.kind) for s in parse(rel).symbols}
    for qualname, kind in expected.items():
        assert (qualname, kind) in found, f"{qualname} ({kind}) missing from {rel}: {sorted(found)}"


def test_python_docstring_and_signature() -> None:
    sym = next(s for s in parse("api/users.py").symbols if s.name == "create_user")
    assert sym.signature == "def create_user(self, email: str, password: str) -> int"
    assert sym.docstring.startswith("Hash the password")
    assert sym.parent == "UserService"


def test_comment_docstrings_for_c_family() -> None:
    syms = {s.name: s for s in parse("web/auth.ts").symbols}
    assert syms["isExpired"].docstring == "Returns true when the session token has expired."
    go = {s.name: s for s in parse("svc/cache.go").symbols}
    assert go["NewCache"].docstring == "NewCache builds an empty cache."


def test_references_keep_their_enclosing_scope() -> None:
    refs = parse("api/users.py").references
    assert any(r.name == "hash_password" and r.scope == "UserService.create_user" for r in refs)
    ts_refs = parse("web/auth.ts").references
    assert any(r.name == "refreshSession" and r.scope == "AuthStore.currentToken" for r in ts_refs)
