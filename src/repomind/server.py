"""MCP server exposing the index as a small set of workflow-level tools.

Design notes:
* Few tools, each answering a question an agent actually asks ("where is X handled?", "what
  breaks if I change Y?"), rather than one tool per table.
* Responses are Markdown with ``path:line`` anchors and hard size limits.
* All tools are read-only except ``index_repository``, which only writes to ``.repomind/``.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Annotated

import anyio
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from repomind import __version__
from repomind.config import Settings
from repomind.formatting import format_context, format_hits, format_symbols
from repomind.workspace import Workspace

log = logging.getLogger(__name__)

INSTRUCTIONS = """\
repomind indexes a code repository and answers questions about it.
Typical flow: call `index_repository` once (it is incremental, so re-running is cheap), then
`repo_map` for an overview, `search_code` to find code by meaning or keyword, `find_symbol` for
an exact definition, and `symbol_context` to see callers and callees before changing something.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)

mcp = MCPServer(name="repomind", version=__version__, instructions=INSTRUCTIONS)

_workspaces: dict[Path, Workspace] = {}
_active: Path | None = None


def _workspace(path: str | None = None) -> Workspace:
    global _active
    if path:
        root = Path(path).expanduser().resolve()
    elif _active is not None:
        root = _active
    else:
        root = Path(os.environ.get("REPOMIND_ROOT", os.getcwd())).resolve()
    if root not in _workspaces:
        _workspaces[root] = Workspace(root, Settings())
    _active = root
    return _workspaces[root]


def _safe_path(ws: Workspace, rel: str) -> Path:
    try:
        return ws.resolve_path(rel)
    except PermissionError as exc:
        raise ToolError(str(exc)) from exc


def _require_index(ws: Workspace) -> None:
    if not ws.is_indexed:
        raise ToolError(f"{ws.root} is not indexed yet. Call `index_repository` first.")


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True)
)
async def index_repository(
    ctx: Context,
    path: Annotated[
        str, Field(description="Absolute path to the repository root. Defaults to the current one.")
    ] = "",
) -> str:
    """Build or refresh the index for a repository. Only changed files are re-processed."""
    try:
        ws = _workspace(path or None)
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from exc

    def progress(done: int, total: int, message: str) -> None:
        anyio.from_thread.run(ctx.report_progress, done, total, message)

    report = await anyio.to_thread.run_sync(lambda: ws.index(progress))
    stats = ws.store.stats()
    langs = ", ".join(f"{k} ({v})" for k, v in stats["languages"].items())
    return (
        f"Indexed `{ws.root}`. {report.summary()}\n"
        f"Totals: {stats['files']} files, {stats['chunks']} chunks, {stats['symbols']} symbols. "
        f"Languages: {langs or 'none'}. Embedder: {ws.embedder.name}."
    )


@mcp.tool(annotations=READ_ONLY)
def search_code(
    query: Annotated[
        str,
        Field(
            description="Natural language or identifiers, e.g. 'where are sessions signed' or 'wsgi_app'."
        ),
    ],
    limit: Annotated[int, Field(ge=1, le=25)] = 8,
    path_glob: Annotated[
        str | None, Field(description="Restrict to paths, e.g. 'src/api/**'.")
    ] = None,
    language: Annotated[
        str | None, Field(description="python, typescript, tsx, javascript, go, rust or java.")
    ] = None,
) -> str:
    """Find relevant code using hybrid keyword + semantic search over syntax-aware chunks."""
    ws = _workspace()
    _require_index(ws)
    return format_hits(query, ws.search(query, k=limit, path_glob=path_glob, language=language))


@mcp.tool(annotations=READ_ONLY)
def find_symbol(
    name: Annotated[
        str, Field(description="Function, class or method name; 'Class.method' narrows it down.")
    ],
) -> str:
    """Locate where a symbol is defined, with its signature and docstring summary."""
    ws = _workspace()
    _require_index(ws)
    leaf = name.rsplit(".", 1)[-1]
    symbols = [
        s for s in ws.store.find_symbols(leaf) if "." not in name or s.qualname.endswith(name)
    ]
    return format_symbols(name, symbols)


