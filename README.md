<div align="center">

# repomind

**Local-first codebase knowledge for AI agents, served over MCP.**

One call gives an agent the files, functions, callers and callees it needs for a task — inside a token budget, with no API keys.

[![CI](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/ci.yml)
[![Benchmark](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/eval.yml/badge.svg)](https://github.com/sahariya-divyansh/codebase-mcp/actions/workflows/eval.yml)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%E2%80%93%203.13-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-server-6a4ce2)](https://modelcontextprotocol.io)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f)](LICENSE)

[<img src="https://cursor.com/deeplink/mcp-install-dark.svg" alt="Add repomind to Cursor" height="32">](https://cursor.com/en/install-mcp?name=repomind&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJnaXQraHR0cHM6Ly9naXRodWIuY29tL3NhaGFyaXlhLWRpdnlhbnNoL2NvZGViYXNlLW1jcCIsIi0td2l0aCIsImZhc3RlbWJlZCIsInJlcG9taW5kIiwic2VydmUiXX0%3D)
[<img src="https://img.shields.io/badge/VS_Code-Install_repomind-0098FF?style=for-the-badge&logo=visualstudiocode&logoColor=white" alt="Install repomind in VS Code" height="32">](https://insiders.vscode.dev/redirect/mcp/install?name=repomind&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22git%2Bhttps%3A%2F%2Fgithub.com%2Fsahariya-divyansh%2Fcodebase-mcp%22%2C%22--with%22%2C%22fastembed%22%2C%22repomind%22%2C%22serve%22%5D%7D)

[Quick start](#quick-start) · [Results](#results) · [How it works](#how-it-works) · [Tools](#tools) · [Research](#research-behind-it) · [Design notes](docs/DESIGN.md)

</div>

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <img alt="repomind architecture: an MCP client calls the repomind server; index_repository runs an incremental pipeline into one SQLite file holding files, symbols, chunks, vectors and notes; search_code fuses BM25, dense and symbol retrieval with reciprocal rank fusion; get_task_context funnels that evidence from files to symbols, expands along the call graph and fits a token budget; repo_map and symbol_context use a PageRank-ranked call graph." src="docs/assets/architecture-light.svg" width="100%">
</picture>

## Why

Coding agents spend most of their context window *finding* code: grepping, opening the wrong
files, re-reading the same modules. repomind indexes a repository the way the best code search
systems do, then answers the question agents actually have — *what do I need to read to do this?*

- **One call, not ten.** `get_task_context("the session cookie is not set on a redirect")` returns
  the right files, the functions inside them, and the callers and callees around them, packed
  into a token budget. On 120 real Click issues it names the correct file first **82%** of the
  time, against 48% for ordinary search.
- **Finds code by meaning and by name.** BM25, dense vectors and exact symbol lookup, fused with
  Reciprocal Rank Fusion.
- **Never cuts a function in half.** Chunks follow the syntax tree
  ([cAST](https://arxiv.org/abs/2506.15655)), and each carries its file, class and signature.
- **Knows who calls what.** A call-reference graph powers caller/callee navigation and a
  PageRank-ranked repo map.
- **Remembers what it learned.** Agents save repository facts with `remember`; they come back
  automatically in the next task brief and are written to a reviewable `NOTES.md`.
- **Answers questions retrieval cannot.** `query_index` runs guarded read-only SQL over the
  index: largest files, most-called functions, undocumented public symbols.
- **Costs nothing and stays local.** No API keys, no vector database, no GPU. One SQLite file.

## Results

Two benchmarks, both reproducible, both reporting a baseline so the numbers mean something.

### Finding the right file for a real issue

Most localization benchmarks need a curated dataset. repomind builds one from any repository's
own history instead: `eval/build_issue_benchmark.py` pairs each tagged changelog entry — a
problem described in prose, written without reference to the code — with the source files the
linked commits actually changed. **163 issues across three repositories**, no downloads, no keys.

Numbers below use the offline embedder, so they run anywhere; the
[benchmark workflow](.github/workflows/eval.yml) reruns the same comparison with the neural code
model. Every strategy sees the same index, so the comparison between them is like for like.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/localization-dark.svg">
  <img alt="Hit@1 with bootstrap 95% intervals on issues mined from each repository. On click (120 issues) get_task_context scores 0.82 against 0.48 for search_code and 0.41 for the most-common-file baseline. On flask (29 issues) 0.62 against 0.59 and 0.38. On werkzeug (14 issues) search and task context tie at 0.57 against a 0.14 baseline." src="docs/assets/localization-light.svg" width="100%">
</picture>

- On the largest sample the funnel is decisively better, and the intervals do not overlap:
  **0.82 [0.76, 0.89] vs 0.48 [0.40, 0.57]**.
- On Flask it is slightly ahead, within noise on Hit@1 but ahead on Recall@5 (1.00 vs 0.83).
- On Werkzeug, 14 items, every strategy ties. Reported, not hidden: that is what a small sample
  looks like, and it is why every figure here carries a bootstrap interval.

Full tables, including MRR and Recall@k, and the embedder used:
[eval/localization.md](eval/localization.md).

### Retrieval quality: what each technique is worth

Ablation on 40 developer-style questions against Flask, with the neural code embedder.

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

Against the common "40-line chunks + vector search" setup, the default puts the right code first
**25% more often** (0.600 → 0.750) and lifts MRR from 0.746 to 0.850.

### Two things that did not work

Reported because a benchmark you only publish when it agrees with you is not a benchmark.

- **PageRank as a ranking prior.** Boosting results from structurally central files *lowered*
  MRR with both embedders. It is off by default; the graph still drives the repo map and call
  navigation. [Why](docs/DESIGN.md#4-graph-symbol-references--pagerank)
- **Approximate two-stage vector search.** A low-dimensional shortlist cut scan time but lost
  real accuracy, and at 17k chunks the exact scan takes 3 ms while embedding the query takes
  ~33 ms. The scan was never the bottleneck. repomind ships exact search.
  [Measurements](eval/experiments/two_stage_search.py)

## Quick start

**1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/)** — repomind runs
through `uvx`, so there is nothing else to install.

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

> Index this repository, then get the task context for "uploads over 10 MB fail silently" and
> tell me what you would change.

The first index downloads the embedding model once (about 0.6 GB). Drop `--with fastembed` to use
the built-in offline embedder with no download at all.

## How it works

### Indexing

| Step | What happens | Why |
|---|---|---|
| **Discover** | Walk the repo, honour `.gitignore`, skip binaries, vendored and generated files | Index source, not noise |
| **Merkle diff** | Hash every file; compare against the stored tree, walking only branches that differ | Unchanged repo = one root comparison |
| **Parse** | tree-sitter extracts definitions (scope chain, signature, docstring), call sites and imports | Python, TypeScript/TSX, JavaScript, Go, Rust, Java |
| **Chunk** | cAST packs sibling AST nodes up to a 1,200 non-whitespace-character budget, splitting nodes that are too large | Syntactically whole chunks |
| **Contextualise** | Prepend file, enclosing `class/function: signature`, and defined symbols to every chunk | LLM-free [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) |
| **Embed** | Local ONNX model; vectors keyed by chunk content hash | Edit one function, re-embed one chunk |

Django's 930-file core package indexes in 9 seconds with the offline embedder; the whole
repository, 2,987 files and 17,437 chunks, takes 31 seconds. On that index a task brief takes
about 0.6 s on the first call of a session and 50 ms afterwards.

### Retrieval

Three retrievers run on every query and merge by rank, so their incomparable scores never need
calibrating:

```math
\mathrm{RRF}(d) \;=\; \sum_{r \,\in\, \lbrace \mathrm{BM25},\ \mathrm{dense},\ \mathrm{symbol} \rbrace} \frac{1}{60 + \mathrm{rank}_r(d)}
```

- **BM25** (SQLite FTS5) catches exact identifiers, error strings and config keys. Indexed text is
  expanded with split identifiers, so `getUserById` also matches "user id".
- **Dense** cosine similarity over code embeddings catches intent when the words differ.
- **Symbol lookup** returns the definition itself when the query names one.

### Task context: the funnel

`get_task_context` is not another search. It runs the localization funnel that repository-level
agent research converges on, then spends a token budget on the result:

1. **Rank files** by aggregated chunk evidence — several independent hits beat one strong hit,
   and tests are down-weighted so the implementation leads.
2. **Pick symbols**: resolve each hit to the function or class that contains it.
3. **Expand one hop** along the call graph — callees to understand the change, callers to see its
   blast radius. Plain retrieval never surfaces these.
4. **Fit the budget**, spending it on the best candidates: full source for those, then preview,
   then signature only.
5. **Order** the brief so the strongest evidence is first and the second strongest last, because
   models attend least to the middle of a long context.

### Memory

`remember` stores a fact the code does not state — a convention, a constraint, a gotcha. Notes
accumulate and merge rather than being rewritten, so detail is never compressed away, and they
come back automatically in later task briefs. They are also exported to `.repomind/NOTES.md` so a
team can review and commit them.

### An agent session

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Agent as AI agent<br/>(Claude, Cursor)
    participant RM as repomind
    participant DB as .repomind/index.sqlite3

    Dev->>Agent: "Uploads over 10 MB fail silently"
    Agent->>RM: index_repository()
    RM->>DB: re-parse and re-embed changed files only
    RM-->>Agent: added / modified / removed
    Agent->>RM: get_task_context("uploads over 10MB fail silently")
    RM->>DB: hybrid search, then files to symbols to call graph
    RM-->>Agent: one brief: 5 files, the functions, callers and callees, notes
    Agent->>RM: remember("uploads stream through S3; the 10 MB cap is in config")
    Agent->>Dev: a plan and a diff that touch the right files
```

## Tools

| Tool | Use it to | Read-only |
|---|---|:---:|
| `get_task_context(task, token_budget, max_files)` | **Start here for any change**: the files, functions, callers and callees for one task | ✓ |
| `index_repository(path)` | Build or refresh the index; only changed files are processed | – |
| `search_code(query, limit, path_glob, language)` | Find code by description or identifier | ✓ |
| `find_symbol(name)` | Locate a definition with signature and docstring summary | ✓ |
| `symbol_context(name)` | A symbol's source, its callers and its callees | ✓ |
| `repo_map(focus_paths, max_tokens)` | Ranked overview of the most important files and definitions | ✓ |
| `query_index(sql, limit)` | Read-only SQL over the index: counts, rankings, joins | ✓ |
| `remember(fact, scope)` | Save a durable fact about this repository | – |
| `read_code(path, start_line, end_line)` | Read exact lines (for clients without file access) | ✓ |
| `index_status()` | What is indexed, with which embedder, and when | ✓ |

Also exposed: the resource `repomind://repo-map` and the prompts `onboard` and
`trace_feature(feature)`.

<details>
<summary><b>Example: <code>get_task_context</code> on Flask</b></summary>

````markdown
# Task context: the session cookie is not set when the response is a redirect

## Where to look
1. `src/flask/sessions.py`
2. `src/flask/app.py`
3. `tests/test_basic.py`

## Known about this repository
- Session signing uses itsdangerous; the salt is 'cookie-session'. _(src/flask/sessions.py)_

<sub>5 sections (2 full, 2 signature, 1 preview) · about 1194 of 1200 tokens · most relevant first and last</sub>

## Code

### `src/flask/sessions.py:350-398` — **SecureCookieSessionInterface.save_session** (method)
<sub>matches the task</sub>

```python
    def save_session(self, app, session, response) -> None:
        ...
```
````

</details>

<details>
<summary><b>Example: <code>query_index</code></b></summary>

```sql
SELECT f.path, count(*) AS undocumented
FROM symbols s JOIN files f ON f.id = s.file_id
WHERE s.docstring = '' AND s.kind IN ('function', 'method') AND s.name NOT LIKE '\_%' ESCAPE '\'
GROUP BY f.path ORDER BY undocumented DESC
```

Writes are refused by a parser check, a read-only connection and a query timeout.

</details>

## Research behind it

Every technique here comes from published work, and every one is measured rather than assumed.

| Idea | Source | What it became | Measured effect |
|---|---|---|---|
| Structural chunking | [cAST](https://arxiv.org/abs/2506.15655), CMU 2025 | AST split-then-merge chunker | Hit@1 0.600 → 0.750 with hybrid search |
| Contextual retrieval | [Anthropic, 2024](https://www.anthropic.com/news/contextual-retrieval) | Deterministic scope headers on every chunk | Shipped; no separate ablation |
| Rank fusion | [Cormack et al., SIGIR 2009](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf) | BM25 + dense + symbol fusion | Best single config in the ablation |
| Repo map by graph rank | [aider, 2023](https://aider.chat/2023/10/22/repomap.html) | PageRank over call references | Good for orientation; **bad as a ranking prior** |
| Hierarchical localization | [Agentless](https://arxiv.org/abs/2407.01489) 2024; [CodeMonkeys](https://arxiv.org/abs/2501.14723), Stanford 2025 | `get_task_context`: files → symbols → lines | Hit@1 0.48 → 0.82 on 120 Click issues |
| Multi-level code views | [LocAgent](https://arxiv.org/abs/2503.09089), ACL 2025 | full / preview / signature under a budget | Lets 5 files fit in 1,200 tokens |
| Position in long context | [Lost in the Middle](https://arxiv.org/abs/2307.03172), Stanford, TACL 2024 | Best evidence first, second-best last | Implemented; needs an end-to-end agent eval |
| Evolving context, not rewritten | [ACE](https://arxiv.org/abs/2510.04618), Stanford, ICLR 2026 | `remember`: grow-and-refine notes | Tested against brevity bias and collapse |
| Programmatic access to a large corpus | [Recursive Language Models](https://arxiv.org/abs/2512.24601), MIT CSAIL 2026 | `query_index` read-only SQL | Answers questions retrieval cannot |
| Confidence intervals in RAG eval | [ARES](https://arxiv.org/abs/2311.09476), Stanford, NAACL 2024 | Bootstrap 95% CIs on every metric | Shows the Werkzeug result is a tie |
| Adaptive representation capacity | [Matryoshka](https://arxiv.org/abs/2205.13147) NeurIPS 2022; [AdANNS](https://arxiv.org/abs/2305.19435) NeurIPS 2023 | Two-stage shortlist experiment | **Rejected**: cost not where it looked |

## Configuration

| Variable | Default | Description |
|---|---|---|
| `REPOMIND_ROOT` | current directory | Repository opened on start |
| `REPOMIND_EMBEDDER` | `auto` | `auto`, `fastembed`, or `hashing` (offline) |
| `REPOMIND_EMBEDDING_MODEL` | `jinaai/jina-embeddings-v2-base-code` | Any fastembed model, e.g. `BAAI/bge-small-en-v1.5` (67 MB) |
| `REPOMIND_RERANKER_MODEL` | *(off)* | Local cross-encoder, e.g. `jinaai/jina-reranker-v1-tiny-en` |
| `REPOMIND_CHUNK_MAX_CHARS` | `1200` | Chunk budget in non-whitespace characters ([tuned](docs/DESIGN.md#1-chunking-ast-aware-split-then-merge-cast)) |
| `REPOMIND_DB` | `<repo>/.repomind/index.sqlite3` | Index location |

Add `.repomind/` to your `.gitignore` (keep `NOTES.md` if you want notes in version control).

## CLI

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
| Core approach | AST chunks + hybrid search + call graph + task funnel | Embedding search in a vector database | Language servers, symbol-level tools |
| External services | None | Embedding provider + Milvus / Zilliz | Per-language language servers |
| Find code by meaning | ✓ | ✓ | – (symbol search) |
| One-call task context | ✓ | – | – |
| Callers / references | ✓ name-based | – | ✓ type-aware |
| Symbol-level editing | – | – | ✓ |

Complementary, not competing: Serena's type-aware editing pairs well with repomind's retrieval.

## Project layout

```text
src/repomind/
├── server.py           MCP tools, resource and prompts
├── context.py          the task funnel: files → symbols → graph → budget → order
├── memory.py           durable repository notes (grow-and-refine)
├── sqlguard.py         validation for agent-written SQL
├── workspace.py        one indexed repository, wired together
├── discovery.py        .gitignore-aware file walk
├── merkle.py           content-hash tree and diff
├── parsing/            language registry + generic tree-sitter walker
├── chunking.py         cAST chunker, contextual headers, line-window baseline
├── indexer.py          discover → diff → parse → chunk → store → embed
├── store.py            SQLite schema, FTS5, embedding cache, notes, read-only queries
├── embeddings.py       fastembed ONNX embedder/reranker, offline hashing embedder
├── retrieval.py        hybrid retrieval, RRF, filters, per-file diversity
├── pagerank.py         weighted personalised PageRank (NumPy)
├── graph.py            call graph, repo map, callers/callees
└── cli.py              repomind index | search | map | serve
eval/
├── build_issue_benchmark.py   mine any repo's changelog + git history into a benchmark
├── run_localization.py        file-localization scores with bootstrap intervals
├── run_eval.py                chunking × retriever ablation
└── experiments/               measured ideas that did not ship
scripts/build_figures.py       regenerates every figure in this README
```

## Development

```bash
git clone https://github.com/sahariya-divyansh/codebase-mcp && cd codebase-mcp
pip install -e ".[dev,neural]"
pytest                          # 86 tests, incl. end-to-end MCP client sessions
ruff check . && mypy src
python scripts/build_figures.py # after changing the pipeline or results
```

CI runs lint, type checks and tests on Linux, macOS and Windows for Python 3.10–3.13, and fails
if the committed figures are stale.

## FAQ

<details>
<summary><b>Does my code leave my machine?</b></summary>

No. Parsing, embedding, storage and search all run locally. The only network access is the
one-time model download, and none at all with the offline embedder. The HTTP transport binds to
`127.0.0.1`.

</details>

<details>
<summary><b>Is letting an agent run SQL safe?</b></summary>

`query_index` accepts one statement, which must parse as a read-only `SELECT` or `WITH` after
comments and string literals are stripped; it runs on a connection opened with SQLite's read-only
flag, and a progress handler stops anything that runs too long. Writes, `PRAGMA`, `ATTACH` and
`load_extension` are refused with an explanation. There are tests for each of those.

</details>

<details>
<summary><b>What stops the notes file filling up with junk?</b></summary>

A note that repeats one already stored is merged instead of added, a note that adds nothing new
is dropped, and a note that overlaps an existing one is appended so neither loses detail. Notes
are plain text in `.repomind/NOTES.md` — read them, edit them, delete what is wrong.

</details>

<details>
<summary><b>How fast is indexing?</b></summary>

Parsing and chunking are near-instant. Embedding dominates: the benchmark job embedded 573 chunks
in about 13 minutes on a 2-vCPU runner with the 0.6 GB code model, download included. It is a
one-time cost, since re-indexing only embeds chunks whose content changed. For large repositories
use `REPOMIND_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` or the offline embedder.

</details>

<details>
<summary><b>Why SQLite and exact vector search instead of a vector database?</b></summary>

Measured, not assumed: at 17,437 chunks an exact scan takes 3 ms while embedding the query takes
about 33 ms. An approximate index would optimise the part that is already cheap, and cost recall.
See [the experiment](eval/experiments/two_stage_search.py).

</details>

<details>
<summary><b>Which languages are supported?</b></summary>

Python, TypeScript, TSX, JavaScript, Go, Rust and Java. Each is one `LangSpec` entry in
`parsing/languages.py`, and grammars ship as wheels, so nothing is downloaded at runtime.

</details>

<details>
<summary><b>How are callers found without a type checker?</b></summary>

By name, scoped to the enclosing definition, preferring same-file definitions when names collide.
Fast and language-agnostic, but it can over-report for common names; type-aware resolution
through language servers is on the roadmap.

</details>

## Roadmap

- [ ] Type-aware call resolution via language servers
- [ ] An end-to-end agent evaluation, to test the ordering and budget choices against task success
- [ ] File watching instead of explicit re-indexing
- [ ] More grammars: C#, Ruby, PHP, Kotlin
- [ ] Mined benchmarks for more repositories, and a larger multi-language set

## Acknowledgements

Built on the published work listed in [Research behind it](#research-behind-it). Parsing by
[tree-sitter](https://tree-sitter.github.io/), local inference by
[fastembed](https://github.com/qdrant/fastembed), protocol by the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## License

[MIT](LICENSE) © Divyansh Sahariya
