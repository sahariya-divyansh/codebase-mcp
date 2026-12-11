from __future__ import annotations

from pathlib import Path

import pytest

from repomind.memory import export_markdown, relevant_notes, remember
from repomind.store import Store


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "index.sqlite3")


def test_distinct_facts_accumulate(store: Store) -> None:
    remember(store, "Database migrations live in db/migrations and run on deploy.")
    remember(store, "The staging environment uses a read replica for analytics queries.")
    assert len(store.notes()) == 2


def test_restating_a_fact_merges_instead_of_duplicating(store: Store) -> None:
    remember(store, "Session signing uses itsdangerous with the salt cookie-session.")
    result = remember(store, "session signing uses itsdangerous, salt is cookie-session")
    assert result.action == "merged"
    assert len(store.notes()) == 1


def test_merging_keeps_detail_rather_than_shortening(store: Store) -> None:
    """ACE's brevity-bias failure: a terser restatement must not erase the longer wording."""
    detailed = "Retries use exponential backoff starting at 200ms, capped at 5 attempts."
    remember(store, detailed)
    remember(store, "Retries use exponential backoff.")
    assert store.notes()[0].text == detailed


def test_overlapping_facts_are_appended_so_both_survive(store: Store) -> None:
    remember(store, "The payments module talks to Stripe through a thin adapter layer.")
    remember(store, "The payments module adapter retries idempotently on network errors.")
    text = " ".join(n.text for n in store.notes())
    assert "Stripe" in text and "idempotently" in text


def test_a_file_scoped_fact_wins_over_the_repo_scope(store: Store) -> None:
    remember(store, "Rate limiting is applied per API key.", scope="repo")
    result = remember(store, "rate limiting applied per api key", scope="src/api/limits.py")
    assert result.action == "merged"
    assert store.notes()[0].scope == "src/api/limits.py"


def test_relevant_notes_prefers_scope_then_text_match(store: Store) -> None:
    remember(store, "All timestamps are stored in UTC.", scope="repo")
    remember(store, "The cache key includes the tenant id.", scope="src/cache.py")
    remember(store, "Feature flags are read from the environment.", scope="src/flags.py")
    picked = relevant_notes(
        store, "why is the cache returning another tenant's data", ["src/cache.py"]
    )
    texts = [n.text for n in picked]
    assert "All timestamps are stored in UTC." in texts
    assert any("tenant id" in t for t in texts)
    assert not any("Feature flags" in t for t in texts)


def test_export_is_grouped_and_reviewable(store: Store, tmp_path: Path) -> None:
    remember(store, "Builds are reproducible: lockfiles are committed.", scope="repo")
    remember(store, "This module is generated; edit the template instead.", scope="src/gen.py")
    out = tmp_path / "NOTES.md"
    assert export_markdown(store, out) == 2
    text = out.read_text()
    assert "## repo" in text and "## src/gen.py" in text
    assert "- Builds are reproducible: lockfiles are committed." in text


def test_empty_notes_are_rejected(store: Store) -> None:
    with pytest.raises(ValueError, match="empty"):
        remember(store, "   ")
