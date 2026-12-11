# repomind

**Codebase knowledge for AI agents, served over MCP. Local, free, and measured.**

repomind indexes a repository with tree-sitter and gives any MCP client (Claude Desktop, Claude
Code, Cursor, Windsurf, and others) a small set of tools to search code by meaning, jump to
definitions, trace callers and callees, and get a ranked map of the codebase.

Everything runs on your machine: no API keys, no hosted vector database, no GPU.

```
$ repomind search "where is the session cookie signed" -k 1

### 1. flask/sessions.py:299-334 — in `SecureCookieSessionInterface`
matched by bm25#1, dense#5

    """The default session interface that stores sessions in signed cookies
    through the :mod:`itsdangerous` module.
    """

    #: the salt that should be applied on top of the secret key for the
    #: signing of cookie based sessions.
    salt = "cookie-session"
    ...
```

## Why

Most code search MCP servers send your code to a paid embedding API and store the vectors in a
managed database. repomind keeps the same retrieval quality techniques and drops the cost and the
data egress:

| | repomind |
|---|---|
| Chunking | AST-aware split-then-merge ([cAST](https://arxiv.org/abs/2506.15655)), never cuts a function in half |
| Context | Every chunk carries its file, enclosing class/function and signature (LLM-free contextual retrieval) |
| Retrieval | BM25 + dense vectors + exact symbol hits, fused with Reciprocal Rank Fusion |
| Graph | Call references -> file graph -> PageRank repo map, callers/callees per symbol |
| Updates | Merkle-tree diff + content-hash embedding cache: re-indexing touches only what changed |
| Storage | One SQLite file (FTS5 for BM25) under `.repomind/` |
| Models | Local ONNX embeddings via fastembed, or a zero-download offline embedder |
| Languages | Python, TypeScript/TSX, JavaScript, Go, Rust, Java |

## Results

Retrieval ablation on Flask 3.1.0 (`src/`, 24 files), 40 developer-style queries, neural
embedder `jina-embeddings-v2-base-code` running on CPU. Produced by the
[benchmark workflow](.github/workflows/eval.yml); reproduce locally with
`python eval/run_eval.py --repo <flask>/src --embedder fastembed`.

| Chunking | Retrieval | Hit@1 | Recall@5 | MRR | nDCG@10 |
|---|---|---:|---:|---:|---:|
| Fixed 40 lines | BM25 | 0.450 | 0.850 | 0.613 | 0.652 |
| Fixed 40 lines | Dense | 0.600 | 0.925 | 0.746 | 0.772 |
| Fixed 40 lines | BM25 + Dense (RRF) | 0.625 | 0.875 | 0.738 | 0.754 |
| AST (cAST) | BM25 | 0.575 | 0.850 | 0.693 | 0.706 |
| AST (cAST) | Dense | 0.700 | 0.975 | 0.815 | 0.822 |
| **AST (cAST)** | **BM25 + Dense + symbols (default)** | **0.750** | **0.975** | **0.850** | **0.854** |
| AST (cAST) | + PageRank prior | 0.700 | 0.975 | 0.817 | 0.824 |

* Against the common "40-line chunks + vector search" setup, the default puts the right code
  first 25% more often (Hit@1 0.750 vs 0.600) and raises MRR from 0.746 to 0.850.
* AST chunking helps every retriever. Hybrid fusion adds on top of the best single retriever.
* Using PageRank as a ranking prior made results worse with both embedders, so it is off by
  default. The graph powers the repo map and call navigation instead. See
  [docs/DESIGN.md](docs/DESIGN.md).
* Query latency is about 33 ms p50 on CPU, almost all of it embedding the query.

The offline embedder (no model download) gives Hit@1 0.600 / MRR 0.714 with the same pipeline;
full table in [eval/results.md](eval/results.md).

## Install

Requires Python 3.10+. With [uv](https://docs.astral.sh/uv/):

```bash
uvx --from git+https://github.com/sahariya-divyansh/codebase-mcp --with fastembed repomind --help
```

or with pip:

```bash
pip install "repomind[neural] @ git+https://github.com/sahariya-divyansh/codebase-mcp"
```

Drop `fastembed` / `[neural]` for a minimal install that uses the offline embedder. With it, the
first index downloads the embedding model once (about 0.6 GB, or 67 MB with
`BAAI/bge-small-en-v1.5`); after that everything works offline.

## Connect an MCP client

**Claude Code**

```bash
claude mcp add repomind -- uvx --from git+https://github.com/sahariya-divyansh/codebase-mcp --with fastembed repomind serve
```

**Claude Desktop / Cursor / Windsurf** (`claude_desktop_config.json`, `.cursor/mcp.json`, ...)

```json
{
  "mcpServers": {
    "repomind": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sahariya-divyansh/codebase-mcp", "--with", "fastembed", "repomind", "serve"],
      "env": { "REPOMIND_ROOT": "/absolute/path/to/your/repo" }
    }
  }
}
```

Then ask: *"Index this repo and give me an architecture overview."*

## Tools

| Tool | Use it to |
|---|---|
| `index_repository(path)` | Build or refresh the index (incremental) |
| `search_code(query, limit, path_glob, language)` | Find code by description or identifier |
| `find_symbol(name)` | Locate a definition with its signature and docstring |
| `symbol_context(name)` | See a symbol's source, its callers and its callees before changing it |
| `repo_map(focus_paths, max_tokens)` | Ranked overview of the most important files and definitions |
| `read_code(path, start_line, end_line)` | Read exact lines (for clients without file access) |
| `index_status()` | What is indexed, with which embedder, and when |

Also exposed: the resource `repomind://repo-map`, and the prompts `onboard` and
`trace_feature(feature)`.

## CLI

```bash
repomind index .                               # incremental
repomind search "where are retries handled" -k 5
repomind map --tokens 1500
repomind serve                                 # stdio MCP server
repomind serve --transport http --port 8765    # streamable HTTP on 127.0.0.1
```

## Configuration

| Variable | Default | |
|---|---|---|
| `REPOMIND_ROOT` | current directory | Repository the server opens on start |
| `REPOMIND_EMBEDDER` | `auto` | `auto`, `fastembed` or `hashing` (offline) |
| `REPOMIND_EMBEDDING_MODEL` | `jinaai/jina-embeddings-v2-base-code` | Any fastembed text model, e.g. `BAAI/bge-small-en-v1.5` |
| `REPOMIND_RERANKER_MODEL` | *(off)* | e.g. `jinaai/jina-reranker-v1-tiny-en` |
| `REPOMIND_CHUNK_MAX_CHARS` | `1200` | Chunk budget in non-whitespace characters |
| `REPOMIND_DB` | `<repo>/.repomind/index.sqlite3` | Index location |

Add `.repomind/` to your `.gitignore`.

## Architecture

```mermaid
flowchart LR
    subgraph Index
      A[discover<br/>.gitignore aware] --> B[Merkle diff]
      B --> C[tree-sitter parse]
      C --> D[cAST chunks<br/>+ context header]
      C --> E[symbols & call refs]
      D --> F[(SQLite<br/>FTS5 + vectors)]
      E --> F
    end
    subgraph Query
      Q[query] --> G[BM25]
      Q --> H[dense cosine]
      Q --> I[symbol lookup]
      G & H & I --> J[RRF fusion] --> K[filters, rerank,<br/>per-file cap] --> R[Markdown with path:line]
    end
    F -.-> G & H & I
    E --> L[file graph + PageRank] --> M[repo_map / callers / callees]
```

| Module | Responsibility |
|---|---|
| `discovery.py` | Walk the tree, honour `.gitignore`, skip binaries, vendored and generated files |
| `merkle.py` | Content-hash tree and diff for incremental indexing |
| `parsing/` | Language registry and a generic tree-sitter walker for symbols, refs and imports |
| `chunking.py` | cAST chunker, contextual headers, fixed-line baseline for evaluation |
| `store.py` | SQLite schema, FTS5 BM25, embedding cache, vector matrix |
| `embeddings.py` | fastembed ONNX embedder and reranker, offline hashing embedder |
| `retrieval.py` | Hybrid retrieval, RRF, filters, diversity |
| `pagerank.py`, `graph.py` | Weighted personalised PageRank, repo map, call navigation |
| `server.py` | MCP tools, resource and prompts |

## Development

```bash
pip install -e ".[dev]"
pytest                      # 40 tests, including end-to-end MCP client sessions
ruff check . && mypy src
```

CI runs lint, types and tests on Linux, macOS and Windows for Python 3.10 to 3.13.

## License

MIT
