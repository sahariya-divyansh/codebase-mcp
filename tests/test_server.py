"""End-to-end: drive the real MCP server through the SDK's in-memory client."""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp.client.client import Client

from repomind import server


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REPOMIND_EMBEDDER", "hashing")
    monkeypatch.delenv("REPOMIND_DB", raising=False)
    server._workspaces.clear()
    server._active = None


def text(result) -> str:
    return result.content[0].text


@pytest.mark.anyio
async def test_tools_are_listed_with_read_only_hints() -> None:
    async with Client(server.mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert {
        "index_repository",
        "search_code",
        "find_symbol",
        "symbol_context",
        "repo_map",
        "read_code",
    } <= set(tools)
    assert tools["search_code"].annotations.read_only_hint is True
    assert tools["index_repository"].annotations.read_only_hint is False


@pytest.mark.anyio
async def test_full_agent_workflow(repo: Path) -> None:
    async with Client(server.mcp) as client:
        out = text(await client.call_tool("index_repository", {"path": str(repo)}))
        assert "6 added" in out

        out = text(
            await client.call_tool("search_code", {"query": "hash the password before storing"})
        )
        assert "api/users.py" in out

        out = text(await client.call_tool("symbol_context", {"name": "hash_password"}))
        assert "UserService.create_user" in out

        out = text(await client.call_tool("find_symbol", {"name": "TokenBucket.try_acquire"}))
        assert "core/lib.rs" in out

        out = text(
            await client.call_tool(
                "read_code", {"path": "svc/cache.go", "start_line": 1, "end_line": 3}
            )
        )
        assert "package svc" in out

        out = text(await client.call_tool("repo_map", {"max_tokens": 300}))
        assert "UserService" in out or "AuthStore" in out


@pytest.mark.anyio
async def test_querying_before_indexing_gives_actionable_error(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("REPOMIND_ROOT", str(tmp_path))
    async with Client(server.mcp) as client:
        result = await client.call_tool("search_code", {"query": "anything"})
    assert result.is_error
    assert "index_repository" in text(result)


@pytest.mark.anyio
async def test_read_code_blocks_path_traversal(repo: Path) -> None:
    async with Client(server.mcp) as client:
        await client.call_tool("index_repository", {"path": str(repo)})
        result = await client.call_tool("read_code", {"path": "../../../etc/passwd"})
    assert result.is_error


@pytest.mark.anyio
async def test_task_context_tool_returns_a_budgeted_brief(repo: Path) -> None:
    async with Client(server.mcp) as client:
        await client.call_tool("index_repository", {"path": str(repo)})
        out = text(
            await client.call_tool(
                "get_task_context",
                {"task": "hash passwords before storing a user", "token_budget": 1500},
            )
        )
    assert "## Where to look" in out and "api/users.py" in out
    assert len(out) // 4 <= 1500 * 1.3


@pytest.mark.anyio
async def test_query_index_answers_a_question_retrieval_cannot(repo: Path) -> None:
    async with Client(server.mcp) as client:
        await client.call_tool("index_repository", {"path": str(repo)})
        out = text(
            await client.call_tool(
                "query_index",
                {
                    "sql": "SELECT language, count(*) AS files FROM files GROUP BY language ORDER BY files DESC"
                },
            )
        )
    assert "| language | files |" in out
    assert "python" in out


@pytest.mark.anyio
async def test_query_index_refuses_writes(repo: Path) -> None:
    async with Client(server.mcp) as client:
        await client.call_tool("index_repository", {"path": str(repo)})
        result = await client.call_tool("query_index", {"sql": "DELETE FROM files"})
        assert result.is_error
        still_there = text(
            await client.call_tool("query_index", {"sql": "SELECT count(*) AS n FROM files"})
        )
    assert "| 6 |" in still_there


@pytest.mark.anyio
async def test_remember_then_recall_through_task_context(repo: Path) -> None:
    async with Client(server.mcp) as client:
        await client.call_tool("index_repository", {"path": str(repo)})
        saved = text(
            await client.call_tool(
                "remember",
                {
                    "fact": "The cache TTL is deliberately short because upstream data changes hourly.",
                    "scope": "svc/cache.go",
                },
            )
        )
        assert "Saved note" in saved
        brief = text(
            await client.call_tool(
                "get_task_context",
                {"task": "why does the cache expire entries so quickly", "token_budget": 1500},
            )
        )
    assert "upstream data changes hourly" in brief
    assert (repo / ".repomind" / "NOTES.md").exists()
