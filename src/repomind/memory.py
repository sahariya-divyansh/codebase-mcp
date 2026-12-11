"""Durable repository notes: the things an agent learns that the code does not say.

Motivated by ACE (Agentic Context Engineering, Zhang et al., ICLR 2026), which treats context as
an evolving playbook and warns about two failure modes: *brevity bias*, where useful detail is
compressed away, and *context collapse*, where repeated rewriting erodes what was already known.
ACE's answer is structured, incremental updates -- grow and refine, never rewrite wholesale.

So notes here are append-only bullets scoped to the repository or to a path. A new note that
closely duplicates an existing one in the same scope merges into it instead of being added again;
everything else accumulates. Nothing rewrites the collection as a whole, so detail survives.

Notes live in the index and export to ``.repomind/NOTES.md`` so a team can review and commit them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from repomind.store import Note, Store
from repomind.text import STOPWORDS, query_terms

# Jaccard overlap above which two notes in the same scope are treated as the same fact.
DUPLICATE_AT = 0.8
# ...and below which they are clearly different. Between the two, the shorter is folded in.
DISTINCT_BELOW = 0.45
MAX_NOTE_CHARS = 600


@dataclass(frozen=True)
class RememberResult:
    note: Note
    action: str  # "added" | "merged"


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_]+", text.lower()) if w not in STOPWORDS and len(w) > 2}


def _similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _preferred_scope(existing: str, incoming: str) -> str:
    """A fact about one file is more useful filed there than against the whole repository."""
    return existing if existing != "repo" else incoming


def remember(store: Store, text: str, scope: str = "repo") -> RememberResult:
    """Store a note, merging it into a near-duplicate in the same scope rather than repeating it."""
    text = re.sub(r"\s+", " ", text).strip()[:MAX_NOTE_CHARS]
    if not text:
        raise ValueError("note text is empty")
    scope = scope.strip() or "repo"

    # Look in this scope and in the repository-wide scope, so the same fact filed once against a
    # file and once against the repository does not end up stored twice.
    candidates = store.notes() if scope == "repo" else store.notes([scope, "repo"])
    new_tokens = _tokens(text)
    best: tuple[float, Note] | None = None
    for existing in candidates:
        # Nothing new to record: the fact is already there, said at least as fully.
        if new_tokens and new_tokens <= _tokens(existing.text):
            kept_scope = _preferred_scope(existing.scope, scope)
            if kept_scope != existing.scope:
                store.update_note(existing.id, existing.text, kept_scope)
            return RememberResult(
                Note(existing.id, kept_scope, existing.text, existing.updated_at, existing.uses),
                "merged",
            )
        score = _similarity(text, existing.text)
        if best is None or score > best[0]:
            best = (score, existing)

    if best and best[0] >= DUPLICATE_AT:
        # Same fact, possibly worded better: keep the more detailed wording, drop the duplicate.
        kept = text if len(text) > len(best[1].text) else best[1].text
        merged_scope = _preferred_scope(best[1].scope, scope)
        store.update_note(best[1].id, kept, merged_scope)
        return RememberResult(Note(best[1].id, merged_scope, kept, "", best[1].uses), "merged")
    if best and best[0] >= DISTINCT_BELOW:
        # Overlapping but not identical: append, so the detail of both survives (grow-and-refine).
        merged = f"{best[1].text} {text}"[:MAX_NOTE_CHARS]
        merged_scope = _preferred_scope(best[1].scope, scope)
        store.update_note(best[1].id, merged, merged_scope)
        return RememberResult(Note(best[1].id, merged_scope, merged, "", best[1].uses), "merged")

    note_id = store.add_note(scope, text)
    return RememberResult(Note(note_id, scope, text, "", 0), "added")


def relevant_notes(store: Store, task: str, paths: list[str], limit: int = 8) -> list[Note]:
    """Repo-wide notes, notes attached to the files in play, and notes matching the task text."""
    picked: dict[int, Note] = {n.id: n for n in store.notes(["repo", *paths])}
    for note in store.search_notes(query_terms(task), limit):
        picked.setdefault(note.id, note)
    ordered = sorted(picked.values(), key=lambda n: (n.scope != "repo", -n.uses, n.id))
    return ordered[:limit]


def export_markdown(store: Store, path: Path) -> int:
    """Write every note to a reviewable Markdown file. Returns the number written."""
    notes = store.notes()
    lines = [
        "# Repository notes",
        "",
        "Written by agents through repomind's `remember` tool, and read back into task context.",
        "Edit or delete anything that is wrong; this file is meant to be reviewed and committed.",
        "",
    ]
    for scope in sorted({n.scope for n in notes}):
        lines.append(f"## {scope}")
        lines.append("")
        lines.extend(f"- {n.text}" for n in notes if n.scope == scope)
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return len(notes)
