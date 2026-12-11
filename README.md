<div align="center">

# repomind

**Local-first codebase knowledge for AI agents, served over MCP.**

AST-aware chunking · hybrid BM25 + vector search · call graph & PageRank repo map · no API keys

[![CI](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/ci.yml)
[![Benchmark](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/eval.yml/badge.svg)](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/eval.yml)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%E2%80%93%203.13-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-server-6a4ce2)](https://modelcontextprotocol.io)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f)](LICENSE)

[<img src="https://cursor.com/deeplink/mcp-install-dark.svg" alt="Add repomind to Cursor" height="32">](https://cursor.com/en/install-mcp?name=repomind&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJnaXQraHR0cHM6Ly9naXRodWIuY29tL3NhaGFyaXlhLWRpdnlhbnNoL2NvZGViYXNlLW1jcCIsIi0td2l0aCIsImZhc3RlbWJlZCIsInJlcG9taW5kIiwic2VydmUiXX0%3D)
[<img src="https://img.shields.io/badge/VS_Code-Install_repomind-0098FF?style=for-the-badge&logo=visualstudiocode&logoColor=white" alt="Install repomind in VS Code" height="32">](https://insiders.vscode.dev/redirect/mcp/install?name=repomind&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22git%2Bhttps%3A%2F%2Fgithub.com%2Fsahariya-divyansh%2Fcodebase-mcp%22%2C%22--with%22%2C%22fastembed%22%2C%22repomind%22%2C%22serve%22%5D%7D)

[Quick start](#quick-start) · [Benchmarks](#benchmarks) · [How it works](#how-it-works) · [Tools](#tools) · [Design notes](docs/DESIGN.md)

</div>

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <img alt="repomind architecture: an MCP client calls the repomind server; index_repository runs an incremental pipeline (discover, Merkle diff, tree-sitter, cAST chunker, local embeddings) into one SQLite file; search_code runs BM25, dense and symbol retrieval fused with RRF; repo_map and symbol_context use a PageRank-ranked call graph." src="docs/assets/architecture-light.svg" width="100%">
</picture>

## Why

Coding agents spend most of their context window *finding* code: grepping, opening the wrong
files, re-reading the same modules. repomind gives them an index built the way the best code
search tools build theirs, and runs it entirely on your machine.

- **Finds code by meaning and by name.** Ask "where are sessions signed?" or `Config.from_pyfile`;
  BM25, dense vectors and exact symbol lookup are fused with Reciprocal Rank Fusion.
- **Never cuts a function in half.** Chunks follow the syntax tree
  ([cAST](https://arxiv.org/abs/2506.15655)), and each one carries its file, class and signature.
- **Knows who calls what.** A call-reference graph powers `symbol_context` (callers and callees)
  and a PageRank-ranked `repo_map` that fits any token budget.
- **Stays fresh cheaply.** A Merkle-tree diff re-parses only changed files, and embeddings are
  cached per chunk, so editing one function re-embeds one chunk.
- **Costs nothing.** No API keys, no hosted vector database, no GPU. One SQLite file under
  `.repomind/`. Your code never leaves the machine.
- **Measured.** Every technique sits behind a flag and is scored in an ablation benchmark
  that runs in CI.

## Quick start

**1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/)** (repomind runs
through `uvx`, so there is nothing else to install).

**2. Add repomind to your MCP client.** Use the buttons above for Cursor and VS Code, or:

<details open>
<summary><b>Claude Code</b></summary>

```bash
claude mcp add repomind -- uvx --from git+https://github.com/sahariya-divyansh/codebase-mcp --with fastembed repomind serve
```

</details>

<details>
<summary><b>Claude Desktop · Cursor · Windsurf</b> (<code>mcpServers</code> JSON)</summary>

```json
{
  "mcpServers": {
    "repomind": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sahariya-divyansh/codebase-mcp",
               "--with", "fastembed", "repomind", "serve"],
      "env": { "REPOMIND_ROOT": "/absolute/path/to/your/repo" }
    }
  }
}
```

</details>

<details>
<summary><b>VS Code</b> (<code>.vscode/mcp.json</code>)</summary>

```json
{
  "servers": {
    "repomind": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sahariya-divyansh/codebase-mcp",
               "--with", "fastembed", "repomind", "serve"]
    }
  }
}
```

</details>

<details>
<summary><b>Codex CLI</b> (<code>~/.codex/config.toml</code>)</summary>

```toml
[mcp_servers.repomind]
command = "uvx"
args = ["--from", "git+https://github.com/sahariya-divyansh/codebase-mcp", "--with", "fastembed", "repomind", "serve"]
```

</details>

**3. Ask your agent:**

> Index this repository, then give me an architecture overview and tell me where request
> authentication happens.

The first index downloads the embedding model once (about 0.6 GB). Drop `--with fastembed`
to use the built-in offline embedder instead, with no download at all.

## Benchmarks

40 developer-style questions against Flask 3.1.0 (`src/`, 24 files), each labelled with the
definitions that answer it. Two chunking strategies × five retrieval setups, neural embedder on
CPU.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
  <img alt="Bar charts of Hit@1 and MRR. AST chunking beats fixed 40-line chunking for BM25, dense and hybrid retrieval. Best: AST chunks with hybrid retrieval, Hit@1 0.750 and MRR 0.850." src="docs/assets/benchmark-light.svg" width="100%">
</picture>

| Chunking | Retrieval | Hit@1 | Recall@5 | MRR | nDCG@10 |
|---|---|---:|---:|---:|---:|
| Fixed 40 lines | BM25 | 0.450 | 0.850 | 0.613 | 0.652 |
| Fixed 40 lines | Dense | 0.600 | 0.925 | 0.746 | 0.772 |
| Fixed 40 lines | BM25 + Dense (RRF) | 0.625 | 0.875 | 0.738 | 0.754 |
| AST (cAST) | BM25 | 0.575 | 0.850 | 0.693 | 0.706 |
| AST (cAST) | Dense | 0.700 | 0.975 | 0.815 | 0.822 |
| **AST (cAST)** | **BM25 + Dense + symbols (default)** | **0.750** | **0.975** | **0.850** | **0.854** |
| AST (cAST) | + PageRank prior | 0.700 | 0.975 | 0.817 | 0.824 |

### What the numbers say

- Against the common "40-line chunks + vector search" setup, the default puts the right code
  first **25% more often** (Hit@1 0.600 → 0.750) and lifts MRR from 0.746 to 0.850.
- AST chunking improves *every* retriever; hybrid fusion adds on top of the best single one.
- **Negative result:** using PageRank as a ranking prior made results worse, so it is off by
  default. The graph powers navigation instead ([why](docs/DESIGN.md#4-graph-symbol-references--pagerank)).

Hit@1 = right code ranked first · Recall@5 = right code in the top 5 · MRR = mean reciprocal rank.
Reproduce: `python eval/run_eval.py --repo <flask>/src --embedder fastembed`, or trigger the
[benchmark workflow](.github/workflows/eval.yml). Offline-embedder results and caveats are in
[eval/results.md](eval/results.md) and [docs/DESIGN.md](docs/DESIGN.md#evaluation).

## How it works

### Indexing

| Step | What happens | Why |
|---|---|---|
| **Discover** | Walk the repo, honour `.gitignore`, skip binaries, vendored and generated files | Index source, not noise |
| **Merkle diff** | Hash every file; compare against the stored tree, walking only branches that differ | Unchanged repo = one root comparison |
| **Parse** | tree-sitter extracts definitions (with scope chain, signature, docstring), call sites and imports | Python, TypeScript/TSX, JavaScript, Go, Rust, Java |
| **Chunk** | cAST packs sibling AST nodes up to a 1,200 non-whitespace-character budget, recursing into nodes that are too large | Syntactically whole chunks |
| **Contextualise** | Prepend `file`, enclosing `class/function: signature`, and defined symbols to every chunk | LLM-free [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) |
| **Embed** | Local ONNX model; vectors keyed by chunk content hash | Edit one function, re-embed one chunk |

### Retrieval

Three retrievers run on every query and are merged by rank, so their incomparable scores never
need calibrating:

```math
\mathrm{RRF}(d) \;=\; \sum_{r \,\in\, \lbrace \mathrm{BM25},\ \mathrm{dense},\ \mathrm{symbol} \rbrace} \frac{1}{60 + \mathrm{rank}_r(d)}
```

- **BM25** (SQLite FTS5) catches exact identifiers, error strings and config keys. Indexed text
  is expanded with split identifiers, so `getUserById` also matches "user id".
- **Dense** cosine similarity over code embeddings catches intent when the words differ.
- **Symbol lookup** returns the definition itself when the query names one (`Flask.wsgi_app`).

Results are filtered (`path_glob`, `language`), optionally reranked by a local cross-encoder,
capped per file so one large file cannot crowd out the rest, and returned as compact Markdown
anchored to `path:line`.

### Navigation

Every call site becomes an edge from the calling file to the file defining the name, weighted
like aider's repo map (long compound names up, private and ubiquitous names down). Personalised
PageRank ranks files and definitions for `repo_map`; the same references answer
`symbol_context`'s "who calls this, and what does it call?".

### An agent session

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Agent as AI agent<br/>(Claude, Cursor)
    participant RM as repomind
    participant DB as .repomind/index.sqlite3

    Dev->>Agent: "Add rate limiting to the login endpoint"
    Agent->>RM: index_repository()
    RM->>DB: re-parse and re-embed changed files only
    RM-->>Agent: summary: added / modified / removed
    Agent->>RM: search_code("where is login handled")
    RM->>DB: BM25 + dense + symbol lookup, fused with RRF
    RM-->>Agent: top chunks as Markdown, anchored to path:line
    Agent->>RM: symbol_context("AuthService.login")
    RM-->>Agent: source + callers + callees
    Agent->>Dev: a plan and diff that touch the right files
```

## Tools

| Tool | Use it to | Read-only |
|---|---|:---:|
| `index_repository(path)` | Build or refresh the index; only changed files are processed | – |
| `search_code(query, limit, path_glob, language)` | Find code by description or identifier | ✓ |
| `find_symbol(name)` | Locate a definition with signature and docstring summary | ✓ |
| `symbol_context(name)` | See a symbol's source, its callers and its callees before changing it | ✓ |
| `repo_map(focus_paths, max_tokens)` | Ranked overview of the most important files and definitions | ✓ |
| `read_code(path, start_line, end_line)` | Read exact lines (for clients without file access) | ✓ |
| `index_status()` | What is indexed, with which embedder, and when | ✓ |

Also exposed: the resource `repomind://repo-map` and the prompts `onboard` and
`trace_feature(feature)`.

<details>
<summary><b>Example: <code>search_code("where is the session cookie signed")</code> on Flask</b></summary>

````markdown
### 1. flask/sessions.py:299-334 — in `SecureCookieSessionInterface`
<sub>matched by bm25#1, dense#5</sub>

```python
    """The default session interface that stores sessions in signed cookies
    through the :mod:`itsdangerous` module.
    """

    #: the salt that should be applied on top of the secret key for the
    #: signing of cookie based sessions.
    salt = "cookie-session"
    ...
```
````

</details>

<details>
<summary><b>Example: <code>symbol_context("Flask.full_dispatch_request")</code> on Flask</b></summary>

```markdown
## Flask.full_dispatch_request (method) — `src/flask/app.py:904-920`
(17 lines of source omitted here)

### Called from (3)
- `src/flask/app.py:1511` in `Flask.wsgi_app`
- `tests/test_reqctx.py:292` in `test_bad_environ_raises_bad_request`
- `tests/test_reqctx.py:312` in `test_environ_for_valid_idna_completes`

### Calls (4)
- **Flask.preprocess_request** — `src/flask/app.py:1271` `def preprocess_request(self) -> ft.ResponseReturnValue | None`
- **Flask.dispatch_request** — `src/flask/app.py:879` `def dispatch_request(self) -> ft.ResponseReturnValue`
- **Flask.handle_user_exception** — `src/flask/app.py:779` `def handle_user_exception( self, e: Exception ) -> ...`
- **Flask.finalize_request** — `src/flask/app.py:922` `def finalize_request( self, rv: ..., from_error_handler: bool = False, ) -> Response`
```

</details>

## Configuration

All settings are environment variables, so any MCP client can set them in its `env` block.

| Variable | Default | Description |
|---|---|---|
| `REPOMIND_ROOT` | current directory | Repository opened on start (any path can also be passed to `index_repository`) |
| `REPOMIND_EMBEDDER` | `auto` | `auto` (neural if installed, else offline), `fastembed`, or `hashing` |
| `REPOMIND_EMBEDDING_MODEL` | `jinaai/jina-embeddings-v2-base-code` | Any fastembed text model, e.g. `BAAI/bge-small-en-v1.5` (67 MB) |
| `REPOMIND_RERANKER_MODEL` | *(off)* | Local cross-encoder, e.g. `jinaai/jina-reranker-v1-tiny-en` |
| `REPOMIND_CHUNK_MAX_CHARS` | `1200` | Chunk budget in non-whitespace characters ([tuned](docs/DESIGN.md#1-chunking-ast-aware-split-then-merge-cast)) |
| `REPOMIND_DB` | `<repo>/.repomind/index.sqlite3` | Index location |

Add `.repomind/` to your project's `.gitignore`.

## CLI

The same engine is available from the terminal:

```bash
uvx --from git+https://github.com/sahariya-divyansh/codebase-mcp --with fastembed repomind index .
repomind search "where are retries handled" -k 5
repomind map --tokens 1500
repomind serve                                  # stdio MCP server
repomind serve --transport http --port 8765     # streamable HTTP, bound to 127.0.0.1
```

## How it compares

| | repomind | Vector-DB servers (e.g. [claude-context](https://github.com/zilliztech/claude-context)) | LSP-based servers (e.g. [Serena](https://github.com/oraios/serena)) |
|---|---|---|---|
| Core approach | AST chunks + hybrid search + call graph | Embedding search in a vector database | Language servers, symbol-level tools |
| External services | None | Embedding provider (OpenAI, VoyageAI, Gemini or Ollama) + Milvus / Zilliz | Per-language language servers |
| Find code by meaning | ✓ | ✓ | – (symbol search) |
| Callers / references | ✓ name-based | – | ✓ type-aware |
| Symbol-level editing | – | – | ✓ |

These tools are complementary: Serena's type-aware editing pairs well with repomind's search.
If you need refactoring across 40+ languages, use Serena; if you need "find the code that does
X" without any services, use repomind.

## Project layout

```text
src/repomind/
├── server.py           MCP tools, resource and prompts
├── workspace.py        one indexed repository: store + embedder + graph + retriever
├── discovery.py        .gitignore-aware file walk
├── merkle.py           content-hash tree and diff (incremental indexing)
├── parsing/            language registry + generic tree-sitter walker
├── chunking.py         cAST chunker, contextual headers, line-window baseline
├── indexer.py          discover → diff → parse → chunk → store → embed
├── store.py            SQLite schema, FTS5 BM25, embedding cache, vector matrix
├── embeddings.py       fastembed ONNX embedder/reranker, offline hashing embedder
├── retrieval.py        hybrid retrieval, RRF, filters, per-file diversity
├── pagerank.py         weighted personalised PageRank (NumPy)
├── graph.py            call graph, repo map, callers/callees
└── cli.py              repomind index | search | map | serve
eval/                   benchmark queries, harness, results
scripts/build_figures.py  regenerates the SVG figures in this README
```

## Development

```bash
git clone https://github.com/sahariya-divyansh/codebase-mcp && cd codebase-mcp
pip install -e ".[dev,neural]"
pytest                          # 40 tests, incl. end-to-end MCP client sessions
ruff check . && mypy src
python scripts/build_figures.py # after changing the pipeline or benchmark results
```

CI runs lint, type checks and tests on Linux, macOS and Windows for Python 3.10–3.13.

## FAQ

<details>
<summary><b>Does my code leave my machine?</b></summary>

No. Parsing, embedding, storage and search all run locally. The only network access is the
one-time model download from Hugging Face, and none at all with the offline embedder. The HTTP
transport binds to `127.0.0.1` by default.
</details>

<details>
<summary><b>How fast is indexing?</b></summary>

Parsing and chunking are near-instant (Flask's 24 files take under half a second). Embedding
dominates: with the default 0.6 GB code model, the benchmark job embedded 573 chunks in about
13 minutes on a 2-vCPU GitHub runner, model download included. It is a one-time cost, since
re-indexing only embeds chunks whose content changed. For large repositories, set
`REPOMIND_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`, a much smaller model, or use the offline
embedder.
</details>

<details>
<summary><b>Why SQLite and brute-force vectors instead of a vector database?</b></summary>

Exact cosine search over 100k chunks is one matrix-vector product, tens of milliseconds on a
laptop. An approximate index only pays off beyond that, and adds recall loss plus a service or
native dependency. The vector layer is behind one method, so swapping in `sqlite-vec` or HNSW
later is contained. See [storage design notes](docs/DESIGN.md#6-storage-sqlite--brute-force-vectors).
</details>

<details>
<summary><b>Which languages are supported?</b></summary>

Python, TypeScript, TSX, JavaScript, Go, Rust and Java. Each language is one `LangSpec` entry
in `parsing/languages.py`, and grammars ship as wheels, so nothing is downloaded at runtime.
</details>

<details>
<summary><b>How are callers found without a type checker?</b></summary>

By name, scoped to the enclosing definition, preferring same-file definitions when names
collide. It is fast and language-agnostic but can over-report for common names; type-aware
resolution through language servers is on the roadmap.
</details>

## Roadmap

- [ ] LLM-written chunk context through MCP sampling (the client's model pays for it)
- [ ] Speed/quality benchmark across embedding models, including quantised ones
- [ ] File watching instead of explicit re-indexing
- [ ] Type-aware call resolution via language servers
- [ ] More grammars: C#, Ruby, PHP, Kotlin
- [ ] Larger multi-repository benchmark built from real issue → fix pairs

## Acknowledgements

repomind builds on published ideas: structural chunking from
[cAST](https://arxiv.org/abs/2506.15655) (Zhang et al., 2025),
[Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) (Anthropic, 2024),
[Reciprocal Rank Fusion](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf)
(Cormack et al., 2009), [aider's repo map](https://aider.chat/2023/10/22/repomap.html), and the
Merkle-tree index sync described by
[Cursor](https://cursor.com/blog/secure-codebase-indexing). Parsing by
[tree-sitter](https://tree-sitter.github.io/), local inference by
[fastembed](https://github.com/qdrant/fastembed), protocol by the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## License

[MIT](LICENSE) © Divyansh Sahariya
