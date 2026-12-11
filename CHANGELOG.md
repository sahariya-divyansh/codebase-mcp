# Changelog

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
