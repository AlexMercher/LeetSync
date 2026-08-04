"""
core/domain.py
─────────────────────────────────────────────────────────────────────────────
Shared domain objects for LeetSync.

Domain objects are plain, immutable data-carriers.  They have zero imports
from any other core.* module and no dependency on PySide6 or SQLite, so they
sit at the bottom of the dependency graph and may be imported by any layer.

Consumers
─────────
  DatabaseManager   – accepts SyncRecord; returns DatabaseTransactionResult,
                      HistoryEntry, StatisticsSnapshot.
  NewSolutionView   – constructs SyncRecord after Git push success.
  HistoryView       – consumes HistoryEntry objects.
  StatisticsView    – consumes StatisticsSnapshot.
  RepositoryManager – does NOT import this module.  SyncRequest lives in
                      repository_manager.py because it references Path and
                      CommitRequest, which are Git-layer concerns.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# ─────────────────────────────────────────────────────────────────────────────
# Persistence result
# Follows the frozen structured-result pattern used throughout the project.
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DatabaseTransactionResult:
    """
    Returned by every DatabaseManager write method.

    Callers must inspect ``success`` before acting on downstream state.
    When ``success`` is False the database has NOT been modified.
    """
    success: bool
    message: str
    error:   Optional[Exception] = None


# ─────────────────────────────────────────────────────────────────────────────
# Sync record
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SyncRecord:
    """
    Value object passed to DatabaseManager.record_successful_sync().

    MUST be constructed only after RepositoryManager.sync_solution() has
    returned PushResult(success=True).  The database must never be written
    before that post-condition is verified.

    ``commit_hash`` is the full 40-character SHA1.
    ``submission_time`` is an ISO-8601 UTC timestamp string.
    """
    problem_number:  int
    problem_title:   str
    difficulty:      str
    language:        str
    commit_hash:     str
    branch:          str
    commit_message:  str
    submission_time: str


# ─────────────────────────────────────────────────────────────────────────────
# History domain
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class HistoryEntry:
    """
    One entry in the recent-submission rolling window (max 10 rows).

    Returned by DatabaseManager.recent_history().
    HistoryView consumes these objects directly; it executes zero SQL.
    """
    problem_number:  int
    problem_title:   str
    difficulty:      str
    language:        str
    commit_hash:     str
    branch:          str
    commit_message:  str
    submission_time: str


# ─────────────────────────────────────────────────────────────────────────────
# Statistics domain
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class LanguageStatistics:
    """
    Per-language submission counter.

    Sorted descending by count before being packed into StatisticsSnapshot.
    """
    language: str
    count:    int


@dataclass(frozen=True)
class StatisticsSnapshot:
    """
    Aggregate submission statistics derived entirely from SQLite.

    Built by DatabaseManager.statistics_snapshot() and consumed directly by
    StatisticsView.  The view layer performs zero SQL.

    Difficulty counters (easy / medium / hard) are durable running totals
    stored in the ``metadata`` table and survive the 10-row rolling window
    applied to ``recent_submissions``.

    ``languages`` is a strongly-typed immutable tuple of LanguageStatistics
    objects (not a raw dict) so that callers need no type annotations to
    iterate it safely.

    ``last_submission`` is an ISO-8601 UTC string or None when no sync has
    occurred yet.
    """
    total_submissions: int
    easy:              int
    medium:            int
    hard:              int
    languages:         tuple          # tuple[LanguageStatistics, ...]
    last_submission:   Optional[str]


# ─────────────────────────────────────────────────────────────────────────────
# Phase 16 — Repository State domain objects
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ProblemStateEntry:
    """
    One problem's state record inside .leetsync-state.json.

    ``languages`` is a sorted tuple of language keys (e.g. ``("cpp", "python")``).
    Sorted order guarantees stable JSON serialization across writes.

    ``last_synced`` is an ISO-8601 UTC string (e.g. "2026-08-03T11:00:00Z").
    """
    problem_number: int
    problem_slug:   str
    problem_title:  str
    difficulty:     str              # "Easy" | "Medium" | "Hard"
    languages:      tuple            # tuple[str, ...] sorted
    folder_name:    str
    last_synced:    str              # ISO-8601 UTC
    notes:          str = ""


@dataclass(frozen=True)
class RepositoryState:
    """
    In-memory representation of the full .leetsync-state.json file.

    Every write creates a brand-new instance (immutable).  ``StateManager``
    is the only module that constructs or serializes this object.

    ``language_counts`` is a sorted tuple of (language_key, count) pairs so
    that serialization is always deterministic.

    ``problems`` is a tuple of ProblemStateEntry sorted ascending by
    problem_number so the JSON diff is always minimal and human-readable.

    ``pending_push``, ``pending_commit_hash``, and ``pending_since`` track
    commits that were created offline and not yet pushed.  They live here
    (not in settings.json) because they are repository state, not user
    preferences — portable across machines when the repo folder is moved.
    """
    schema_version:       int         # starts at 1
    total_solved:         int
    easy_count:           int
    medium_count:         int
    hard_count:           int
    language_counts:      tuple        # tuple[(str, int), ...] sorted by key
    problems:             tuple        # tuple[ProblemStateEntry, ...] sorted by number
    last_synced:          str          # ISO-8601 UTC of most recent push
    # Offline pending-push tracking
    pending_push:         bool  = False
    pending_commit_hash:  str   = ""
    pending_since:        str   = ""   # ISO-8601 UTC when commit was made offline


@dataclass(frozen=True)
class StateWriteResult:
    """Returned by StateManager.save_state()."""
    success: bool
    message: str
    error:   Optional[Exception] = None


@dataclass(frozen=True)
class DeletionResult:
    """
    Returned by StateManager.apply_deletion().

    Carries a full accounting of exactly which counters were decremented so
    the caller can log or display a precise summary to the user.
    """
    success:                bool
    message:                str
    decremented_total:      bool          = False
    decremented_difficulty: bool          = False
    decremented_languages:  tuple         = ()   # tuple[str, ...] of decremented lang keys
    new_state:              Optional[object] = None  # RepositoryState after deletion
    error:                  Optional[Exception] = None
