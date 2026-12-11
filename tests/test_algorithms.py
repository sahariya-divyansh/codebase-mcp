from __future__ import annotations

import pytest

from repomind.merkle import build_tree, diff_trees
from repomind.pagerank import pagerank
from repomind.retrieval import rrf
from repomind.text import looks_like_identifier, query_terms, split_identifier


def test_merkle_diff_detects_add_modify_remove() -> None:
    old = build_tree({"a/x.py": "1", "a/y.py": "2", "b/z.py": "3"})
    new = build_tree({"a/x.py": "1", "a/y.py": "CHANGED", "c/w.py": "4"})
    diff = diff_trees(old, new)
    assert diff.added == ["c/w.py"]
    assert diff.modified == ["a/y.py"]
    assert diff.removed == ["b/z.py"]


def test_merkle_identical_trees_short_circuit() -> None:
    files = {f"pkg/m{i}.py": str(i) for i in range(100)}
    assert not diff_trees(build_tree(files), build_tree(dict(files))).changed


def test_merkle_file_replaced_by_directory() -> None:
    diff = diff_trees(build_tree({"a": "1"}), build_tree({"a/b.py": "2"}))
    assert diff.removed == ["a"] and diff.added == ["a/b.py"]


def test_pagerank_ranks_the_depended_on_node_highest() -> None:
    edges = {("a", "core"): 1.0, ("b", "core"): 1.0, ("c", "core"): 1.0, ("core", "util"): 1.0}
    ranks = pagerank(edges, ["a", "b", "c", "core", "util"])
    assert max(ranks, key=ranks.__getitem__) in {"core", "util"}
    assert ranks["core"] > ranks["a"]
    assert sum(ranks.values()) == pytest.approx(1.0)


def test_personalised_pagerank_favours_the_neighbourhood_of_the_seed() -> None:
    edges = {("a", "b"): 1.0, ("c", "d"): 1.0}
    ranks = pagerank(edges, ["a", "b", "c", "d"], personalization={"a": 1.0})
    assert ranks["b"] > ranks["d"]


def test_rrf_rewards_agreement_between_retrievers() -> None:
    fused = rrf({"bm25": [1, 2, 3], "dense": [3, 4, 1]})
    order = sorted(fused, key=lambda d: fused[d][0], reverse=True)
    assert order[0] in {1, 3}
    assert fused[1][1] == {"bm25": 1, "dense": 3}
    assert fused[1][0] == pytest.approx(1 / 61 + 1 / 63)


@pytest.mark.parametrize(
    ("ident", "parts"),
    [
        ("getHTTPResponse", ["get", "http", "response"]),
        ("user_id", ["user", "id"]),
        ("parseV2", ["parse", "v", "2"]),
    ],
)
def test_split_identifier(ident: str, parts: list[str]) -> None:
    assert split_identifier(ident) == parts


def test_query_terms_drop_stopwords_and_keep_compound_identifiers() -> None:
    terms = query_terms("where is getUserById called")
    assert "getuserbyid" in terms and "user" in terms and "where" not in terms


def test_identifier_detection() -> None:
    assert looks_like_identifier("Flask.wsgi_app")
    assert not looks_like_identifier("how does routing work")
