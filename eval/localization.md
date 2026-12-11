# Issue localization

Each item is a real changelog entry paired with the source files that the linked commits
actually changed, mined by `eval/build_issue_benchmark.py`. Intervals are bootstrap 95% CIs.

### flask

29 issues · 83 files indexed · embedder `hashing-1024` · most common ground-truth file `src/flask/app.py`

| Strategy | Hit@1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| most-common-file baseline | 0.38 <sub>[0.21, 0.55]</sub> | 0.38 <sub>[0.21, 0.55]</sub> | 0.38 <sub>[0.21, 0.55]</sub> | 0.38 <sub>[0.21, 0.55]</sub> |
| BM25 only | 0.45 <sub>[0.28, 0.62]</sub> | 0.79 <sub>[0.62, 0.93]</sub> | 0.79 <sub>[0.62, 0.93]</sub> | 0.62 <sub>[0.49, 0.75]</sub> |
| search_code (hybrid) | 0.59 <sub>[0.41, 0.76]</sub> | 0.76 <sub>[0.59, 0.90]</sub> | 0.83 <sub>[0.69, 0.93]</sub> | 0.70 <sub>[0.56, 0.83]</sub> |
| get_task_context | 0.62 <sub>[0.45, 0.79]</sub> | 0.83 <sub>[0.69, 0.97]</sub> | 1.00 <sub>[1.00, 1.00]</sub> | 0.75 <sub>[0.63, 0.86]</sub> |

### werkzeug

14 issues · 143 files indexed · embedder `hashing-1024` · most common ground-truth file `src/werkzeug/http.py`

| Strategy | Hit@1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| most-common-file baseline | 0.14 <sub>[0.00, 0.36]</sub> | 0.14 <sub>[0.00, 0.36]</sub> | 0.14 <sub>[0.00, 0.36]</sub> | 0.14 <sub>[0.00, 0.36]</sub> |
| BM25 only | 0.57 <sub>[0.29, 0.79]</sub> | 0.57 <sub>[0.29, 0.79]</sub> | 0.64 <sub>[0.43, 0.86]</sub> | 0.59 <sub>[0.31, 0.81]</sub> |
| search_code (hybrid) | 0.57 <sub>[0.29, 0.86]</sub> | 0.64 <sub>[0.43, 0.86]</sub> | 0.64 <sub>[0.43, 0.86]</sub> | 0.61 <sub>[0.36, 0.86]</sub> |
| get_task_context | 0.57 <sub>[0.29, 0.79]</sub> | 0.57 <sub>[0.29, 0.79]</sub> | 0.64 <sub>[0.43, 0.86]</sub> | 0.59 <sub>[0.32, 0.82]</sub> |

### click

120 issues · 91 files indexed · embedder `hashing-1024` · most common ground-truth file `src/click/core.py`

| Strategy | Hit@1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| most-common-file baseline | 0.41 <sub>[0.32, 0.49]</sub> | 0.41 <sub>[0.32, 0.49]</sub> | 0.41 <sub>[0.32, 0.49]</sub> | 0.41 <sub>[0.32, 0.49]</sub> |
| BM25 only | 0.47 <sub>[0.38, 0.57]</sub> | 0.86 <sub>[0.79, 0.92]</sub> | 0.92 <sub>[0.87, 0.96]</sub> | 0.66 <sub>[0.61, 0.73]</sub> |
| search_code (hybrid) | 0.48 <sub>[0.40, 0.57]</sub> | 0.83 <sub>[0.77, 0.90]</sub> | 0.93 <sub>[0.88, 0.97]</sub> | 0.67 <sub>[0.61, 0.73]</sub> |
| get_task_context | 0.82 <sub>[0.76, 0.89]</sub> | 0.96 <sub>[0.92, 0.99]</sub> | 0.98 <sub>[0.96, 1.00]</sub> | 0.89 <sub>[0.85, 0.94]</sub> |

