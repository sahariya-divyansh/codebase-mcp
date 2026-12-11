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

```text
index   discover (.gitignore aware)
          -> Merkle diff against the stored snapshot
          -> tree-sitter parse -> symbols, call references, imports
          -> cAST chunking + contextual header
          -> SQLite: chunks, FTS5 index, symbols, refs, notes
          -> embed only chunks whose content hash has no cached vector

search  query -> BM25 | dense | exact symbol
          -> Reciprocal Rank Fusion -> filters -> optional rerank -> per-file cap

task    search -> rank files -> pick symbols -> expand one hop on the call graph
          -> fit a token budget (full / preview / signature)
          -> order best-first and second-best-last -> brief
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

```text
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

### 7. Task context: a localization funnel, not another search

An agent asked to fix a bug does not want ten search results; it wants to know what to read.
Three findings shape `get_task_context`:

* **Narrow in stages.** Agentless (Xia et al., 2024) localises to files, then to classes or
  functions, then to edit locations, and beats agents that explore freely. CodeMonkeys (Ehrlich
  et al., Stanford 2025) likewise identifies candidate files first and then ranks them against
  each other. The funnel is implemented literally: chunk hits aggregate into a *file* ranking,
  and that ranking then weights the symbols inside those files, so a chunk in the best-ranked
  file outranks an equally similar chunk in a weaker one.
* **Show code at different depths.** LocAgent (Chen et al., ACL 2025) gives its agent folded,
  preview and full views of an entity. Here each selected symbol is rendered at the most detailed
  level that still fits the remaining budget: full source, then an eight-line preview, then the
  signature alone. Five files fit comfortably in 1,200 tokens.
* **Mind where things sit in the prompt.** *Lost in the Middle* (Liu et al., TACL 2024) shows
  models recall the start and end of a long context far better than the middle, so the brief is
  ordered strongest-first and second-strongest-last. Honest caveat: that choice is motivated by
  the paper, not validated here — measuring it needs an end-to-end agent benchmark, which is on
  the roadmap. The ranking itself is unaffected, only the reading order.

Two further details come from the data rather than a paper. Hits are expanded one hop along the
call graph, because the function that must change is often reached from the function the query
describes, and retrieval alone never surfaces callers. And test files are down-weighted in the
file ranking: for a task phrased as a change, the implementation is the answer and the test is
supporting evidence. Both decisions are visible in the issue-localization numbers below.

### 8. Memory: notes that grow rather than get rewritten

ACE (Zhang et al., Stanford, ICLR 2026) identifies two ways an agent's accumulated context
degrades: *brevity bias*, where useful specifics are summarised away, and *context collapse*,
where repeated rewriting erodes what was known. Its answer is structured incremental updates.

`remember` follows that: notes are append-only bullets scoped to the repository or a path, and
nothing ever rewrites the collection. A new note is compared against existing ones in the same
scope and the repository scope. If it adds no new tokens it is dropped; if it is a near-duplicate
the more detailed wording is kept; if it overlaps it is appended so both survive. Tests encode
each of those cases, including the brevity-bias one — a terser restatement must not replace a
detailed note.

Notes export to `.repomind/NOTES.md`, plain text that a human can review, correct and commit.
Memory an agent writes but nobody can audit is a liability, not a feature.

### 9. `query_index`: giving the model a programmable view

Recursive Language Models (Zhang, Kraska and Khattab, MIT CSAIL 2026) treat a long input as an
environment the model inspects programmatically rather than reading whole. The same idea applies
to a repository: "which public functions have no docstring?" is a question retrieval answers
badly and a `GROUP BY` answers exactly.

`query_index` exposes the schema and accepts one read-only statement. Handing a model a database
connection needs a hard boundary, so there are three: the statement must parse as a single
`SELECT` or `WITH` after comments and string literals are stripped (so neither can smuggle a
keyword past the check), it executes on a connection opened with SQLite's read-only URI flag, and
a progress handler aborts anything that runs too long. Refusals explain themselves, which matters
because the caller is a model that will otherwise retry blindly.

### 10. Embedding models

* Default: `jinaai/jina-embeddings-v2-base-code` through fastembed (ONNX on CPU), trained on
  code/natural-language pairs, 8k context, about 0.6 GB on first download.
* Lighter option: `BAAI/bge-small-en-v1.5` (67 MB), set via `REPOMIND_EMBEDDING_MODEL`.
* Offline fallback: a signed feature-hashing embedder over code sub-tokens and bigrams. It
  needs no download, so CI and air-gapped machines still get a working dense channel.
* Optional reranker: any fastembed cross-encoder via `REPOMIND_RERANKER_MODEL`.

The index records which embedder built it, and queries always use the same one. Mixing models
silently produces meaningless cosine scores.

### 11. MCP tool design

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

### 12. Security

* `read_code` and `symbol_context` resolve paths and refuse anything outside the repository root
  (tested against `../../etc/passwd`).
* `query_index` is read-only at three independent levels (see decision 9).
* The index lives in `<repo>/.repomind/` and is excluded from indexing.
* Nothing opens a network socket unless `serve --transport http` is chosen, and that binds to
  `127.0.0.1` by default.

