"""
core/state_manager.py
─────────────────────────────────────────────────────────────────────────────
StateManager is the sole owner of .leetsync-state.json.

Single Responsibility
─────────────────────
  • Read / write the state file
  • Deduplication logic (Cases A / B / C)
  • Deletion accounting
  • Pending-push flag management

What StateManager is NOT
─────────────────────────
  • It does NOT touch Git.
  • It does NOT generate READMEs.
  • It does NOT know about the UI.
  • It does NOT know about SQLite.

Serialization Rules (stable JSON)
───────────────────────────────────
  • UTF-8 encoding, LF line endings
  • indent=2, sort_keys=True, ensure_ascii=False
  • Atomic write: tempfile → os.replace()
  • Schema version: 1

Deduplication Cases
────────────────────
  Case A — brand new problem:
    total_solved += 1, difficulty count += 1, language_counts[lang] += 1

  Case B — same problem, same language:
    Only last_synced and notes are updated.  No counter changes.

  Case C — same problem, new language:
    language_counts[new_lang] += 1 only.
    total_solved and difficulty counts are NOT changed.

Recent Activity
────────────────
  Recent history is COMPUTED: sort problems by last_synced descending, take N.
  It is NEVER stored as a separate list in the state file.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from core.domain import (
    DeletionResult,
    ProblemStateEntry,
    RepositoryState,
    StateWriteResult,
)
from core.workspace_manager import WorkspaceManager

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

_STATE_FILE_NAME   = ".leetsync-state.json"
_SCHEMA_VERSION    = 1
_KNOWN_DIFFICULTIES = frozenset({"Easy", "Medium", "Hard"})

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# StateManager
# ─────────────────────────────────────────────────────────────────────────────

class StateManager:
    """
    Reads and writes .leetsync-state.json inside the repository directory.

    All mutating methods return a new RepositoryState — the original is never
    modified (immutable pattern).

    Dependencies
    ─────────────
      WorkspaceManager — for resolving the repository path securely.
    """

    def __init__(self, workspace_manager: WorkspaceManager) -> None:
        self.workspace_manager = workspace_manager

    # ── Path resolution ───────────────────────────────────────────────────────

    def _state_path(self) -> Optional[Path]:
        """Returns the absolute path to .leetsync-state.json, or None."""
        repo = self.workspace_manager.get_repository_path()
        if not repo:
            return None
        return repo / _STATE_FILE_NAME

    # ── Public read API ───────────────────────────────────────────────────────

    def load_state(self) -> Optional[RepositoryState]:
        """
        Reads and parses .leetsync-state.json.

        Returns None if the file does not exist or fails to parse.
        Callers must treat None as "no state yet" — not an error.
        """
        path = self._state_path()
        if not path or not path.exists():
            return None
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            return self._deserialize(data)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            logger.error("Failed to parse %s: %s", _STATE_FILE_NAME, exc)
            return None

    def empty_state(self) -> RepositoryState:
        """
        Returns a valid empty RepositoryState (schema_version=1, all zeros).

        Use this when provisioning a fresh repository that has no state file yet.
        """
        return RepositoryState(
            schema_version=_SCHEMA_VERSION,
            total_solved=0,
            easy_count=0,
            medium_count=0,
            hard_count=0,
            language_counts=(),
            problems=(),
            last_synced="",
        )

    def validate_schema(self, data: dict) -> bool:
        """Returns True if the raw parsed JSON dict has a recognized schema."""
        try:
            version = data.get("schema_version", 0)
            return int(version) == _SCHEMA_VERSION
        except (TypeError, ValueError):
            return False

    # ── Public write API ──────────────────────────────────────────────────────

    def save_state(self, state: RepositoryState) -> StateWriteResult:
        """
        Atomically writes the state to .leetsync-state.json.

        Serialization guarantees:
          - UTF-8 encoding
          - LF line endings (\\n only — no CRLF on Windows)
          - indent=2, sort_keys=True, ensure_ascii=False
          - Atomic write: write to tempfile then os.replace()
        """
        path = self._state_path()
        if not path:
            return StateWriteResult(
                success=False,
                message="Repository path is not configured.",
                error=RuntimeError("No repository path available."),
            )

        try:
            content = self.serialize(state)
            # Atomic write: temp → replace
            dir_ = path.parent
            dir_.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=str(dir_), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                    f.write(content)
                os.replace(tmp_path, str(path))
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise

            logger.info("State saved to %s", path)
            return StateWriteResult(success=True, message="State saved successfully.")

        except Exception as exc:
            logger.error("Failed to save state: %s", exc)
            return StateWriteResult(
                success=False,
                message=f"Failed to save state: {exc}",
                error=exc,
            )

    # ── Deduplication logic ───────────────────────────────────────────────────

    def detect_sync_case(
        self,
        problem_number: int,
        language: str,
        state: RepositoryState,
    ) -> str:
        """
        Determines which synchronization case applies.

        Returns
        ─────────
        "A" — brand new problem (problem_number not in state.problems)
        "B" — same problem, same language (update only)
        "C" — same problem, new language (add language only)
        """
        existing = self._find_problem(problem_number, state)
        if existing is None:
            return "A"
        if language in existing.languages:
            return "B"
        return "C"

    def apply_sync_case_a(
        self,
        entry: ProblemStateEntry,
        state: RepositoryState,
        synced_at: Optional[str] = None,
    ) -> RepositoryState:
        """
        Case A: Brand new problem.

        Increments: total_solved, difficulty count, language_counts[lang]
        Appends the new ProblemStateEntry to problems.
        """
        ts = synced_at or _utc_now()

        # Update language counts
        lang_counts = dict(state.language_counts)
        lang_counts[entry.languages[0]] = lang_counts.get(entry.languages[0], 0) + 1

        # Difficulty counters
        easy   = state.easy_count   + (1 if entry.difficulty == "Easy"   else 0)
        medium = state.medium_count + (1 if entry.difficulty == "Medium" else 0)
        hard   = state.hard_count   + (1 if entry.difficulty == "Hard"   else 0)

        # Stamp last_synced onto the entry
        stamped = _stamp_entry(entry, ts)

        # Build new problems tuple (sorted by problem_number)
        new_problems = tuple(sorted(
            list(state.problems) + [stamped],
            key=lambda e: e.problem_number,
        ))

        return RepositoryState(
            schema_version=state.schema_version,
            total_solved=state.total_solved + 1,
            easy_count=easy,
            medium_count=medium,
            hard_count=hard,
            language_counts=tuple(sorted(lang_counts.items())),
            problems=new_problems,
            last_synced=ts,
            pending_push=state.pending_push,
            pending_commit_hash=state.pending_commit_hash,
            pending_since=state.pending_since,
        )

    def apply_sync_case_b(
        self,
        problem_number: int,
        language: str,
        notes: str,
        state: RepositoryState,
        synced_at: Optional[str] = None,
    ) -> RepositoryState:
        """
        Case B: Same problem, same language.

        Only updates last_synced and notes on the existing entry.
        Zero counter changes.
        """
        ts = synced_at or _utc_now()

        new_problems = tuple(
            _stamp_entry(p, ts, notes=notes) if p.problem_number == problem_number else p
            for p in state.problems
        )

        return RepositoryState(
            schema_version=state.schema_version,
            total_solved=state.total_solved,
            easy_count=state.easy_count,
            medium_count=state.medium_count,
            hard_count=state.hard_count,
            language_counts=state.language_counts,
            problems=new_problems,
            last_synced=ts,
            pending_push=state.pending_push,
            pending_commit_hash=state.pending_commit_hash,
            pending_since=state.pending_since,
        )

    def apply_sync_case_c(
        self,
        problem_number: int,
        new_language: str,
        state: RepositoryState,
        synced_at: Optional[str] = None,
    ) -> RepositoryState:
        """
        Case C: Same problem, new language.

        Increments: language_counts[new_language]
        Does NOT change: total_solved, easy_count, medium_count, hard_count
        """
        ts = synced_at or _utc_now()

        lang_counts = dict(state.language_counts)
        lang_counts[new_language] = lang_counts.get(new_language, 0) + 1

        def _update(p: ProblemStateEntry) -> ProblemStateEntry:
            if p.problem_number != problem_number:
                return p
            new_langs = tuple(sorted(set(p.languages) | {new_language}))
            return ProblemStateEntry(
                problem_number=p.problem_number,
                problem_slug=p.problem_slug,
                problem_title=p.problem_title,
                difficulty=p.difficulty,
                languages=new_langs,
                folder_name=p.folder_name,
                last_synced=ts,
                notes=p.notes,
            )

        new_problems = tuple(_update(p) for p in state.problems)

        return RepositoryState(
            schema_version=state.schema_version,
            total_solved=state.total_solved,
            easy_count=state.easy_count,
            medium_count=state.medium_count,
            hard_count=state.hard_count,
            language_counts=tuple(sorted(lang_counts.items())),
            problems=new_problems,
            last_synced=ts,
            pending_push=state.pending_push,
            pending_commit_hash=state.pending_commit_hash,
            pending_since=state.pending_since,
        )

    # ── Deletion accounting ───────────────────────────────────────────────────

    def apply_deletion(
        self,
        problem_number: int,
        state: RepositoryState,
        language_to_remove: Optional[str] = None,
    ) -> DeletionResult:
        """
        Applies deletion accounting to the state.

        Parameters
        ──────────
        problem_number    : the problem to affect
        state             : current repository state
        language_to_remove: if None → delete the entire problem;
                            if set  → remove only that language

        Deletion rules
        ───────────────
        Entire problem deleted (language_to_remove is None):
            • remove problem from state.problems
            • total_solved -= 1
            • difficulty_count[difficulty] -= 1
            • language_counts[lang] -= 1 for every language in the problem

        One language deleted:
            • remove language from existing.languages
            • language_counts[language_to_remove] -= 1
            • total_solved is NOT decremented (problem still exists)
            • difficulty counts are NOT decremented

        Delete last language (after removal, languages becomes empty):
            • Treated as entire-problem deletion
            • total_solved -= 1, difficulty -= 1, language count -= 1

        Cancel / not found:
            • Returns DeletionResult(success=False)
        """
        existing = self._find_problem(problem_number, state)
        if existing is None:
            return DeletionResult(
                success=False,
                message=f"Problem #{problem_number} not found in state.",
            )

        lang_counts = dict(state.language_counts)

        if language_to_remove is None:
            # Delete entire problem
            for lang in existing.languages:
                if lang in lang_counts:
                    lang_counts[lang] = max(0, lang_counts[lang] - 1)

            new_problems = tuple(
                p for p in state.problems if p.problem_number != problem_number
            )
            easy   = state.easy_count   - (1 if existing.difficulty == "Easy"   else 0)
            medium = state.medium_count - (1 if existing.difficulty == "Medium" else 0)
            hard   = state.hard_count   - (1 if existing.difficulty == "Hard"   else 0)

            new_state = RepositoryState(
                schema_version=state.schema_version,
                total_solved=max(0, state.total_solved - 1),
                easy_count=max(0, easy),
                medium_count=max(0, medium),
                hard_count=max(0, hard),
                language_counts=tuple(sorted(lang_counts.items())),
                problems=new_problems,
                last_synced=state.last_synced,
                pending_push=state.pending_push,
                pending_commit_hash=state.pending_commit_hash,
                pending_since=state.pending_since,
            )
            return DeletionResult(
                success=True,
                message=f"Problem #{problem_number} removed from state.",
                decremented_total=True,
                decremented_difficulty=True,
                decremented_languages=tuple(existing.languages),
                new_state=new_state,
            )

        else:
            # Delete one language
            if language_to_remove not in existing.languages:
                return DeletionResult(
                    success=False,
                    message=f"Language '{language_to_remove}' not found "
                            f"for problem #{problem_number}.",
                )

            remaining = tuple(
                lang for lang in existing.languages if lang != language_to_remove
            )
            if language_to_remove in lang_counts:
                lang_counts[language_to_remove] = max(
                    0, lang_counts[language_to_remove] - 1
                )

            # If no languages remain, treat as full deletion
            if not remaining:
                return self.apply_deletion(
                    problem_number=problem_number,
                    state=state,
                    language_to_remove=None,
                )

            # Otherwise update entry with remaining languages
            def _update_langs(p: ProblemStateEntry) -> ProblemStateEntry:
                if p.problem_number != problem_number:
                    return p
                return ProblemStateEntry(
                    problem_number=p.problem_number,
                    problem_slug=p.problem_slug,
                    problem_title=p.problem_title,
                    difficulty=p.difficulty,
                    languages=remaining,
                    folder_name=p.folder_name,
                    last_synced=p.last_synced,
                    notes=p.notes,
                )

            new_problems = tuple(_update_langs(p) for p in state.problems)
            new_state = RepositoryState(
                schema_version=state.schema_version,
                total_solved=state.total_solved,     # unchanged
                easy_count=state.easy_count,         # unchanged
                medium_count=state.medium_count,     # unchanged
                hard_count=state.hard_count,         # unchanged
                language_counts=tuple(sorted(lang_counts.items())),
                problems=new_problems,
                last_synced=state.last_synced,
                pending_push=state.pending_push,
                pending_commit_hash=state.pending_commit_hash,
                pending_since=state.pending_since,
            )
            return DeletionResult(
                success=True,
                message=(
                    f"Language '{language_to_remove}' removed from "
                    f"problem #{problem_number}."
                ),
                decremented_total=False,
                decremented_difficulty=False,
                decremented_languages=(language_to_remove,),
                new_state=new_state,
            )

    # ── Pending push management ───────────────────────────────────────────────

    def mark_pending_push(
        self,
        state: RepositoryState,
        commit_hash: str,
    ) -> RepositoryState:
        """
        Returns a new state with pending_push=True.

        Called when a commit is created offline.
        """
        return RepositoryState(
            schema_version=state.schema_version,
            total_solved=state.total_solved,
            easy_count=state.easy_count,
            medium_count=state.medium_count,
            hard_count=state.hard_count,
            language_counts=state.language_counts,
            problems=state.problems,
            last_synced=state.last_synced,
            pending_push=True,
            pending_commit_hash=commit_hash,
            pending_since=_utc_now(),
        )

    def clear_pending_push(self, state: RepositoryState) -> RepositoryState:
        """
        Returns a new state with pending_push cleared.

        Called after a successful push when coming back online.
        """
        return RepositoryState(
            schema_version=state.schema_version,
            total_solved=state.total_solved,
            easy_count=state.easy_count,
            medium_count=state.medium_count,
            hard_count=state.hard_count,
            language_counts=state.language_counts,
            problems=state.problems,
            last_synced=_utc_now(),
            pending_push=False,
            pending_commit_hash="",
            pending_since="",
        )

    # ── Recent activity (computed) ────────────────────────────────────────────

    def recent_problems(
        self,
        state: RepositoryState,
        n: int = 5,
    ) -> List[ProblemStateEntry]:
        """
        Returns the N most-recently-synced problems.

        Recent activity is ALWAYS computed from last_synced.
        It is NEVER stored as a separate list.
        """
        return sorted(
            state.problems,
            key=lambda e: e.last_synced,
            reverse=True,
        )[:n]

    # ── No-op detection ───────────────────────────────────────────────────────

    def is_noop(
        self,
        problem_number: int,
        language: str,
        editor_content: str,
        notes: str,
        state: RepositoryState,
        solution_file_path: Path,
    ) -> bool:
        """
        Returns True if the intended write is identical to what already exists.

        The check happens BEFORE any file is written, README is generated,
        or state is modified.  If True, the caller must terminate the sync
        pipeline immediately without creating any commit.

        Compares:
          • solution file content (disk vs editor)
          • notes (existing state entry vs provided notes)
          • language (must already be in the problem's language list)
        """
        existing = self._find_problem(problem_number, state)
        if existing is None:
            return False  # Case A — definitely not a no-op

        if language not in existing.languages:
            return False  # Case C — new language, not a no-op

        # Check notes
        if existing.notes.strip() != notes.strip():
            return False

        # Check solution file content
        if not solution_file_path.exists():
            return False

        try:
            disk_content = solution_file_path.read_text(encoding="utf-8")
            # Normalize line endings for comparison
            disk_norm = disk_content.replace("\r\n", "\n").rstrip()
            edit_norm = editor_content.replace("\r\n", "\n").rstrip()
            return disk_norm == edit_norm
        except OSError:
            return False

    # ── Serialization ─────────────────────────────────────────────────────────

    def serialize(self, state: RepositoryState) -> str:
        """
        Converts RepositoryState to a deterministic JSON string.

        Rules
        ──────
        • UTF-8
        • LF line endings (newline="\\n")
        • indent=2
        • sort_keys=True
        • ensure_ascii=False
        • problems stored as dict keyed by str(problem_number) for readability
        • language_counts stored as dict for readability
        • trailing newline
        """
        data = {
            "schema_version": state.schema_version,
            "total_solved":   state.total_solved,
            "easy_count":     state.easy_count,
            "medium_count":   state.medium_count,
            "hard_count":     state.hard_count,
            "last_synced":    state.last_synced,
            "pending_push":         state.pending_push,
            "pending_commit_hash":  state.pending_commit_hash,
            "pending_since":        state.pending_since,
            "language_counts": dict(state.language_counts),
            "problems": {
                str(p.problem_number): {
                    "problem_number": p.problem_number,
                    "problem_slug":   p.problem_slug,
                    "problem_title":  p.problem_title,
                    "difficulty":     p.difficulty,
                    "languages":      sorted(list(p.languages)),
                    "folder_name":    p.folder_name,
                    "last_synced":    p.last_synced,
                    "notes":          p.notes,
                }
                for p in state.problems
            },
        }
        # sort_keys=True, ensure_ascii=False, LF line endings
        return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    # ── Deserialization ───────────────────────────────────────────────────────

    def _deserialize(self, data: dict) -> RepositoryState:
        """
        Parses a raw JSON dict into a RepositoryState.

        Raises ValueError if the schema version is unrecognized.
        """
        if not self.validate_schema(data):
            raise ValueError(
                f"Unsupported schema_version: {data.get('schema_version')}"
            )

        # Parse problems
        raw_problems = data.get("problems", {})
        problems: List[ProblemStateEntry] = []
        for _key, p in raw_problems.items():
            problems.append(ProblemStateEntry(
                problem_number=int(p["problem_number"]),
                problem_slug=p["problem_slug"],
                problem_title=p["problem_title"],
                difficulty=p["difficulty"],
                languages=tuple(sorted(p.get("languages", []))),
                folder_name=p["folder_name"],
                last_synced=p.get("last_synced", ""),
                notes=p.get("notes", ""),
            ))

        # Parse language counts
        raw_lc = data.get("language_counts", {})
        lang_counts = tuple(sorted(raw_lc.items()))

        return RepositoryState(
            schema_version=int(data["schema_version"]),
            total_solved=int(data.get("total_solved", 0)),
            easy_count=int(data.get("easy_count", 0)),
            medium_count=int(data.get("medium_count", 0)),
            hard_count=int(data.get("hard_count", 0)),
            language_counts=lang_counts,
            problems=tuple(sorted(problems, key=lambda e: e.problem_number)),
            last_synced=data.get("last_synced", ""),
            pending_push=bool(data.get("pending_push", False)),
            pending_commit_hash=data.get("pending_commit_hash", ""),
            pending_since=data.get("pending_since", ""),
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _find_problem(
        self,
        problem_number: int,
        state: RepositoryState,
    ) -> Optional[ProblemStateEntry]:
        """Returns the ProblemStateEntry for the given number, or None."""
        for p in state.problems:
            if p.problem_number == problem_number:
                return p
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Module-level utilities
# ─────────────────────────────────────────────────────────────────────────────

def _utc_now() -> str:
    """Returns the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp_entry(
    entry: ProblemStateEntry,
    ts: str,
    notes: Optional[str] = None,
) -> ProblemStateEntry:
    """Returns a new ProblemStateEntry with updated last_synced (and optionally notes)."""
    return ProblemStateEntry(
        problem_number=entry.problem_number,
        problem_slug=entry.problem_slug,
        problem_title=entry.problem_title,
        difficulty=entry.difficulty,
        languages=entry.languages,
        folder_name=entry.folder_name,
        last_synced=ts,
        notes=notes if notes is not None else entry.notes,
    )
