"""Experiment: is approximate two-stage dense retrieval worth it? (Measured answer: no.)

Matryoshka Representation Learning (Kusupati et al., NeurIPS 2022) and AdANNS (Rege et al.,
NeurIPS 2023) show that retrieval stages can use representations of different capacity: a coarse
vector shortlists candidates, a full vector ranks them. This script implements that for repomind
-- fitting the coarse view with PCA over the index's own vectors, since code embedding models are
not trained with nested representations -- and measures what it actually buys.

    python eval/experiments/two_stage_search.py --repo /path/to/repo --db /tmp/index.sqlite3

Conclusion on a 17k-chunk index (Django, offline embedder, 2 vCPU): exact cosine search takes
about 3 ms, and no shortlist size both preserves the ranking and saves meaningful time. Embedding
the query costs about 30 ms with the neural model, an order of magnitude more than the scan, so
the scan is the wrong thing to optimise. repomind therefore ships exact search. Re-run this on a
much larger corpus before revisiting that decision.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from projection import fit

from repomind.config import Settings
from repomind.workspace import Workspace

QUERIES = [
    "how are database migrations applied",
    "validate an email field",
    "render a template with context",
    "cache the result of a query",
    "parse a multipart form upload",
    "authenticate a user with a password",
    "serialize a queryset to json",
    "handle a timezone aware datetime",
    "resolve a url pattern to a view",
    "compress static files",
    "send an email through smtp",
    "create a database index",
    "escape html in templates",
    "session cookie expiry",
    "aggregate with annotations",
    "security headers",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--embedder", default="hashing")
    ap.add_argument("--keeps", type=int, nargs="+", default=[500, 1000, 2000, 4000])
    args = ap.parse_args()

    ws = Workspace(args.repo, Settings(embedder=args.embedder))
    ws.index()
    name = ws.embedder.name
    _, mat = ws.store.vector_matrix(name)
    print(f"index: {mat.shape[0]} chunks x {mat.shape[1]} dims ({name})")

    projection = fit(mat)
    if projection is None:
        print("index too small to fit a projection")
        return
    short = projection.apply(mat)

    queries = []
    embed_ms = []
    for q in QUERIES:
        started = time.perf_counter()
        vec = ws.embedder.embed_query(q)
        embed_ms.append((time.perf_counter() - started) * 1e3)
        queries.append(vec / (np.linalg.norm(vec) or 1.0))

    exact, exact_ms = [], []
    for vec in queries:
        started = time.perf_counter()
        order = np.argsort(-(mat @ vec))[:60]
        exact_ms.append((time.perf_counter() - started) * 1e3)
        exact.append(order)
    base = statistics.median(exact_ms)
    print(f"\nquery embedding p50: {statistics.median(embed_ms):.2f} ms")
    print(f"exact scan     p50: {base:.2f} ms\n")
    print("| shortlist | p50 | speedup | agreement@10 | agreement@60 |")
    print("|---:|---:|---:|---:|---:|")
    for keep in args.keeps:
        keep = min(keep, mat.shape[0])
        at10, at60, latency = [], [], []
        for vec, want in zip(queries, exact, strict=True):
            started = time.perf_counter()
            candidates = np.argpartition(-(short @ projection.apply(vec)), keep - 1)[:keep]
            got = candidates[np.argsort(-(mat[candidates] @ vec))[:60]]
            latency.append((time.perf_counter() - started) * 1e3)
            at10.append(len(set(want[:10].tolist()) & set(got[:10].tolist())) / 10)
            at60.append(len(set(want.tolist()) & set(got.tolist())) / 60)
        p50 = statistics.median(latency)
        print(
            f"| {keep} | {p50:.2f} ms | {base / p50:.1f}x | {statistics.fmean(at10):.3f} | {statistics.fmean(at60):.3f} |"
        )


if __name__ == "__main__":
    main()
