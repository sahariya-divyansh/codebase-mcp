from __future__ import annotations

from repomind.context import _position_aware, is_test_path
from repomind.memory import remember
from repomind.workspace import Workspace


def names(ctx) -> list[str]:
    return [item.qualname or item.path for item in ctx.items]


def test_the_implementation_leads_the_file_ranking(workspace: Workspace) -> None:
    ctx = workspace.task_context("passwords must be hashed before they are stored", budget=3000)
    assert ctx.files
    assert ctx.files[0][0] == "api/users.py"


def test_context_contains_the_relevant_symbol(workspace: Workspace) -> None:
    ctx = workspace.task_context("hash the password before storing a new user", budget=3000)
    assert any("hash_password" in n or "create_user" in n for n in names(ctx))


def test_call_graph_adds_neighbours_that_search_alone_would_miss(workspace: Workspace) -> None:
    ctx = workspace.task_context("creating a user writes a row with a hashed password", budget=6000)
    reasons = {item.reason for item in ctx.items}
    assert any(r.startswith(("called by", "calls")) for r in reasons), reasons


def test_budget_is_respected_and_detail_degrades(workspace: Workspace) -> None:
    small = workspace.task_context("user service and database access", budget=600)
    large = workspace.task_context("user service and database access", budget=8000)
    assert small.used_tokens <= 600
    assert len(small.items) <= len(large.items)
    assert sum(1 for i in small.items if i.detail == "full") <= sum(
        1 for i in large.items if i.detail == "full"
    )


def test_every_item_cites_a_real_line_range(workspace: Workspace) -> None:
    ctx = workspace.task_context("token bucket rate limiting", budget=4000)
    assert ctx.items
    for item in ctx.items:
        lines = (workspace.root / item.path).read_text().splitlines()
        assert 1 <= item.start_line <= len(lines)
        assert item.source.strip()


def test_remembered_facts_come_back_in_task_context(workspace: Workspace) -> None:
    remember(workspace.store, "Passwords are salted with a per-deployment pepper.", scope="repo")
    ctx = workspace.task_context("change how passwords are hashed", budget=3000)
    assert any("pepper" in note.text for note in ctx.notes)


def test_unknown_task_returns_empty_context_not_an_error(workspace: Workspace) -> None:
    ctx = workspace.task_context("quantum teleportation of kubernetes manifests", budget=500)
    assert ctx.used_tokens <= 500


def test_position_aware_order_puts_best_first_and_second_best_last() -> None:
    items = [f"rank{i}" for i in range(1, 6)]
    assert _position_aware(items) == ["rank1", "rank3", "rank5", "rank4", "rank2"]


def test_position_aware_order_is_a_permutation() -> None:
    items = list(range(9))
    assert sorted(_position_aware(items)) == items


def test_test_paths_are_recognised_across_conventions() -> None:
    assert is_test_path("tests/test_basic.py")
    assert is_test_path("src/app/__tests__/button.spec.ts")
    assert is_test_path("pkg/service_test.go")
    assert not is_test_path("src/flask/testing.py")
    assert not is_test_path("src/contest/latest.py")


def test_truncated_sections_still_cite_the_whole_definition(workspace: Workspace) -> None:
    """A preview shows part of a function; the line range must still be the function's own,
    so an agent that opens the file lands on the right place."""
    ctx = workspace.task_context("user service and database access", budget=180)
    partial = [i for i in ctx.items if i.detail != "full" and i.qualname]
    assert partial, "expected at least one truncated section at this budget"
    for item in partial:
        assert item.source.count("\n") < item.end_line - item.start_line
        symbol = {s.qualname: s for s in workspace.store.symbols_in_file(item.path)}[item.qualname]
        assert (item.start_line, item.end_line) == (symbol.start_line, symbol.end_line)


def test_detail_level_degrades_as_the_budget_shrinks(workspace: Workspace) -> None:
    levels = {
        budget: [i.detail for i in workspace.task_context("user service", budget=budget).items]
        for budget in (120, 250, 700)
    }
    assert levels[120] and levels[120][0] in ("signature", "preview")
    assert "full" in levels[700]
