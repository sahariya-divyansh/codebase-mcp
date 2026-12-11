"""Turn a repository's own changelog and git history into a code-localization benchmark.

Benchmarks for "find the code that needs changing" normally come from curated datasets such as
SWE-bench, which cover a fixed set of repositories and need a large download. But most mature
projects already contain the ingredients: a changelog describes each fix in prose, written
independently of the code and usually tagged with an issue or pull-request number, and git
history records which files that fix actually touched.

This script joins the two. Each benchmark item is a natural-language problem description plus
the set of source files that were really changed to resolve it. No API keys, no dataset
download, and it works on any repository with a tagged changelog.

    python eval/build_issue_benchmark.py --repo /path/to/clone --changelog CHANGES.rst \
        --source-prefix src/ --out eval/flask_issues.jsonl

Caveats worth stating when reporting numbers: changelog wording is written by maintainers who
know the fix, so it can name the module; commits found by issue number can include unrelated
follow-ups; and file frequency is skewed toward large modules, so always report the
most-common-file baseline alongside any score.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

RST_ROLE = re.compile(r":[a-z]+:`([^`]*)`")
RST_LITERAL = re.compile(r"``([^`]+)``")
MD_ROLE = re.compile(r"\{[a-z]+\}`([^`]*)`")
# Changelog dialects seen in the wild: reStructuredText bullets with :issue:`N` roles, and
# MyST-flavoured Markdown bullets with {issue}`N`.
DIALECTS = {
    "rst": ("-   ", r":(?:issue|pr|ticket):`(\d+)`"),
    "md": ("- ", r"\{(?:issue|pr)\}`(\d+)`"),
}


@dataclass(frozen=True)
class Item:
    query: str
    files: list[str]
    refs: list[str]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    ).stdout


def entry_pattern(prefix: str) -> re.Pattern[str]:
    quoted = re.escape(prefix)
    return re.compile(rf"^{quoted}(.+?)(?=\n{quoted}|\n\n|\Z)", re.S | re.M)


def clean(entry: str) -> str:
    text = MD_ROLE.sub("", RST_ROLE.sub("", entry))
    text = RST_LITERAL.sub(r"\1", text)
    return re.sub(r"\s+", " ", text).strip(" .")


def current_sources(repo: Path, prefix: str, suffixes: tuple[str, ...]) -> set[str]:
    return {
        p
        for p in git(repo, "ls-files", prefix).split()
        if p.endswith(suffixes) and not p.endswith("__init__.py")
    }


def resolve(path: str, current: set[str], by_name: dict[str, list[str]]) -> str | None:
    """Map a historical path onto a file that exists today (repos get restructured)."""
    if path in current:
        return path
    candidates = by_name.get(Path(path).name, [])
    if len(candidates) == 1:
        return candidates[0]
    tail = "/".join(Path(path).parts[-2:])
    narrowed = [c for c in candidates if c.endswith(tail)]
    return narrowed[0] if len(narrowed) == 1 else None


def files_for_reference(
    repo: Path,
    number: str,
    commit_grep: str,
    current: set[str],
    by_name: dict[str, list[str]],
    max_commits: int,
) -> set[str]:
    pattern = commit_grep.replace("{n}", number)
    commits = git(repo, "log", "--all", "--format=%H", "-E", "--grep", pattern).split()
    touched: set[str] = set()
    for sha in commits[:max_commits]:
        for raw in git(repo, "show", "--name-only", "--format=", sha).split():
            resolved = resolve(raw, current, by_name)
            if resolved:
                touched.add(resolved)
    return touched


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True, help="git clone with full history")
    ap.add_argument("--changelog", default="CHANGES.rst")
    ap.add_argument("--source-prefix", default="src/", help="only count changes under this path")
    ap.add_argument("--suffixes", nargs="+", default=[".py"])
    ap.add_argument("--dialect", choices=sorted(DIALECTS), default="rst")
    ap.add_argument("--refs", default=None, help="override: regex with one group, the issue number")
    ap.add_argument("--commit-grep", default=r"#{n}([^0-9]|$)", help="'{n}' is the issue number")
    ap.add_argument("--max-files", type=int, default=3)
    ap.add_argument("--max-commits", type=int, default=6)
    ap.add_argument("--min-words", type=int, default=6)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    bullet, default_refs = DIALECTS[args.dialect]
    refs_re = args.refs or default_refs
    changelog = (args.repo / args.changelog).read_text(encoding="utf-8", errors="replace")
    current = current_sources(args.repo, args.source_prefix, tuple(args.suffixes))
    by_name: dict[str, list[str]] = {}
    for path in current:
        by_name.setdefault(Path(path).name, []).append(path)
    print(f"{len(current)} source files under {args.source_prefix}")

    items: list[Item] = []
    seen: set[str] = set()
    for entry in entry_pattern(bullet).findall(changelog):
        refs = re.findall(refs_re, entry)
        if not refs:
            continue
        query = clean(entry)
        if len(query.split()) < args.min_words or query.lower() in seen:
            continue
        touched: set[str] = set()
        for number in refs:
            touched |= files_for_reference(
                args.repo, number, args.commit_grep, current, by_name, args.max_commits
            )
        if 1 <= len(touched) <= args.max_files:
            seen.add(query.lower())
            items.append(Item(query, sorted(touched), refs))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as fh:
        for item in items:
            fh.write(
                json.dumps({"query": item.query, "files": item.files, "refs": item.refs}) + "\n"
            )

    counts = Counter(f for item in items for f in item.files)
    top_file, top_n = counts.most_common(1)[0] if counts else ("-", 0)
    print(f"wrote {len(items)} items to {args.out}")
    print(f"distinct ground-truth files: {len(counts)}")
    print(
        f"most common file: {top_file} in {top_n} items ({top_n / max(1, len(items)):.1%} baseline)"
    )


if __name__ == "__main__":
    main()
