"""Score file-level code localization on issues mined from a repository's own history.

Given a benchmark built by ``build_issue_benchmark.py`` -- real problem descriptions paired with
the files that were really changed -- this measures how well each retrieval strategy points an
agent at the right file:

* ``bm25`` / ``search``   : rank files by where they first appear in ``search_code`` results.
* ``context``             : the file ranking produced by ``get_task_context``, which aggregates
                            chunk evidence per file and down-weights tests (see context.py).
* ``baseline-common``     : always answer with the file that appears most often in the dataset.
                            Localization numbers are meaningless without this: in repositories
                            with one dominant module it is a surprisingly strong guess.

Every metric is reported with a bootstrap 95% confidence interval. With a few dozen items, point
estimates move by several points on resampling, and ARES (Saad-Falcon et al., NAACL 2024) makes
the same argument for RAG evaluation: report the interval, not just the number.

    python eval/run_localization.py --repo /path/to/clone --queries eval/flask_issues.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from repomind.config import Settings
from repomind.retrieval import RetrievalConfig
from repomind.workspace import Workspace

TOP_K = 10
BOOTSTRAP = 2000


@dataclass(frozen=True)
class Item:
    query: str
    files: list[str]


def load(path: Path) -> list[Item]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [Item(r["query"], r["files"]) for r in rows]


def ci(values: Sequence[float], seed: int = 0) -> tuple[float, float, float]:
    """Mean with a bootstrap 95% interval."""
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return 0.0, 0.0, 0.0
    rng = np.random.default_rng(seed)
    means = rng.choice(arr, size=(BOOTSTRAP, arr.size), replace=True).mean(axis=1)
    return float(arr.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def rank_by_search(ws: Workspace, query: str, cfg: RetrievalConfig) -> list[str]:
    ordered: list[str] = []
    for hit in ws.search(query, k=25, config=cfg):
        if hit.chunk.path not in ordered:
            ordered.append(hit.chunk.path)
    return ordered[:TOP_K]


def rank_by_context(ws: Workspace, query: str) -> list[str]:
    # Budget only affects how much source is rendered, not the file ranking itself.
    return [path for path, _ in ws.task_context(query, budget=1500, max_files=TOP_K).files]


def evaluate(
    items: list[Item], rank: Callable[[str], list[str]]
) -> dict[str, tuple[float, float, float]]:
    hit1, at3, at5, rr = [], [], [], []
    for item in items:
        want = set(item.files)
        got = rank(item.query)
        first = next((i for i, path in enumerate(got, 1) if path in want), None)
        hit1.append(1.0 if first == 1 else 0.0)
        at3.append(1.0 if first and first <= 3 else 0.0)
        at5.append(1.0 if first and first <= 5 else 0.0)
        rr.append(1.0 / first if first else 0.0)
    return {"Hit@1": ci(hit1), "Recall@3": ci(at3), "Recall@5": ci(at5), "MRR": ci(rr)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--queries", type=Path, required=True)
    ap.add_argument("--embedder", default="auto")
    ap.add_argument("--name", default=None, help="label for the report")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--json-out", type=Path, default=None, help="append machine-readable results")
    args = ap.parse_args()

    items = load(args.queries)
    counts = Counter(f for item in items for f in item.files)
    common = counts.most_common(1)[0][0] if counts else ""

    with tempfile.TemporaryDirectory() as tmp:
        os.environ["REPOMIND_DB"] = str(Path(tmp) / "index.sqlite3")
        ws = Workspace(args.repo, Settings(embedder=args.embedder))
        report = ws.index()
        rows = [
            ("most-common-file baseline", evaluate(items, lambda _q: [common])),
            (
                "BM25 only",
                evaluate(
                    items,
                    lambda q: rank_by_search(
                        ws, q, RetrievalConfig(use_dense=False, use_symbols=False)
                    ),
                ),
            ),
            (
                "search_code (hybrid)",
                evaluate(items, lambda q: rank_by_search(ws, q, RetrievalConfig())),
            ),
            ("get_task_context", evaluate(items, lambda q: rank_by_context(ws, q))),
        ]
        embedder = ws.embedder.name

    name = args.name or args.repo.name
    lines = [
        f"### {name}",
        "",
        f"{len(items)} issues · {report.added} files indexed · embedder `{embedder}` · "
        f"most common ground-truth file `{common}`",
        "",
        "| Strategy | Hit@1 | Recall@3 | Recall@5 | MRR |",
        "|---|---|---|---|---|",
    ]
    for label, metrics in rows:
        cells = " | ".join(
            f"{mean:.2f} <sub>[{lo:.2f}, {hi:.2f}]</sub>" for mean, lo, hi in metrics.values()
        )
        lines.append(f"| {label} | {cells} |")
    text = "\n".join(lines)
    print(text)
    if args.out:
        args.out.write_text(text + "\n")
    if args.json_out:
        payload = {}
        if args.json_out.exists():
            payload = json.loads(args.json_out.read_text())
        payload[name] = {
            "items": len(items),
            "files_indexed": report.added,
            "embedder": embedder,
            "common_file": common,
            "strategies": {
                label: {metric: list(values) for metric, values in metrics.items()}
                for label, metrics in rows
            },
        }
        args.json_out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
