"""The evaluation harness is part of the claims this project makes, so it is tested too."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))

from build_issue_benchmark import clean, entry_pattern, resolve
from run_localization import ci, load


def test_bootstrap_interval_brackets_the_mean() -> None:
    mean, lo, hi = ci([1.0] * 7 + [0.0] * 3)
    assert mean == pytest.approx(0.7)
    assert lo < mean < hi


def test_interval_is_wider_for_a_smaller_sample() -> None:
    _, lo_small, hi_small = ci([1.0, 0.0] * 5)
    _, lo_big, hi_big = ci([1.0, 0.0] * 100)
    assert (hi_small - lo_small) > (hi_big - lo_big)


def test_unanimous_results_give_a_degenerate_interval() -> None:
    assert ci([1.0] * 20) == (1.0, 1.0, 1.0)


def test_changelog_entries_split_on_the_dialect_bullet() -> None:
    rst = "-   First entry :issue:`1`\n-   Second entry\n    continues here :pr:`2`\n"
    assert len(entry_pattern("-   ").findall(rst)) == 2
    md = "- First {issue}`1`\n- Second {pr}`2`\n"
    assert len(entry_pattern("- ").findall(md)) == 2


def test_clean_strips_markup_but_keeps_the_sentence() -> None:
    assert clean("Fix ``send_file`` on Windows. :issue:`1234`") == "Fix send_file on Windows"


def test_historical_paths_resolve_onto_the_current_tree() -> None:
    current = {"src/flask/app.py", "src/flask/cli.py"}
    by_name = {"app.py": ["src/flask/app.py"], "cli.py": ["src/flask/cli.py"]}
    assert resolve("flask/app.py", current, by_name) == "src/flask/app.py"
    assert resolve("src/flask/cli.py", current, by_name) == "src/flask/cli.py"
    assert resolve("docs/conf.py", current, by_name) is None


def test_ambiguous_basenames_are_not_guessed() -> None:
    current = {"a/utils.py", "b/utils.py"}
    by_name = {"utils.py": ["a/utils.py", "b/utils.py"]}
    assert resolve("old/utils.py", current, by_name) is None


def test_shipped_benchmarks_are_well_formed() -> None:
    root = Path(__file__).resolve().parents[1] / "eval"
    files = sorted(root.glob("*_issues.jsonl"))
    assert files, "no mined benchmarks are committed"
    for path in files:
        items = load(path)
        assert len(items) >= 10
        for item in items:
            assert item.query.strip() and item.files
            assert all(f.endswith(".py") for f in item.files)


def test_benchmark_builder_runs_end_to_end(tmp_path: Path) -> None:
    """Mine a tiny synthetic repository, so the generator itself is covered."""
    repo = tmp_path / "proj"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "widget.py").write_text("def build():\n    return 1\n")
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "Test")
    run("add", "-A")
    run("commit", "-qm", "Make the widget build correctly (#42)")
    (repo / "CHANGES.rst").write_text(
        "Version 1.0\n-----------\n\n-   The widget builds correctly on first run. :issue:`42`\n"
    )
    out = tmp_path / "bench.jsonl"
    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "eval" / "build_issue_benchmark.py"),
            "--repo",
            str(repo),
            "--out",
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert rows == [
        {
            "query": "The widget builds correctly on first run",
            "files": ["src/widget.py"],
            "refs": ["42"],
        }
    ]