@mcp.tool(annotations=READ_ONLY)
def symbol_context(
    name: Annotated[
        str, Field(description="Symbol to inspect; use 'Class.method' when the name is ambiguous.")
    ],
) -> str:
    """Show a symbol's source plus who calls it and what it calls. Use before modifying code."""
    ws = _workspace()
    _require_index(ws)
    leaf = name.rsplit(".", 1)[-1]
    matches = [
        s for s in ws.store.find_symbols(leaf) if s.name == leaf and s.qualname.endswith(name)
    ]
    if not matches:
        return format_symbols(name, ws.store.find_symbols(leaf))
    sym = matches[0]
    lines = _safe_path(ws, sym.path).read_text(encoding="utf-8", errors="replace").splitlines()
    source = "\n".join(lines[sym.start_line - 1 : sym.end_line])
    lang = ws.store.chunks(ws.store.chunks_covering(sym.path, sym.start_line, 1))
    language = next(iter(lang.values())).language if lang else ""
    note = (
        f"\n\n_{len(matches) - 1} other definition(s) share this name; pass a qualified name to pick one._"
        if len(matches) > 1
        else ""
    )
    return (
        format_context(sym, source, language, ws.graph.callers(sym.name), ws.graph.callees(sym))
        + note
    )


@mcp.tool(annotations=READ_ONLY)
def repo_map(
    focus_paths: Annotated[
        list[str] | None, Field(description="Files to centre the map on (personalised PageRank).")
    ] = None,
    max_tokens: Annotated[int, Field(ge=200, le=8000)] = 1500,
) -> str:
    """Overview of the most important files and their definitions, ranked by how much the rest of the code depends on them."""
    ws = _workspace()
    _require_index(ws)
    return ws.graph.repo_map(max_tokens=max_tokens, focus=focus_paths)


@mcp.tool(annotations=READ_ONLY)
def read_code(
    path: Annotated[str, Field(description="Path relative to the repository root.")],
    start_line: Annotated[int, Field(ge=1)] = 1,
    end_line: Annotated[int | None, Field(ge=1)] = None,
) -> str:
    """Read a line range from a file in the indexed repository (at most 400 lines)."""
    ws = _workspace()
    file = _safe_path(ws, path)
    if not file.is_file():
        return f"No such file: `{path}`"
    lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
    end = min(end_line or len(lines), start_line + 399, len(lines))
    body = "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(start_line, end + 1))
    return f"`{path}` lines {start_line}-{end} of {len(lines)}:\n```\n{body}\n```"


@mcp.tool(annotations=READ_ONLY)
def index_status() -> str:
    """Report what is indexed: repository root, counts, languages, embedder and last index time."""
    ws = _workspace()
    s = ws.store.stats()
    return (
        f"Root: `{ws.root}`\nIndexed at: {ws.store.get_meta('indexed_at') or 'never'}\n"
        f"Files: {s['files']}, chunks: {s['chunks']}, symbols: {s['symbols']}, references: {s['references']}\n"
        f"Languages: {s['languages']}\nEmbedder: {ws.store.get_meta('embedder') or 'n/a'}"
    )


@mcp.resource(
    "repomind://repo-map",
    name="repo-map",
    mime_type="text/markdown",
    description="PageRank-ranked map of the active repository.",
)
def repo_map_resource() -> str:
    ws = _workspace()
    return ws.graph.repo_map() if ws.is_indexed else "Repository not indexed yet."


@mcp.prompt(name="onboard", description="Explain the architecture of the indexed codebase.")
def onboard_prompt() -> str:
    return (
        "Give me an architecture overview of this repository. Start with `repo_map`, open the two "
        "or three most central files with `symbol_context` or `read_code`, then explain the main "
        "components, how a request or command flows through them, and where to start reading."
    )


@mcp.prompt(name="trace_feature", description="Trace how a feature is implemented end to end.")
def trace_feature_prompt(feature: str) -> str:
    return (
        f"Trace how '{feature}' is implemented. Use `search_code` to find the entry points, then "
        "follow `symbol_context` through callers and callees. Cite every claim as path:line, and "
        "finish with a short list of the files someone would need to change to modify it."
    )


def run(transport: str = "stdio", host: str = "127.0.0.1", port: int = 8765) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if transport == "stdio":
        mcp.run("stdio")
    else:
        mcp.run("streamable-http", host=host, port=port)
