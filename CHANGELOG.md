# Changelog

## Unreleased

* `get_task_context`: a localization funnel (files -> symbols -> call graph) that packs one
  task brief into a token budget, with the strongest evidence first and last
* `remember`: durable repository notes that grow and merge instead of being rewritten, exported
  to `.repomind/NOTES.md` and recalled automatically in task briefs
* `query_index`: guarded read-only SQL over the index, for questions retrieval cannot answer
* `eval/build_issue_benchmark.py`: generate a code-localization benchmark from any repository's
  changelog and git history; 163 mined issues committed for Flask, Werkzeug and Click
* `eval/run_localization.py`: file-localization scores with bootstrap 95% confidence intervals
  and a most-common-file baseline
* Measured and rejected approximate two-stage vector search; kept as a documented experiment
* Much faster first query on large repositories: building the file graph no longer rebuilds a
  set inside its inner loop, graph edges are built only when ranking needs them, and the vector
  matrix loads as one buffer. On Django (17,437 chunks) the first task brief went from 9.7 s to
  0.6 s

## 0.1.0

First release.

* tree-sitter parsing for Python, TypeScript/TSX, JavaScript, Go, Rust and Java
* cAST structure-aware chunking with deterministic contextual headers
* Hybrid retrieval: SQLite FTS5 BM25, dense vectors and exact symbol lookup, fused with RRF
* Optional local cross-encoder reranking
* Symbol reference graph, personalised PageRank repo map, caller/callee navigation
* Merkle-tree incremental indexing with a content-hash embedding cache
* MCP server: 7 tools, 1 resource, 2 prompts; stdio and streamable HTTP transports
* Retrieval benchmark on Flask with chunking and retriever ablations
