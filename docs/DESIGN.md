# Design notes

This document records the main decisions behind repomind, the alternatives that were considered,
and what the benchmark says about each. It doubles as a reading list.

## Goals and constraints

1. **Zero cost, local first.** No API keys, no hosted vector database, no GPU. Code never leaves
   the machine. This rules out the most common design for code search MCP servers, which embed
   with a paid API and store vectors in a managed database.
2. **Useful to an agent, not just a human.** Tool output lands in a context window, so it must be
   small, precise and anchored to `path:line`.
3. **Measured, not assumed.** Every retrieval technique is behind a flag and covered by the
   ablation in `eval/`.

## Pipeline

```
discover (.gitignore aware)
  -> Merkle diff against the stored snapshot
  -> tree-sitter parse -> symbols, call references, imports
  -> cAST chunking + contextual header
  -> SQLite: chunks, FTS5 index, symbols, refs
  -> embed only chunks whose content hash has no cached vector
query
  -> BM25 (FTS5)  -> ranked list
  -> dense cosine -> ranked list
  -> exact symbol -> ranked list
  -> Reciprocal Rank Fusion -> filters -> optional cross-encoder -> per-file diversity cap
```

## Decisions

### 1. Chunking: AST-aware split-then-merge (cAST)

Fixed-size line windows cut functions in half and glue unrelated code together. cAST
(Zhang et al., 2025) walks the syntax tree, greedily packs sibling nodes up to a budget, and
recurses into any node that is too large on its own. Chunks end on syntactic boundaries.

The budget counts **non-whitespace characters**, as the paper recommends: two 40-line blocks can
hold very different amounts of code, while character counts track information content.

The budget was tuned on the benchmark (offline embedder, BM25 + dense + symbols):

| Budget (chars) | Chunks | Hit@1 | Recall@5 | MRR | nDCG@10 |
|---:|---:|---:|---:|---:|---:|
| 600 | 621 | 0.525 | 0.800 | 0.645 | 0.667 |
| 900 | 397 | 0.500 | 0.875 | 0.649 | 0.681 |
| **1200** | **301** | **0.575** | **0.900** | **0.696** | **0.727** |
| 1500 | 235 | 0.450 | 0.875 | 0.623 | 0.649 |
| 2000 | 178 | 0.550 | 0.900 | 0.693 | 0.709 |

1200 is the default. With 40 queries the differences between neighbouring settings are within
noise; the clear signal is that very small chunks lose context and recall.

### 2. Contextual headers without an LLM

Anthropic's Contextual Retrieval prepends an LLM-written summary to each chunk before embedding
and BM25 indexing, and reports 35-49% fewer retrieval failures. For code, much of that context is
available deterministically from the syntax tree, so every chunk carries:

```
# file: src/flask/sessions.py
# in class SecureCookieSessionInterface: class SecureCookieSessionInterface(SessionInterface)
# defines: SecureCookieSessionInterface.get_signing_serializer
```

A fragment from the middle of a 300-line method still says which method and class it belongs to.
This costs nothing at index time. LLM-written context (via MCP sampling, so the client's model
pays for it) is on the roadmap.

### 3. Hybrid retrieval with Reciprocal Rank Fusion

* **BM25** (SQLite FTS5) wins on exact identifiers, error messages and config keys.
* **Dense vectors** win when the query describes intent in words that do not appear in the code.
* **Symbol lookup** returns the definition itself when the query is a compound identifier
  (`Config.from_pyfile`, `getUserById`).

The lists are merged with RRF, `score = sum(1 / (60 + rank))` (Cormack, Clarke and Buettcher,
2009). RRF uses ranks only, so BM25 scores and cosine similarities never have to be calibrated
against each other. Weighted score blending can beat RRF, but only with a labelled set large
enough to tune the weights, and it breaks when score distributions drift between queries.

**Code-aware tokenisation.** FTS5's tokenizer splits `snake_case` but not `camelCase`. Indexed
text is therefore augmented with split identifiers (`getUserById` -> `get user by id`), and query
terms are expanded the same way.

### 4. Graph: symbol references + PageRank

Every call site becomes an edge from the calling file to the file that defines the name. Edges
are weighted the way aider's repo map does: square root of reference count, boosted for long
compound names, damped for private names and names defined in more than five places (`get`,
`run`). PageRank over this graph ranks files by how much the rest of the code depends on them.
Personalised PageRank, seeded with the files an agent is working on, finds what is structurally
close to them.

PageRank is about 30 lines of NumPy power iteration in `pagerank.py`. networkx's implementation
requires scipy, a large dependency for one small algorithm.

**Finding: PageRank as a retrieval prior did not help.** Multiplying fused scores by
`1 + 0.1 * sqrt(rank / max_rank)` improved 2 queries and hurt 6 with the offline embedder, and
dropped MRR from 0.850 to 0.817 with the neural one, so it is off by default. Central
files are not more likely to answer a specific question. The graph is still the right tool for
the repo map (orientation) and for caller/callee navigation (impact analysis).

