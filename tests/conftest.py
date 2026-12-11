from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from repomind.config import Settings
from repomind.embeddings import HashingEmbedder
from repomind.workspace import Workspace

FIXTURE = Path(__file__).parent / "fixtures" / "sample_repo"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    dest = tmp_path / "repo"
    shutil.copytree(FIXTURE, dest)
    return dest


@pytest.fixture
def workspace(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    monkeypatch.delenv("REPOMIND_DB", raising=False)
    ws = Workspace(repo, Settings(embedder="hashing"), embedder=HashingEmbedder())
    ws.index()
    return ws
