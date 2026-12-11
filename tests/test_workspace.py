from __future__ import annotations

import numpy as np
import pytest

from repomind.workspace import Workspace


def test_index_counts_all_languages(workspace: Workspace) -> None:
    stats = workspace.store.stats()
    assert set(stats["languages"]) == {"python", "typescript", "go", "rust", "java"}
    assert stats["chunks"] == stats["embeddings"]


def test_reindex_without_changes_is_a_no_op(workspace: Workspace) -> None:
    report = workspace.index()
    assert (report.added, report.modified, report.removed, report.vectors_computed) == (0, 0, 0, 0)


def test_incremental_reindex_touches_only_changed_files(workspace: Workspace) -> None:
    target = workspace.root / "api" / "db.py"
    target.write_text(target.read_text() + "\n\ndef vacuum_tables():\n    return None\n")
    (workspace.root / "svc" / "cache.go").unlink()
    report = workspace.index()
    assert (report.added, report.modified, report.removed) == (0, 1, 1)
    assert workspace.store.find_symbols("vacuum_tables")
    assert not workspace.store.find_symbols("NewCache")


def test_embedding_cache_reuses_unchanged_chunks(workspace: Workspace) -> None:
    target = workspace.root / "core" / "Billing.java"
    target.write_text(target.read_text() + "\n// trailing comment\n")
    report = workspace.index()
    assert report.modified == 1
    assert report.vectors_computed <= 2  # only the edited chunk(s), not the whole file set


def test_semantic_query_finds_intent(workspace: Workspace) -> None:
    hits = workspace.search("retry a failing call with exponential backoff", k=3)
    assert hits[0].chunk.path == "api/db.py"


def test_exact_identifier_query_uses_symbol_lookup(workspace: Workspace) -> None:
    hits = workspace.search("AuthStore.currentToken", k=3)
    assert hits[0].chunk.path == "web/auth.ts"
    assert "symbol" in hits[0].sources


def test_filters(workspace: Workspace) -> None:
    hits = workspace.search("token", k=10, language="rust")
    assert hits and all(h.chunk.language == "rust" for h in hits)
    hits = workspace.search("user", k=10, path_glob="api/*")
    assert hits and all(h.chunk.path.startswith("api/") for h in hits)


def test_call_graph_navigation(workspace: Workspace) -> None:
    callers = workspace.graph.callers("hash_password")
    assert any(c.caller == "UserService.create_user" for c in callers)
    sym = workspace.store.find_symbols("create_user")[0]
    assert "hash_password" in {s.name for s in workspace.graph.callees(sym)}


def test_repo_map_respects_budget(workspace: Workspace) -> None:
    text = workspace.graph.repo_map(max_tokens=120)
    assert len(text) // 4 <= 120
    assert "api/" in text or "web/" in text


def test_paths_outside_repo_are_rejected(workspace: Workspace) -> None:
    with pytest.raises(PermissionError):
        workspace.resolve_path("../../etc/passwd")


def test_gitignored_files_are_skipped(repo, monkeypatch) -> None:
    from repomind.config import Settings
    from repomind.embeddings import HashingEmbedder

    (repo / ".gitignore").write_text("generated/\n")
    (repo / "generated").mkdir()
    (repo / "generated" / "big.py").write_text("def generated_fn():\n    pass\n")
    monkeypatch.delenv("REPOMIND_DB", raising=False)
    ws = Workspace(repo, Settings(embedder="hashing"), embedder=HashingEmbedder())
    ws.index()
    assert not ws.store.find_symbols("generated_fn")


def test_graph_edges_are_built_lazily(workspace: Workspace) -> None:
    """Caller/callee lookup must not pay for the whole file graph: on a large repository
    building edges dominates, and most tool calls never need the ranking."""
    graph = workspace.graph
    assert "edges" not in graph.__dict__
    graph.callers("hash_password")
    assert "edges" not in graph.__dict__
    graph.rank_files()
    assert "edges" in graph.__dict__


def test_vector_matrix_shape_matches_the_embedder(workspace: Workspace) -> None:
    ids, matrix = workspace.store.vector_matrix(workspace.embedder.name)
    assert matrix.shape == (len(ids), 1024)
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5)
