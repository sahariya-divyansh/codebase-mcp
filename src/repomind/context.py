"""Assemble everything an agent needs for one task, inside a token budget.

Research on repository-level coding agents converges on a funnel rather than a flat search.
Agentless (Xia et al., 2024) localises to files, then to classes or functions, then to edit
locations, and beats agents that explore freely. CodeMonkeys (Ehrlich et al., Stanford, 2025)
likewise identifies relevant files first and then ranks them against each other. LocAgent (Chen
et al., ACL 2025) adds that an agent reads a codebase better when entities can be shown at
different levels of detail -- folded, preview, or full -- rather than dumped whole.

``build`` runs that funnel over the existing index:

1. hybrid search over chunks, aggregated into a ranking of *files*;
2. within the top files, resolve each hit to the symbol that contains it;
3. expand one hop along the call graph -- callees to understand the change, callers to see its
   blast radius -- which plain retrieval never surfaces;
4. pack into the budget, spending it on the best candidates: full source for those, then
   preview, then signature only;
5. order the result so the strongest evidence sits at the start and the second strongest at the
   end, because models attend least to the middle of a long context (Liu et al., TACL 2024).

Everything here is deterministic and local: no extra model calls.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from repomind.memory import relevant_notes
from repomind.retrieval import Hit, RetrievalConfig
from repomind.store import Note, SymbolRow
from repomind.text import estimate_tokens

if TYPE_CHECKING:  # avoids a circular import at runtime
    from repomind.workspace import Workspace

CANDIDATE_CHUNKS = 40
MAX_CHUNKS_PER_FILE = 6
EXPAND_FROM_TOP = 3
MAX_CALLEES = 4
MAX_CALLERS = 3
PREVIEW_LINES = 8
FULL_LINE_CAP = 120
# A class whose docstring matched is weaker evidence than the method that implements the
# behaviour, so container definitions are nudged below leaf definitions of similar score.
CONTAINER_KINDS = frozenset({"class", "interface", "struct", "trait", "enum", "impl", "module"})
CONTAINER_PENALTY = 0.75
# Tests describe behaviour, but a task like "fix X" is answered by the implementation. Tests stay
# eligible and often appear as supporting context; they just do not lead the file ranking.
TEST_PENALTY = 0.5
MAX_TEST_FILES = 1

FULL, PREVIEW, SIGNATURE = "full", "preview", "signature"

# score, path, symbol (None for module-level code), originating hit, why it is here
Unit = tuple[float, str, "SymbolRow | None", Hit, str]


@dataclass(frozen=True)
class ContextItem:
    path: str
    qualname: str | None
    kind: str
    start_line: int
    end_line: int
    score: float
    reason: str
    detail: str
    source: str

    @property
    def location(self) -> str:
        return f"{self.path}:{self.start_line}-{self.end_line}"


@dataclass
class TaskContext:
    task: str
    files: list[tuple[str, float]] = field(default_factory=list)
    items: list[ContextItem] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    budget: int = 0
    used_tokens: int = 0
    searched_chunks: int = 0


_TEST_PATH = re.compile(
    r"(^|/)(tests?|testing|__tests__|spec)(/|$)|(^|/)(test_[^/]+|[^/]+_test|[^/]+\.(test|spec))\.[a-z]+$"
)


def is_test_path(path: str) -> bool:
    return bool(_TEST_PATH.search(path))


def _rank_files(hits: list[Hit], max_files: int) -> list[tuple[str, float]]:
    """Aggregate chunk evidence into a file ranking.

    A file with several independent hits is more likely to be the right place than a file with
    one strong hit, so later hits contribute with diminishing weight rather than not at all.
    """
    per_file: dict[str, list[float]] = defaultdict(list)
    for hit in hits:
        per_file[hit.chunk.path].append(hit.score)
    scored = [
        (
            path,
            sum(score / (i + 1) for i, score in enumerate(sorted(scores, reverse=True)))
            * (TEST_PENALTY if is_test_path(path) else 1.0),
        )
        for path, scores in per_file.items()
    ]
    scored.sort(key=lambda item: item[1], reverse=True)

    kept: list[tuple[str, float]] = []
    tests = 0
    for path, score in scored:
        if is_test_path(path):
            if tests >= MAX_TEST_FILES:
                continue
            tests += 1
        kept.append((path, score))
        if len(kept) == max_files:
            break
    return kept


def _containing_symbol(symbols: list[SymbolRow], start: int, end: int) -> SymbolRow | None:
    """The definition that best accounts for a chunk's line range."""
    covering = [s for s in symbols if s.start_line <= start and s.end_line >= end]
    if covering:
        # Smallest enclosing definition, but prefer a whole function or class over a nested one.
        return min(covering, key=lambda s: s.end_line - s.start_line)
    inside = [s for s in symbols if s.start_line >= start and s.end_line <= end]
    if inside:
        return max(inside, key=lambda s: s.end_line - s.start_line)
    return None


