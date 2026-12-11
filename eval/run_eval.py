"""Retrieval benchmark: chunking strategy x retriever ablation.

Each query lists the symbols ("path::qualname") a developer would want to see. A retrieved chunk
counts as relevant when its line range overlaps one of those definitions.

Metrics (top 10):
  Hit@1    first result is relevant
  Recall@5 at least one relevant chunk in the top 5
  MRR      mean reciprocal rank of the first relevant chunk
  nDCG@10  binary gains, counting each relevant symbol once

Usage:
  python eval/run_eval.py --repo path/to/flask/src --queries eval/flask_queries.jsonl
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from repomind.config import Settings
from repomind.retrieval import RetrievalConfig
from repomind.workspace import Workspace

K = 10


@dataclass
class Query:
    text: str
    relevant: list[str]


@dataclass
class Result:
    name: str
    hit1: float
    recall5: float
    mrr: float
    ndcg: float
    p50_ms: float


def load_queries(path: Path) -> list[Query]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [Query(r["query"], r["relevant"]) for r in rows]


def evaluate(ws: Workspace, queries: list[Query], cfg: RetrievalConfig, name: str) -> Result:
    spans: dict[str, tuple[str, int, int]] = {}
    for sym in ws.store.all_symbols():
        spans[f"{sym.path}::{sym.qualname}"] = (sym.path, sym.start_line, sym.end_line)

    hit1, rec5, rr, ndcgs, latencies = [], [], [], [], []
    for q in queries:
        targets = [spans[t] for t in q.relevant if t in spans]
        started = time.perf_counter()
        hits = ws.search(q.text, k=K, config=cfg)
        latencies.append((time.perf_counter() - started) * 1000)

        matched: list[int | None] = []  # index of the target each hit covers, if any
        for h in hits:
            c = h.chunk
            idx = next(
                (
                    i
                    for i, (p, s, e) in enumerate(targets)
                    if p == c.path and c.start_line <= e and c.end_line >= s
                ),
                None,
            )
            matched.append(idx)

        first = next((rank for rank, m in enumerate(matched, 1) if m is not None), None)
        hit1.append(1.0 if first == 1 else 0.0)
        rec5.append(1.0 if first is not None and first <= 5 else 0.0)
        rr.append(1.0 / first if first else 0.0)

        seen: set[int] = set()
        dcg = 0.0
        for rank, m in enumerate(matched, 1):
            if m is not None and m not in seen:
                seen.add(m)
                dcg += 1.0 / math.log2(rank + 1)
        ideal = sum(1.0 / math.log2(r + 1) for r in range(1, min(len(targets), K) + 1)) or 1.0
        ndcgs.append(dcg / ideal)

    mean = statistics.fmean
    return Result(name, mean(hit1), mean(rec5), mean(rr), mean(ndcgs), statistics.median(latencies))


def build(repo: Path, chunker: str, db_dir: Path, embedder: str) -> Workspace:
    os.environ["REPOMIND_DB"] = str(db_dir / f"{chunker}.sqlite3")
    settings = Settings(chunker=chunker, embedder=embedder)
    ws = Workspace(repo, settings)
    ws.index()
    return ws


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--queries", type=Path, default=Path(__file__).with_name("flask_queries.jsonl"))
    ap.add_argument("--embedder", default="auto", help="auto | hashing | fastembed")
    ap.add_argument("--out", type=Path, default=None, help="write a Markdown report here")
    args = ap.parse_args()

    queries = load_queries(args.queries)
    plans = [
        ("lines", "BM25", RetrievalConfig(use_dense=False, use_symbols=False, graph_weight=0)),
        ("lines", "Dense", RetrievalConfig(use_bm25=False, use_symbols=False, graph_weight=0)),
        ("lines", "BM25 + Dense (RRF)", RetrievalConfig(use_symbols=False, graph_weight=0)),
        ("cast", "BM25", RetrievalConfig(use_dense=False, use_symbols=False, graph_weight=0)),
        ("cast", "Dense", RetrievalConfig(use_bm25=False, use_symbols=False, graph_weight=0)),
        ("cast", "BM25 + Dense (RRF)", RetrievalConfig(use_symbols=False, graph_weight=0)),
        ("cast", "+ symbol lookup (default)", RetrievalConfig()),
        ("cast", "+ PageRank prior", RetrievalConfig(graph_weight=0.1)),
    ]
    results: list[tuple[str, Result]] = []
    with tempfile.TemporaryDirectory() as tmp:
        workspaces = {c: build(args.repo, c, Path(tmp), args.embedder) for c in ("lines", "cast")}
        embedder_name = workspaces["cast"].embedder.name
        for chunker, label, cfg in plans:
            results.append((chunker, evaluate(workspaces[chunker], queries, cfg, label)))

    corpus = "/".join(args.repo.resolve().parts[-2:])
    header = (
        f"Corpus: `{corpus}` · {len(queries)} queries · embedder: `{embedder_name}`\n\n"
        "| Chunking | Retrieval | Hit@1 | Recall@5 | MRR | nDCG@10 | p50 latency |\n"
        "|---|---|---:|---:|---:|---:|---:|"
    )
    rows = [
        f"| {'AST (cAST)' if c == 'cast' else 'Fixed 40 lines'} | {r.name} | {r.hit1:.3f} | {r.recall5:.3f} "
        f"| {r.mrr:.3f} | {r.ndcg:.3f} | {r.p50_ms:.1f} ms |"
        for c, r in results
    ]
    report = "\n".join([header, *rows])
    print(report)
    if args.out:
        args.out.write_text(report + "\n")


if __name__ == "__main__":
    main()
