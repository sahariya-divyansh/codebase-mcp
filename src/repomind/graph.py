"""Symbol graph and PageRank-ranked repository map.

Files are nodes; an edge A -> B means code in A references a name defined in B. PageRank over
this graph surfaces the files the rest of the codebase depends on, and personalised PageRank
(seeded with files the agent cares about) surfaces what is structurally close to them. This is
the approach aider popularised for its repo map; we also expose the graph for caller/callee
navigation and as a weak prior during retrieval.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property

from repomind.pagerank import pagerank
from repomind.store import Store, SymbolRow
from repomind.text import estimate_tokens

# Names defined in many places (``get``, ``run``, ``__init__``) say little about dependencies.
_AMBIGUITY_LIMIT = 5
_MAP_KINDS = {"class", "interface", "struct", "trait", "enum", "type", "function", "method", "impl"}


@dataclass(frozen=True)
class CallSite:
    caller: str | None
    path: str
    line: int


class CodeGraph:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.symbols = store.all_symbols()
        self.defs: dict[str, list[SymbolRow]] = defaultdict(list)
        for sym in self.symbols:
            self.defs[sym.name].append(sym)
        self.nodes = sorted({s.path for s in self.symbols})
        self._node_set = set(self.nodes)
        self._global_rank: dict[str, float] | None = None

    @staticmethod
    def edge_weight(name: str, n_refs: int, n_defs: int) -> float:
        weight = math.sqrt(n_refs)
        if len(name) >= 8 and ("_" in name.strip("_") or any(c.isupper() for c in name[1:])):
            weight *= 3  # specific, compound identifiers carry real signal
        if name.startswith("_"):
            weight *= 0.3
        if n_defs > _AMBIGUITY_LIMIT:
            weight *= 0.1
        return weight

    @cached_property
    def edges(self) -> dict[tuple[str, str], float]:
        """File -> file edges, built lazily: only ranking needs them, not caller/callee lookup."""
        counts: dict[tuple[str, str], int] = defaultdict(int)
        for ref in self.store.all_references():
            if ref.name in self.defs:
                counts[(ref.path, ref.name)] += 1
        targets_for: dict[str, list[str]] = {}
        edges: dict[tuple[str, str], float] = defaultdict(float)
        for (src, name), n in counts.items():
            if src not in self._node_set:
                continue
            targets = targets_for.get(name)
            if targets is None:
                targets = sorted({s.path for s in self.defs[name]})
                targets_for[name] = targets
            weight = self.edge_weight(name, n, len(targets)) / len(targets)
            for dst in targets:
                if dst != src:
                    edges[(src, dst)] += weight
        return dict(edges)

    def rank_files(self, focus: list[str] | None = None) -> dict[str, float]:
        seeds = [f for f in (focus or []) if f in self._node_set]
        if not seeds and self._global_rank is not None:
            return self._global_rank
        personalization = {s: 1.0 for s in seeds} if seeds else None
        ranks = pagerank(self.edges, self.nodes, personalization)  # type: ignore[arg-type]
        if not seeds:
            self._global_rank = ranks  # type: ignore[assignment]
        return ranks  # type: ignore[return-value]

    # -- navigation ---------------------------------------------------------------------------

    def callers(self, name: str, limit: int = 30) -> list[CallSite]:
        return [CallSite(r.scope, r.path, r.line) for r in self.store.references_to(name, limit)]

    def callees(self, sym: SymbolRow) -> list[SymbolRow]:
        seen: set[str] = set()
        out: list[SymbolRow] = []
        for ref in self.store.references_from(sym.path, sym.qualname):
            candidates = self.defs.get(ref.name, [])
            # Prefer a definition in the same file: the most likely binding without type info.
            local = [c for c in candidates if c.path == sym.path]
            for target in (local or candidates)[:3]:
                key = f"{target.path}:{target.qualname}"
                if key not in seen and target.qualname != sym.qualname:
                    seen.add(key)
                    out.append(target)
        return out

    # -- repo map -----------------------------------------------------------------------------

    def repo_map(self, max_tokens: int = 1500, focus: list[str] | None = None) -> str:
        """Rank individual definitions, then keep as many as fit in ``max_tokens``.

        A symbol scores ``file_rank * (1 + log(1 + inbound references))``, so a heavily used
        function in a central file beats a private helper in the same file.
        """
        ranks = self.rank_files(focus)
        if not ranks:
            return "(index is empty)"
        inbound: dict[str, int] = defaultdict(int)
        for ref in self.store.all_references():
            inbound[ref.name] += 1
        candidates = [
            s for s in self.symbols if s.kind in _MAP_KINDS and not s.name.startswith("_")
        ]
        scored = sorted(
            candidates,
            key=lambda s: ranks.get(s.path, 0.0) * (1 + math.log1p(inbound.get(s.name, 0))),
            reverse=True,
        )
        lo, hi, best = 1, len(scored), ""
        while lo <= hi:
            mid = (lo + hi) // 2
            text = self._render(scored[:mid], ranks)
            if estimate_tokens(text) <= max_tokens:
                best, lo = text, mid + 1
            else:
                hi = mid - 1
        return best or self._render(scored[:1], ranks)

    @staticmethod
    def _render(symbols: list[SymbolRow], ranks: dict[str, float]) -> str:
        by_file: dict[str, list[SymbolRow]] = defaultdict(list)
        for sym in symbols:
            by_file[sym.path].append(sym)
        lines: list[str] = []
        for path in sorted(by_file, key=lambda p: ranks.get(p, 0.0), reverse=True):
            lines.append(f"{path}:")
            shown = {s.qualname for s in by_file[path]}
            for sym in sorted(by_file[path], key=lambda s: s.start_line):
                parent = sym.qualname.rsplit(".", 1)[0] if "." in sym.qualname else None
                if parent and parent not in shown:
                    lines.append(f"{'  ' * (parent.count('.') + 1)}{parent}:")
                    shown.add(parent)
                sig = sym.signature if len(sym.signature) <= 110 else sym.signature[:107] + "..."
                lines.append(f"{'  ' * (sym.qualname.count('.') + 1)}{sig}  [L{sym.start_line}]")
        return "\n".join(lines)
