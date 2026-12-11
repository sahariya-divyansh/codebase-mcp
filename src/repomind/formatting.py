"""Render results as compact Markdown.

Tool output lands in the model's context window, so every response is budgeted: long chunks are
trimmed, and locations are always ``path:line`` so the agent can follow up precisely.
"""

from __future__ import annotations

import re

from repomind.context import TaskContext
from repomind.graph import CallSite
from repomind.retrieval import Hit
from repomind.store import SymbolRow

MAX_LINES_PER_HIT = 60


def _fence(lang: str) -> str:
    return {"tsx": "tsx", "typescript": "ts", "javascript": "js"}.get(lang, lang)


def _trim(code: str, max_lines: int) -> str:
    lines = code.splitlines()
    if len(lines) <= max_lines:
        return code
    head = lines[: max_lines - 5]
    return "\n".join(
        [*head, f"    ... ({len(lines) - len(head) - 3} lines omitted) ...", *lines[-3:]]
    )


def format_hits(query: str, hits: list[Hit]) -> str:
    if not hits:
        return f"No results for `{query}`. Try different wording, or check `index_status`."
    out = [f"Found {len(hits)} results for `{query}`:\n"]
    for i, h in enumerate(hits, 1):
        c = h.chunk
        where = f" — in `{c.scope}`" if c.scope else ""
        via = ", ".join(f"{k}#{v}" if v else k for k, v in h.sources.items())
        out.append(f"### {i}. {c.path}:{c.start_line}-{c.end_line}{where}")
        out.append(f"<sub>matched by {via}</sub>\n")
        out.append(f"```{_fence(c.language)}\n{_trim(c.content, MAX_LINES_PER_HIT)}\n```")
    return "\n".join(out)


def format_symbols(name: str, symbols: list[SymbolRow]) -> str:
    if not symbols:
        return f"No symbol named `{name}`. `search_code` can find it by description instead."
    out = [f"{len(symbols)} definition(s) for `{name}`:\n"]
    for s in symbols:
        doc = s.docstring.splitlines()[0] if s.docstring else ""
        out.append(f"- **{s.qualname}** ({s.kind}) — `{s.path}:{s.start_line}-{s.end_line}`")
        out.append(f"  `{s.signature}`" + (f"\n  {doc}" if doc else ""))
    return "\n".join(out)


def format_context(
    sym: SymbolRow, source: str, lang: str, callers: list[CallSite], callees: list[SymbolRow]
) -> str:
    out = [
        f"## {sym.qualname} ({sym.kind}) — `{sym.path}:{sym.start_line}-{sym.end_line}`\n",
        f"```{_fence(lang)}\n{_trim(source, 80)}\n```\n",
    ]
    out.append(f"### Called from ({len(callers)})")
    if callers:
        out.extend(f"- `{c.path}:{c.line}` in `{c.caller or '<module>'}`" for c in callers)
    else:
        out.append("- no call sites found (entry point, dynamic dispatch, or unused)")
    out.append(f"\n### Calls ({len(callees)})")
    if callees:
        out.extend(
            f"- **{t.qualname}** — `{t.path}:{t.start_line}` `{t.signature}`" for t in callees[:25]
        )
    else:
        out.append("- no calls into indexed code")
    return "\n".join(out)


def format_task_context(ctx: TaskContext) -> str:
    """Render a task brief: where to look, what is known, then the code itself."""
    if not ctx.items:
        return (
            f"No code found for `{ctx.task}`. Check `index_status`, or try `search_code` with "
            "different wording."
        )
    detail_counts: dict[str, int] = {}
    for item in ctx.items:
        detail_counts[item.detail] = detail_counts.get(item.detail, 0) + 1
    shown = ", ".join(f"{n} {level}" for level, n in detail_counts.items())

    out = [f"# Task context: {ctx.task}\n"]
    out.append("## Where to look\n")
    out.extend(f"{i}. `{path}`" for i, (path, _) in enumerate(ctx.files, 1))
    if ctx.notes:
        out.append("\n## Known about this repository\n")
        out.extend(
            f"- {note.text}" + (f" _({note.scope})_" if note.scope != "repo" else "")
            for note in ctx.notes
        )
    out.append(
        f"\n<sub>{len(ctx.items)} sections ({shown}) · about {ctx.used_tokens} of "
        f"{ctx.budget} tokens · most relevant first and last</sub>\n"
    )
    out.append("## Code\n")
    for item in ctx.items:
        title = f"`{item.location}`"
        if item.qualname:
            title += f" — **{item.qualname}** ({item.kind})"
        out.append(f"### {title}")
        out.append(
            f"<sub>{item.reason}{'' if item.detail == 'full' else f' · {item.detail} only'}</sub>\n"
        )
        out.append(f"```\n{item.source}\n```")
    return "\n".join(out)


def format_table(columns: list[str], rows: list[tuple], limit: int) -> str:
    """Render query results as a Markdown table, with cells kept short."""
    if not columns:
        return "Query ran but returned no columns."
    if not rows:
        return "No rows matched."

    def cell(value: object) -> str:
        text = "" if value is None else str(value)
        text = re.sub(r"\s+", " ", text).strip()
        return (text[:117] + "...") if len(text) > 120 else (text or "—")

    out = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    out.extend("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)
    if len(rows) == limit:
        out.append(
            f"\n<sub>stopped at the {limit}-row limit; add LIMIT or aggregate to see more</sub>"
        )
    return "\n".join(out)
