"""Weighted, personalised PageRank by power iteration (NumPy only).

Implemented directly instead of pulling in networkx + scipy: the graph is small (one node per
file), and the whole algorithm is a handful of lines.

    r <- d * M r + (1 - d) * p + d * (dangling mass) * p

where M is the column-normalised weight matrix and p the teleport (personalisation) vector.
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping

import numpy as np


def pagerank(
    edges: Mapping[tuple[Hashable, Hashable], float],
    nodes: list[Hashable],
    personalization: Mapping[Hashable, float] | None = None,
    damping: float = 0.85,
    tol: float = 1e-8,
    max_iter: int = 200,
) -> dict[Hashable, float]:
    n = len(nodes)
    if n == 0:
        return {}
    index = {node: i for i, node in enumerate(nodes)}
    m = np.zeros((n, n), dtype=np.float64)
    for (src, dst), w in edges.items():
        m[index[dst], index[src]] += w
    out_weight = m.sum(axis=0)
    dangling = out_weight == 0
    m[:, ~dangling] /= out_weight[~dangling]

    p = np.full(n, 1.0 / n)
    if personalization:
        p = np.array([max(0.0, personalization.get(node, 0.0)) for node in nodes], dtype=np.float64)
        p = p / p.sum() if p.sum() > 0 else np.full(n, 1.0 / n)

    r = p.copy()
    for _ in range(max_iter):
        nxt = damping * (m @ r + r[dangling].sum() * p) + (1 - damping) * p
        if np.abs(nxt - r).sum() < tol:
            r = nxt
            break
        r = nxt
    return {node: float(r[i]) for node, i in index.items()}
