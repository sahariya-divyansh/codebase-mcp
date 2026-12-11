"""Hybrid retrieval: BM25 + dense vectors + exact symbol hits, fused with RRF.

Why three retrievers:
* BM25 finds exact identifiers and error strings that embeddings blur.
* Dense vectors find code by intent ("where do we retry failed requests") when words differ.
* Symbol lookup answers "show me ``Flask.wsgi_app``" with the definition itself.

Reciprocal Rank Fusion (Cormack et al., 2009) combines ranks, not raw scores, so it needs no
calibration between BM25 and cosine similarity. A small PageRank prior then nudges ties toward
central files, and an optional cross-encoder reranks the head of the list.
"""

from __future__ import annotations

import fnmatch
import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from repomind.embeddings import Embedder, Reranker
from repomind.graph import CodeGraph
from repomind.store import ChunkRow, Store
from repomind.text import looks_like_identifier, query_terms

RRF_K = 60
CANDIDATES = 60


@dataclass(frozen=True)
class RetrievalConfig:
    use_bm25: bool = True
    use_dense: bool = True
    use_symbols: bool = True
    # Off by default: on the Flask benchmark the prior helped some queries and hurt more
    # (see docs/DESIGN.md). The graph still powers repo_map and caller/callee navigation.
    graph_weight: float = 0.0
    max_per_file: int = 3


@dataclass
class Hit:
    chunk: ChunkRow
    score: float
    sources: dict[str, int] = field(default_factory=dict)  # retriever -> 1-based rank


def rrf(rankings: dict[str, list[int]], k: int = RRF_K) -> dict[int, tuple[float, dict[str, int]]]:
    fused: dict[int, tuple[float, dict[str, int]]] = {}
    for source, ids in rankings.items():
        for rank, cid in enumerate(ids, 1):
            score, seen = fused.get(cid, (0.0, {}))
            seen[source] = rank
            fused[cid] = (score + 1.0 / (k + rank), seen)
    return fused


class Retriever:
    def __init__(
        self,
        store: Store,
        embedder: Embedder,
        reranker: Reranker | None = None,
        graph: CodeGraph | None = None,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.reranker = reranker
        self.graph = graph

    def _dense(self, query: str, limit: int) -> list[int]:
        """Exact cosine search over chunk vectors.

        Exact rather than approximate on purpose: at 17k chunks the full scan takes about 3 ms,
        while embedding the query takes about 30 ms, so the scan is not the bottleneck worth
        approximating. ``eval/experiments/two_stage_search.py`` has the measurements.
        """
        ids, mat = self.store.vector_matrix(self.embedder.name)
        if len(ids) == 0:
            return []
        q = self.embedder.embed_query(query)
        q = q / (np.linalg.norm(q) or 1.0)
        sims = mat @ q
        top = np.argsort(-sims)[:limit]
        return [int(ids[i]) for i in top if sims[i] > 0]

    def _symbol_hits(self, query: str) -> list[int]:
        """Chunks defining identifiers that appear verbatim in the query (``Flask.wsgi_app``)."""
        tokens = query.replace("(", " ").replace(")", " ").replace("`", " ").split()
        names = [t.strip(",;:?") for t in tokens]
        # Only compound or dotted identifiers: plain words like "request" are left to BM25.
        names = [
            n
            for n in names
            if looks_like_identifier(n) and ("." in n or "_" in n or n[1:] != n[1:].lower())
        ]
        chunk_ids: list[int] = []
        for name in dict.fromkeys(names):
            leaf = name.rsplit(".", 1)[-1]
            for sym in self.store.find_symbols(leaf, limit=5):
                if sym.name != leaf or ("." in name and not sym.qualname.endswith(name)):
                    continue
                for cid in self.store.chunks_covering(sym.path, sym.start_line):
                    if cid not in chunk_ids:
                        chunk_ids.append(cid)
        return chunk_ids

    def search(
        self,
        query: str,
        k: int = 8,
        path_glob: str | None = None,
        language: str | None = None,
        config: RetrievalConfig | None = None,
    ) -> list[Hit]:
        cfg = config or RetrievalConfig()
        terms = query_terms(query)
        rankings: dict[str, list[int]] = {}
        if cfg.use_bm25:
            rankings["bm25"] = [cid for cid, _ in self.store.bm25(terms, CANDIDATES)]
        if cfg.use_dense:
            rankings["dense"] = self._dense(query, CANDIDATES)
        if cfg.use_symbols:
            rankings["symbol"] = self._symbol_hits(query)

        fused = rrf(rankings)
        rows = self.store.chunks(list(fused))
        hits = [Hit(rows[cid], score, src) for cid, (score, src) in fused.items() if cid in rows]
        hits = [h for h in hits if _passes(h.chunk, path_glob, language)]

        if self.graph is not None and cfg.graph_weight > 0 and hits:
            ranks = self.graph.rank_files()
            top = max(ranks.values(), default=0.0) or 1.0
            for h in hits:
                prior = math.sqrt(ranks.get(h.chunk.path, 0.0) / top)
                h.score *= 1.0 + cfg.graph_weight * prior

        hits.sort(key=lambda h: h.score, reverse=True)

        if self.reranker is not None and hits:
            head = hits[:20]
            scores = self.reranker.score(
                query, [f"{h.chunk.header}\n{h.chunk.content}" for h in head]
            )
            for h, s in zip(head, scores, strict=False):
                h.score = s
                h.sources["rerank"] = 0
            head.sort(key=lambda h: h.score, reverse=True)
            hits = head + hits[20:]

        return _diversify(hits, k, cfg.max_per_file)


def _passes(chunk: ChunkRow, path_glob: str | None, language: str | None) -> bool:
    if language and chunk.language != language.lower():
        return False
    return not (path_glob and not fnmatch.fnmatch(chunk.path, path_glob))


def _diversify(hits: list[Hit], k: int, max_per_file: int) -> list[Hit]:
    """Cap chunks per file so one large file cannot crowd out the rest of the codebase."""
    per_file: dict[str, int] = defaultdict(int)
    out: list[Hit] = []
    for h in hits:
        if per_file[h.chunk.path] >= max_per_file:
            continue
        per_file[h.chunk.path] += 1
        out.append(h)
        if len(out) == k:
            break
    return out
