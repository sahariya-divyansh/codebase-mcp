from __future__ import annotations

from pathlib import Path

import pytest

from repomind.cli import main


def test_cli_index_search_map(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("REPOMIND_EMBEDDER", "hashing")
    monkeypatch.delenv("REPOMIND_DB", raising=False)

    assert main(["index", str(repo)]) == 0
    assert "6 added" in capsys.readouterr().out

    assert main(["search", "token bucket rate limiter", "--path", str(repo), "-k", "2"]) == 0
    assert "core/lib.rs" in capsys.readouterr().out

    assert main(["map", str(repo), "--tokens", "200"]) == 0
    assert ":" in capsys.readouterr().out