### 5. Incremental indexing: Merkle tree + content-addressed embeddings

Files are leaves hashed by content, and directories hash their children. Comparing the stored tree
with the current one walks only the branches whose hashes differ: an unchanged repository costs a
single root comparison. Cursor describes the same approach for syncing its index.

Embeddings are cached by **chunk content hash**, not by file. Editing one function in a large file
re-embeds only the chunks whose text changed (verified in
`test_embedding_cache_reuses_unchanged_chunks`). Embedding is by far the most expensive step,
so this matters more than parse speed.

### 6. Storage: SQLite + brute-force vectors

One file holds chunks, an FTS5 BM25 index, symbols, references and vectors. WAL mode lets the
server read while a re-index writes. Vectors are loaded into a NumPy matrix and searched by exact
cosine similarity.

Exact search over 100k chunks of 768-dim float32 vectors is one ~300 MB matrix-vector product,
tens of milliseconds on a laptop. An approximate index (HNSW, `sqlite-vec`) only pays off beyond
that scale and adds recall loss plus a native dependency. The `Store.vector_matrix` interface is
the seam to swap one in.

### 7. Embedding models

* Default: `jinaai/jina-embeddings-v2-base-code` through fastembed (ONNX on CPU), trained on
  code/natural-language pairs, 8k context, about 0.6 GB on first download.
* Lighter option: `BAAI/bge-small-en-v1.5` (67 MB), set via `REPOMIND_EMBEDDING_MODEL`.
* Offline fallback: a signed feature-hashing embedder over code sub-tokens and bigrams. It
  needs no download, so CI and air-gapped machines still get a working dense channel.
* Optional reranker: any fastembed cross-encoder via `REPOMIND_RERANKER_MODEL`.

The index records which embedder built it, and queries always use the same one. Mixing models
silently produces meaningless cosine scores.

### 8. MCP tool design

Following Anthropic's *Writing effective tools for agents* and Block's MCP playbook:

* **Workflow-shaped tools, not table-shaped ones.** Seven tools, each answering a question an
  agent actually asks: index, search, find a definition, inspect impact, get an overview, read
  lines, check status.
* **Token budgets everywhere.** Hits are trimmed to 60 lines, `read_code` caps at 400 lines,
  `repo_map` binary-searches how many symbols fit in `max_tokens`, and a per-file cap stops one
  large file from crowding out the rest.
* **Markdown with `path:line` anchors.** Cheaper than JSON in tokens, and every claim can be
  followed up.
* **Tool annotations.** Everything except `index_repository` is `readOnlyHint`, so clients can
  auto-approve those calls.
* **Actionable errors.** Expected failures raise `ToolError` with a fix ("call
  `index_repository` first"). Unexpected exceptions are reported without their text, so
  internals do not leak into the model's context.

### 9. Security

* `read_code` and `symbol_context` resolve paths and refuse anything outside the repository root
  (tested against `../../etc/passwd`).
* The index lives in `<repo>/.repomind/` and is excluded from indexing.
* Nothing opens a network socket unless `serve --transport http` is chosen, and that binds to
  `127.0.0.1` by default.

## Evaluation

`eval/run_eval.py` indexes Flask 3.1.0's `src/` twice (fixed 40-line windows vs cAST) and runs
40 queries through each retrieval configuration. 38 queries are written as a developer would ask
("where is the session cookie signed with the secret key"); 3 are bare identifiers. A hit is
relevant when its lines overlap a labelled definition.

Limitations, stated plainly:

* One corpus, 40 queries, labelled by the author. Differences under about 0.05 are noise.
* The chunk-size sweep above was run with the offline hashing embedder; the README table uses the
  neural embedder and comes from the `Retrieval benchmark` GitHub Action. Both are in
  `eval/results.md`, and the conclusions (AST > lines, hybrid > single, PageRank prior off) hold
  for both.
* Line-window chunks get credit for any overlap with a target, which favours the baseline.

## Roadmap

* LLM-written chunk context through MCP sampling (the client's model pays the cost).
* Type-aware call resolution through language servers, replacing name matching.
* `watch` mode for file-system events instead of an explicit re-index.
* More grammars (C#, Ruby, PHP, Kotlin), each a single `LangSpec` entry.
* A larger, multi-repository benchmark built from real issue-to-fix pairs.

## References

* Zhang et al. *cAST: Enhancing Code Retrieval-Augmented Generation with Structural Chunking via
  Abstract Syntax Tree*, 2025. arXiv:2506.15655
* Anthropic. *Introducing Contextual Retrieval*, 2024.
* Cormack, Clarke, Buettcher. *Reciprocal Rank Fusion outperforms Condorcet and individual rank
  learning methods*, SIGIR 2009.
* Aider. *Building a better repository map with tree-sitter*, 2023.
* Cursor. *Securely indexing large codebases* (Merkle-tree sync, content-hash embedding cache).
* Anthropic. *Writing effective tools for agents — with agents*, 2025.
* Block. *Block's playbook for designing MCP servers*, 2025.