class ContextBuilder:
    def __init__(self, workspace: Workspace) -> None:
        self.ws = workspace

    def build(
        self, task: str, budget: int = 6000, max_files: int = 5, position_aware: bool = True
    ) -> TaskContext:
        hits = self.ws.search(
            task, k=CANDIDATE_CHUNKS, config=RetrievalConfig(max_per_file=MAX_CHUNKS_PER_FILE)
        )
        context = TaskContext(task=task, budget=budget, searched_chunks=len(hits))
        if not hits:
            return context

        context.files = _rank_files(hits, max_files)
        keep = {path for path, _ in context.files}
        # The funnel is only real if the file stage constrains the symbol stage: a chunk in the
        # best-ranked file outranks an equally similar chunk in a weaker one.
        top_file = max((score for _, score in context.files), default=1.0) or 1.0
        file_weight = {path: score / top_file for path, score in context.files}

        # Stage 2: resolve chunk hits to the symbols that contain them.
        best: dict[tuple[str, str | None], tuple[float, SymbolRow | None, Hit]] = {}
        symbols_by_file = {path: self.ws.store.symbols_in_file(path) for path in keep}
        for hit in hits:
            if hit.chunk.path not in keep:
                continue
            symbol = _containing_symbol(
                symbols_by_file[hit.chunk.path], hit.chunk.start_line, hit.chunk.end_line
            )
            key = (hit.chunk.path, symbol.qualname if symbol else None)
            if key not in best or hit.score > best[key][0]:
                best[key] = (hit.score, symbol, hit)

        units: list[Unit] = [
            (
                score
                * file_weight.get(path_q[0], 0.0)
                * (CONTAINER_PENALTY if symbol and symbol.kind in CONTAINER_KINDS else 1.0),
                path_q[0],
                symbol,
                hit,
                "matches the task",
            )
            for path_q, (score, symbol, hit) in best.items()
        ]
        units.sort(key=lambda u: u[0], reverse=True)

        # Stage 3: one hop along the call graph from the strongest units.
        units.extend(self._expand(units[:EXPAND_FROM_TOP], {u[2].qualname for u in units if u[2]}))

        # Stage 4: spend the budget, best candidates first.
        context.notes = relevant_notes(self.ws.store, task, sorted(keep))
        spent = estimate_tokens("\n".join(n.text for n in context.notes)) + 80
        items: list[ContextItem] = []
        seen: set[tuple[str, int, int]] = set()
        for score, path, symbol, hit, reason in units:
            placed = self._place(path, symbol, hit, score, reason, budget - spent, seen)
            if placed is None:
                continue
            items.append(placed)
            seen.add((placed.path, placed.start_line, placed.end_line))
            spent += estimate_tokens(placed.source) + 24
            if spent >= budget:
                break

        context.used_tokens = spent
        if context.notes:
            self.ws.store.mark_note_used([n.id for n in context.notes])
        context.items = _position_aware(items) if position_aware else items
        return context

    def _expand(self, top: list[Unit], already: set[str]) -> list[Unit]:
        """Callees explain how the code works; callers show what a change would affect."""
        out: list[Unit] = []
        graph = self.ws.graph
        for score, _path, symbol, hit, _reason in top:
            if symbol is None:
                continue
            for callee in graph.callees(symbol)[:MAX_CALLEES]:
                if callee.qualname in already:
                    continue
                already.add(callee.qualname)
                out.append((score * 0.5, callee.path, callee, hit, f"called by {symbol.qualname}"))
            for site in graph.callers(symbol.name, MAX_CALLERS):
                for candidate in graph.defs.get((site.caller or "").split(".")[-1], [])[:1]:
                    if candidate.qualname in already:
                        continue
                    already.add(candidate.qualname)
                    out.append(
                        (score * 0.35, candidate.path, candidate, hit, f"calls {symbol.qualname}")
                    )
        return out

    def _place(
        self,
        path: str,
        symbol: SymbolRow | None,
        hit: Hit,
        score: float,
        reason: str,
        remaining: int,
        seen: set[tuple[str, int, int]],
    ) -> ContextItem | None:
        """Render one unit at the most detailed level that still fits."""
        if remaining <= 0:
            return None
        if symbol is None:
            start, end, kind, qualname = hit.chunk.start_line, hit.chunk.end_line, "code", None
        else:
            start, end, kind, qualname = (
                symbol.start_line,
                symbol.end_line,
                symbol.kind,
                symbol.qualname,
            )
        if (path, start, end) in seen:
            return None
        lines = self._lines(path)
        if lines is None:
            return None
        body = lines[start - 1 : end]

        for detail in (FULL, PREVIEW, SIGNATURE):
            source = self._render(detail, body, symbol)
            if source is None:
                continue
            if estimate_tokens(source) + 24 <= remaining:
                return ContextItem(
                    path,
                    qualname,
                    kind,
                    start,
                    start + len(source.splitlines()) - 1 if detail != FULL else end,
                    score,
                    reason,
                    detail,
                    source,
                )
        return None

    @staticmethod
    def _render(detail: str, body: list[str], symbol: SymbolRow | None) -> str | None:
        if detail == FULL:
            if len(body) > FULL_LINE_CAP:
                return None
            return "\n".join(body)
        if detail == PREVIEW:
            head = body[:PREVIEW_LINES]
            if len(body) <= PREVIEW_LINES:
                return "\n".join(head)
            return "\n".join([*head, "    # ... body omitted ..."])
        if symbol is not None:
            return symbol.signature
        return body[0] if body else None

    def _lines(self, path: str) -> list[str] | None:
        try:
            return (
                self.ws.resolve_path(path)
                .read_text(encoding="utf-8", errors="replace")
                .splitlines()
            )
        except (OSError, PermissionError):
            return None


def _position_aware(items: list[ContextItem]) -> list[ContextItem]:
    """Strongest evidence first, second strongest last, weakest in the middle.

    Language models recall information at the start and end of a long context far better than
    information buried in the middle (Liu et al., *Lost in the Middle*, TACL 2024). The ranking
    is unchanged -- each item still states its own relevance -- only the reading order is.
    """
    front: list[ContextItem] = []
    back: list[ContextItem] = []
    for i, item in enumerate(items):
        (front if i % 2 == 0 else back).append(item)
    return front + back[::-1]
