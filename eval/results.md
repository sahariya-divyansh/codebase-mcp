## Neural embedder

Corpus: `flask-3.1.0/src` · 40 queries · embedder: `jinaai/jina-embeddings-v2-base-code`

| Chunking | Retrieval | Hit@1 | Recall@5 | MRR | nDCG@10 | p50 latency |
|---|---|---:|---:|---:|---:|---:|
| Fixed 40 lines | BM25 | 0.450 | 0.850 | 0.613 | 0.652 | 1.0 ms |
| Fixed 40 lines | Dense | 0.600 | 0.925 | 0.746 | 0.772 | 31.4 ms |
| Fixed 40 lines | BM25 + Dense (RRF) | 0.625 | 0.875 | 0.738 | 0.754 | 33.7 ms |
| AST (cAST) | BM25 | 0.575 | 0.850 | 0.693 | 0.706 | 0.8 ms |
| AST (cAST) | Dense | 0.700 | 0.975 | 0.815 | 0.822 | 32.2 ms |
| AST (cAST) | BM25 + Dense (RRF) | 0.750 | 0.975 | 0.850 | 0.850 | 38.4 ms |
| AST (cAST) | + symbol lookup (default) | 0.750 | 0.975 | 0.850 | 0.854 | 32.9 ms |
| AST (cAST) | + PageRank prior | 0.700 | 0.975 | 0.817 | 0.824 | 32.5 ms |

## Offline hashing embedder

Corpus: `flask-3.1.0/src` · 40 queries · embedder: `hashing-1024`

| Chunking | Retrieval | Hit@1 | Recall@5 | MRR | nDCG@10 | p50 latency |
|---|---|---:|---:|---:|---:|---:|
| Fixed 40 lines | BM25 | 0.450 | 0.850 | 0.613 | 0.652 | 0.7 ms |
| Fixed 40 lines | Dense | 0.400 | 0.725 | 0.560 | 0.584 | 0.5 ms |
| Fixed 40 lines | BM25 + Dense (RRF) | 0.425 | 0.875 | 0.591 | 0.646 | 1.0 ms |
| AST (cAST) | BM25 | 0.575 | 0.850 | 0.693 | 0.706 | 0.7 ms |
| AST (cAST) | Dense | 0.475 | 0.775 | 0.616 | 0.631 | 0.4 ms |
| AST (cAST) | BM25 + Dense (RRF) | 0.600 | 0.900 | 0.714 | 0.740 | 1.0 ms |
| AST (cAST) | + symbol lookup (default) | 0.600 | 0.900 | 0.714 | 0.741 | 1.0 ms |
| AST (cAST) | + PageRank prior | 0.575 | 0.875 | 0.694 | 0.721 | 1.0 ms |