### 13. Rejected: approximate two-stage vector search

Matryoshka Representation Learning (Kusupati et al., NeurIPS 2022) and AdANNS (Rege et al.,
NeurIPS 2023) show retrieval stages can use representations of different capacity: a coarse
vector shortlists, a full vector ranks. Code embedding models are not trained with nested
representations, so the coarse view was fitted from the index itself with PCA, and the shortlist
survivors were rescored with full vectors.

Measured on a 17,437-chunk index (Django, offline embedder, 2 vCPU):

| Shortlist | p50 | Speedup | Agreement@10 | Agreement@60 |
|---:|---:|---:|---:|---:|
| 500 | 0.71 ms | 4.5x | 0.656 | 0.511 |
| 1000 | 0.96 ms | 3.3x | 0.756 | 0.628 |
| 2000 | 1.47 ms | 2.2x | 0.825 | 0.744 |
| 4000 | 2.93 ms | 1.1x | 0.906 | 0.857 |

No setting both preserves the ranking and saves meaningful time. More decisively, the exact scan
it replaces costs 3.2 ms while embedding the query costs about 33 ms with the neural model: the
scan was never the bottleneck. The feature was removed from the query path and kept as
`eval/experiments/two_stage_search.py`, to be revisited only on a far larger corpus. Shipping it
would have traded measurable accuracy for an invisible saving.

## Evaluation

Two benchmarks.

**Retrieval ablation.** `eval/run_eval.py` indexes Flask 3.1.0's `src/` twice (fixed 40-line
windows vs cAST) and runs 40 queries through each retrieval configuration. 38 queries are written
as a developer would ask ("where is the session cookie signed with the secret key"); 3 are bare
identifiers. A hit is relevant when its lines overlap a labelled definition.

**Issue localization.** The harder and more honest test: can the system find the file a real
change touched, from a description written before the fix existed? Curated datasets such as
SWE-bench cover a fixed set of repositories and need a large download, so
`eval/build_issue_benchmark.py` generates the benchmark from any repository instead. A mature
project's changelog describes each fix in prose, tagged with an issue or pull-request number, and
git history records which files that fix touched; joining the two yields labelled items for free.
It handles both reStructuredText and Markdown changelogs and maps historical paths onto the
current tree, since repositories get restructured. 163 items were mined across Flask, Werkzeug
and Click.

`eval/run_localization.py` then scores file-level localization for each strategy, always
alongside a *most-common-file baseline*. That baseline is not decoration: in Click, answering
`core.py` every time scores 0.41, so a system scoring 0.48 has barely earned its index.

Every metric carries a bootstrap 95% confidence interval. ARES (Saad-Falcon et al., Stanford,
NAACL 2024) makes the same argument for RAG evaluation — with a few dozen items, point estimates
move several points on resampling, and an interval is the difference between "better" and
"better on this sample". It is what shows the Werkzeug result to be a three-way tie rather than
a win.

Caveats that belong next to the numbers: changelog wording is written by maintainers who know the
fix and can name the module; commits found by issue number can include unrelated follow-ups; and
ground-truth files skew toward large modules, which is exactly why the baseline is reported.

Limitations, stated plainly:

* The retrieval ablation uses one corpus and 40 queries labelled by the author. Differences under
  about 0.05 are noise.
* Localization is measured at file level, not at the function or line level.
* The ordering of the task brief (best first and last) is motivated by published results but not
  validated here; it needs an end-to-end agent evaluation.
* The chunk-size sweep above was run with the offline hashing embedder; the README table uses the
  neural embedder and comes from the `Retrieval benchmark` GitHub Action. Both are in
  `eval/results.md`, and the conclusions (AST > lines, hybrid > single, PageRank prior off) hold
  for both.
* Line-window chunks get credit for any overlap with a target, which favours the baseline.

## Roadmap

* An end-to-end agent evaluation, to test the ordering, budget and expansion choices against task
  success rather than retrieval proxies.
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
* Xia et al. *Agentless: Demystifying LLM-based Software Engineering Agents*, 2024.
  arXiv:2407.01489
* Ehrlich et al. *CodeMonkeys: Scaling Test-Time Compute for Software Engineering*, Stanford,
  2025. arXiv:2501.14723
* Chen et al. *LocAgent: Graph-Guided LLM Agents for Code Localization*, ACL 2025.
  arXiv:2503.09089
* Liu et al. *Lost in the Middle: How Language Models Use Long Contexts*, Stanford, TACL 2024.
  arXiv:2307.03172
* Zhang et al. *Agentic Context Engineering: Evolving Contexts for Self-Improving Language
  Models*, Stanford, ICLR 2026. arXiv:2510.04618
* Zhang, Kraska, Khattab. *Recursive Language Models*, MIT CSAIL, 2026. arXiv:2512.24601
* Saad-Falcon et al. *ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation
  Systems*, Stanford, NAACL 2024. arXiv:2311.09476
* Kusupati et al. *Matryoshka Representation Learning*, NeurIPS 2022. arXiv:2205.13147
* Rege et al. *AdANNS: A Framework for Adaptive Semantic Search*, NeurIPS 2023. arXiv:2305.19435
