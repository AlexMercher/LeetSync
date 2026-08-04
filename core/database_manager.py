"""
database_manager.py
─────────────────────────────────────────────────────────────────────────────
Phase 13 – Extended with:

  • Schema migration for ``recent_submissions`` (branch, commit_message cols)
  • Schema migration for ``metadata`` (easy_count, medium_count, hard_count)
  • record_successful_sync(record: SyncRecord) → DatabaseTransactionResult
  • recent_history()     → List[HistoryEntry]
  • statistics_snapshot() → StatisticsSnapshot
  • clear_history()      → DatabaseTransactionResult
  • All write methods return DatabaseTransactionResult (structured result).

Architectural invariants
────────────────────────
  • SQLite is a UI cache.  Git is authoritative.
  • DatabaseManager is the ONLY class that executes SQL.
  • Views call methods and receive domain objects; they never see raw rows.
  • record_successful_sync() must only be called AFTER the caller has
    verified Git push success (PushResult.success is True).
"""

import sqlite3
import logging
import contextlib
import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

from core.domain import (
    DatabaseTransactionResult,
    SyncRecord,
    HistoryEntry,
    LanguageStatistics,
    StatisticsSnapshot,
)


class DatabaseManager:
    """Manages SQLite database connections and operations for LeetSync.

    This is the only class allowed to interact with the SQLite database.
    """

    def __init__(self, workspace_manager) -> None:
        self.workspace_manager = workspace_manager
        db_path = self.workspace_manager.get_database_path()
        if db_path:
            self.db_dir = db_path.parent
            self.db_path = db_path
            self.initialize_database()
        else:
            self.db_dir = None
            self.db_path = None

    # ── Connection ─────────────────────────────────────────────────────────────

    def database_exists(self) -> bool:
        """Checks if the database file exists on disk."""
        if not self.db_path:
            return False
        return self.db_path.exists()

    def _get_connection(self) -> sqlite3.Connection:
        """Creates and returns a new database connection with foreign keys enabled."""
        if not self.db_path:
            raise sqlite3.Error("Database path not initialized.")
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    # ── Initialisation ─────────────────────────────────────────────────────────

    def initialize_database(self) -> None:
        """Ensures the database directory exists, creates tables, and seeds metadata."""
        if not self.db_dir or not self.db_path:
            return
        self.db_dir.mkdir(parents=True, exist_ok=True)
        self.create_tables()
        self._initialize_metadata()
        self._migrate_schema()

    def create_tables(self) -> None:
        """Creates necessary database tables if they do not exist."""
        try:
            with contextlib.closing(self._get_connection()) as conn:
                with conn:
                    cursor = conn.cursor()
                    # metadata – durable running counters (survives rolling window)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS metadata (
                            id             INTEGER PRIMARY KEY,
                            total_submissions INTEGER DEFAULT 0,
                            easy_count     INTEGER DEFAULT 0,
                            medium_count   INTEGER DEFAULT 0,
                            hard_count     INTEGER DEFAULT 0,
                            created_at     TEXT,
                            updated_at     TEXT
                        )
                    """)
                    # recent_submissions – rolling window (max 10 rows)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS recent_submissions (
                            id              INTEGER PRIMARY KEY AUTOINCREMENT,
                            problem_number  INTEGER,
                            problem_title   TEXT,
                            difficulty      TEXT,
                            language        TEXT,
                            commit_hash     TEXT,
                            branch          TEXT,
                            commit_message  TEXT,
                            submission_time TEXT
                        )
                    """)
        except sqlite3.Error as e:
            logging.error("Error creating tables: %s", e)

    def _initialize_metadata(self) -> None:
        """Inserts the default metadata row if it is missing."""
        try:
            with contextlib.closing(self._get_connection()) as conn:
                with conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT COUNT(*) FROM metadata")
                    count = cursor.fetchone()[0]
                    if count == 0:
                        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
                        cursor.execute("""
                            INSERT INTO metadata
                            (id, total_submissions, easy_count, medium_count, hard_count,
                             created_at, updated_at)
                            VALUES (1, 0, 0, 0, 0, ?, ?)
                        """, (now, now))
        except sqlite3.Error as e:
            logging.error("Error initializing metadata: %s", e)

    def _migrate_schema(self) -> None:
        """
        Applies additive schema migrations for existing databases.

        Adds columns introduced in Phase 13 if they are absent.
        SQLite's ALTER TABLE ADD COLUMN is safe and idempotent with
        the try/except guard below.
        """
        migrations = [
            # recent_submissions Phase 13 additions
            "ALTER TABLE recent_submissions ADD COLUMN branch TEXT",
            "ALTER TABLE recent_submissions ADD COLUMN commit_message TEXT",
            # metadata Phase 13 additions
            "ALTER TABLE metadata ADD COLUMN easy_count   INTEGER DEFAULT 0",
            "ALTER TABLE metadata ADD COLUMN medium_count INTEGER DEFAULT 0",
            "ALTER TABLE metadata ADD COLUMN hard_count   INTEGER DEFAULT 0",
        ]
        try:
            with contextlib.closing(self._get_connection()) as conn:
                cursor = conn.cursor()
                for sql in migrations:
                    try:
                        cursor.execute(sql)
                        conn.commit()
                    except sqlite3.OperationalError:
                        # Column already exists – safe to ignore
                        pass
        except sqlite3.Error as e:
            logging.error("Schema migration error: %s", e)

    # ── Phase 13 write API ─────────────────────────────────────────────────────

    def record_successful_sync(self, record: SyncRecord) -> DatabaseTransactionResult:
        """
        Atomically records a successful Git synchronisation.

        Inserts into ``recent_submissions`` (enforcing the 10-row cap) and
        increments the appropriate difficulty counter + total_submissions in
        ``metadata`` – all in a single transaction.

        MUST only be called after the caller has verified that
        RepositoryManager.sync_solution() returned PushResult(success=True).
        If Git failed, this method must never be called.

        Returns DatabaseTransactionResult so the caller can react to DB
        failures without breaking Git history.
        """
        if not self.db_path:
            return DatabaseTransactionResult(
                success=False,
                message="Database is not initialized.",
                error=RuntimeError("db_path is None"),
            )

        difficulty_col = {
            "Easy":   "easy_count",
            "Medium": "medium_count",
            "Hard":   "hard_count",
        }.get(record.difficulty, "easy_count")   # default guard

        try:
            with contextlib.closing(self._get_connection()) as conn:
                with conn:   # single atomic transaction
                    cursor = conn.cursor()

                    # 1. Insert submission row
                    cursor.execute("""
                        INSERT INTO recent_submissions
                        (problem_number, problem_title, difficulty, language,
                         commit_hash, branch, commit_message, submission_time)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        record.problem_number,
                        record.problem_title,
                        record.difficulty,
                        record.language,
                        record.commit_hash,
                        record.branch,
                        record.commit_message,
                        record.submission_time,
                    ))

                    # 2. Enforce 10-row rolling window
                    cursor.execute("""
                        DELETE FROM recent_submissions
                        WHERE id NOT IN (
                            SELECT id FROM recent_submissions
                            ORDER BY id DESC LIMIT 10
                        )
                    """)

                    # 3. Increment durable running counters atomically
                    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    cursor.execute(f"""
                        UPDATE metadata
                        SET total_submissions = total_submissions + 1,
                            {difficulty_col} = {difficulty_col} + 1,
                            updated_at = ?
                        WHERE id = 1
                    """, (now,))

            logging.info(
                "Recorded sync: #%s %r [%s] %s",
                record.problem_number, record.problem_title,
                record.difficulty, record.commit_hash[:8],
            )
            return DatabaseTransactionResult(
                success=True,
                message=(
                    f"Recorded #{record.problem_number} "
                    f"{record.problem_title} [{record.difficulty}]."
                ),
            )
        except sqlite3.Error as exc:
            logging.error("record_successful_sync failed: %s", exc)
            return DatabaseTransactionResult(
                success=False,
                message=f"Database write failed: {exc}",
                error=exc,
            )

    def rebuild_cache_from_state(self, state) -> DatabaseTransactionResult:
        """
        Rebuilds the SQLite UI cache completely from a RepositoryState object.

        SQLite is a disposable UI cache — RepositoryState is authoritative.
        This method clears both metadata and recent_submissions tables and
        re-populates them in a single atomic transaction.
        """
    def clear_cache(self) -> DatabaseTransactionResult:
        """Clears SQLite UI cache tables."""
        if not self.db_path:
            return DatabaseTransactionResult(
                success=False,
                message="Database is not initialized.",
                error=RuntimeError("db_path is None"),
            )
        try:
            with contextlib.closing(self._get_connection()) as conn:
                with conn:
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM recent_submissions")
                    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    cursor.execute("""
                        UPDATE metadata
                        SET total_submissions = 0,
                            easy_count = 0,
                            medium_count = 0,
                            hard_count = 0,
                            updated_at = ?
                        WHERE id = 1
                    """, (now,))
            return DatabaseTransactionResult(success=True, message="Cache cleared.")
        except sqlite3.Error as exc:
            return DatabaseTransactionResult(success=False, message=f"Clear cache error: {exc}", error=exc)

    def rebuild_cache_from_state(self, state) -> DatabaseTransactionResult:
        """
        Rebuilds the SQLite UI cache completely from a RepositoryState object.

        SQLite is a disposable UI cache — RepositoryState is authoritative.
        This method clears both metadata and recent_submissions tables and
        re-populates them in a single atomic transaction.
        """
        if not self.db_path:
            return DatabaseTransactionResult(
                success=False,
                message="Database is not initialized.",
                error=RuntimeError("db_path is None"),
            )

        try:
            with contextlib.closing(self._get_connection()) as conn:
                with conn:  # atomic transaction
                    cursor = conn.cursor()

                    # 1. Clear existing cache
                    cursor.execute("DELETE FROM recent_submissions")

                    # 2. Update metadata counters from state
                    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    cursor.execute("""
                        UPDATE metadata
                        SET total_submissions = ?,
                            easy_count = ?,
                            medium_count = ?,
                            hard_count = ?,
                            updated_at = ?
                        WHERE id = 1
                    """, (
                        state.total_solved,
                        state.easy_count,
                        state.medium_count,
                        state.hard_count,
                        now,
                    ))

                    # 3. Populate up to 10 most recent submissions from state.problems (sorted by last_synced desc)
                    recent_problems = sorted(
                        state.problems,
                        key=lambda p: p.last_synced,
                        reverse=True
                    )[:10]

                    for p in recent_problems:
                        lang = p.languages[0] if p.languages else ""
                        cursor.execute("""
                            INSERT INTO recent_submissions
                            (problem_number, problem_title, difficulty, language,
                             commit_hash, branch, commit_message, submission_time)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            p.problem_number,
                            p.problem_title,
                            p.difficulty,
                            lang,
                            "",
                            "main",
                            f"LeetCode {p.problem_number}: {p.problem_title}",
                            p.last_synced,
                        ))

            logging.info("Rebuilt SQLite cache from RepositoryState (%d solved)", state.total_solved)
            return DatabaseTransactionResult(
                success=True,
                message=f"Rebuilt SQLite cache from state ({state.total_solved} solved).",
            )
        except sqlite3.Error as exc:
            logging.error("Failed to rebuild SQLite cache: %s", exc)
            return DatabaseTransactionResult(
                success=False,
                message=f"Failed to rebuild cache: {exc}",
                error=exc,
            )

    def record_submission(self, record: SyncRecord) -> DatabaseTransactionResult:
        """Alias for record_successful_sync() — prefer the explicit name."""
        return self.record_successful_sync(record)

    # ── Phase 13 read API ──────────────────────────────────────────────────────

    def recent_history(self) -> List[HistoryEntry]:
        """
        Returns the last (up to 10) submissions as HistoryEntry objects,
        newest first.

        The view layer calls this method and receives typed domain objects;
        it never executes SQL.
        """
        if not self.db_path:
            return []
        try:
            with contextlib.closing(self._get_connection()) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT problem_number, problem_title, difficulty, language,
                           commit_hash, branch, commit_message, submission_time
                    FROM recent_submissions
                    ORDER BY id DESC
                """)
                rows = cursor.fetchall()

            return [
                HistoryEntry(
                    problem_number  = row["problem_number"],
                    problem_title   = row["problem_title"],
                    difficulty      = row["difficulty"],
                    language        = row["language"],
                    commit_hash     = row["commit_hash"]  or "",
                    branch          = row["branch"]       or "",
                    commit_message  = row["commit_message"] or "",
                    submission_time = row["submission_time"] or "",
                )
                for row in rows
            ]
        except sqlite3.Error as exc:
            logging.error("recent_history error: %s", exc)
            return []

    def statistics_snapshot(self) -> StatisticsSnapshot:
        """
        Returns an aggregate StatisticsSnapshot.

        Difficulty counts are durable running totals from the ``metadata``
        table and survive the 10-row rolling window.

        Language distribution and last_submission are derived from the
        ``recent_submissions`` rolling window.
        """
        if not self.db_path:
            return StatisticsSnapshot(
                total_submissions=0,
                easy=0, medium=0, hard=0,
                languages=(),
                last_submission=None,
            )
        try:
            with contextlib.closing(self._get_connection()) as conn:
                cursor = conn.cursor()

                # Durable totals
                cursor.execute("""
                    SELECT total_submissions, easy_count, medium_count, hard_count
                    FROM metadata WHERE id = 1
                """)
                meta = cursor.fetchone()
                total  = meta["total_submissions"] if meta else 0
                easy   = meta["easy_count"]        if meta else 0
                medium = meta["medium_count"]      if meta else 0
                hard   = meta["hard_count"]        if meta else 0

                # Language distribution from rolling window
                cursor.execute("""
                    SELECT language, COUNT(*) AS cnt
                    FROM recent_submissions
                    GROUP BY language
                    ORDER BY cnt DESC
                """)
                lang_rows = cursor.fetchall()
                languages = tuple(
                    LanguageStatistics(language=r["language"], count=r["cnt"])
                    for r in lang_rows
                )

                # Most recent submission time
                cursor.execute("""
                    SELECT submission_time FROM recent_submissions
                    ORDER BY id DESC LIMIT 1
                """)
                last_row = cursor.fetchone()
                last_submission = last_row["submission_time"] if last_row else None

            return StatisticsSnapshot(
                total_submissions=total,
                easy=easy,
                medium=medium,
                hard=hard,
                languages=languages,
                last_submission=last_submission,
            )

        except sqlite3.Error as exc:
            logging.error("statistics_snapshot error: %s", exc)
            return StatisticsSnapshot(
                total_submissions=0,
                easy=0, medium=0, hard=0,
                languages=(),
                last_submission=None,
            )

    def clear_history(self) -> DatabaseTransactionResult:
        """
        Clears the rolling submission window and resets all durable counters
        to zero in a single transaction.
        """
        if not self.db_path:
            return DatabaseTransactionResult(
                success=False,
                message="Database is not initialized.",
                error=RuntimeError("db_path is None"),
            )
        try:
            now = datetime.datetime.now(datetime.timezone.utc).isoformat()
            with contextlib.closing(self._get_connection()) as conn:
                with conn:
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM recent_submissions")
                    cursor.execute("""
                        UPDATE metadata
                        SET total_submissions = 0,
                            easy_count   = 0,
                            medium_count = 0,
                            hard_count   = 0,
                            updated_at   = ?
                        WHERE id = 1
                    """, (now,))
            logging.info("History cleared.")
            return DatabaseTransactionResult(success=True, message="History cleared.")
        except sqlite3.Error as exc:
            logging.error("clear_history error: %s", exc)
            return DatabaseTransactionResult(
                success=False,
                message=f"Clear failed: {exc}",
                error=exc,
            )

    # ── Legacy read helpers (preserved for backward compatibility) ─────────────

    def get_total_submission_count(self) -> int:
        """Returns the durable total submission count from the metadata table."""
        try:
            with contextlib.closing(self._get_connection()) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT total_submissions FROM metadata WHERE id = 1")
                row = cursor.fetchone()
                return row["total_submissions"] if row else 0
        except sqlite3.Error as e:
            logging.error("Error getting total submissions: %s", e)
            return 0

    def get_recent_submissions(self) -> List[Dict[str, Any]]:
        """
        Returns raw submission rows as dicts (for legacy callers).
        Prefer recent_history() for new code.
        """
        try:
            with contextlib.closing(self._get_connection()) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM recent_submissions ORDER BY id DESC")
                return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logging.error("Error getting recent submissions: %s", e)
            return []

    def clear_recent_history(self) -> None:
        """
        Legacy method: clears recent_submissions only (no counter reset).
        Prefer clear_history() for new code.
        """
        try:
            with contextlib.closing(self._get_connection()) as conn:
                with conn:
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM recent_submissions")
        except sqlite3.Error as e:
            logging.error("Error clearing recent history: %s", e)
