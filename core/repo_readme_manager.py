"""
core/repo_readme_manager.py
─────────────────────────────────────────────────────────────────────────────
RepoReadmeManager generates the repository-level README.md from RepositoryState.

Single Responsibility
─────────────────────
  • Generate Markdown for the repository's root README.md
  • Write it atomically to disk

What RepoReadmeManager is NOT
──────────────────────────────
  • It does NOT parse or read any existing README.md.
    README.md is output only — never input.
  • It does NOT touch Git.
  • It does NOT know about SQLite.
  • It does NOT access the UI.

No Timestamps
──────────────
  The generated README contains NO "Generated on:" or "Last updated:" timestamps.
  Timestamps create noisy Git diffs on every sync even when content is unchanged.
  Git history already serves as the authoritative timestamp.

Recent Activity
────────────────
  Displays the 5 most-recently-synced problems (computed from last_synced,
  never from a stored list).
"""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import List, Optional

from core.domain import ProblemStateEntry, RepositoryState

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

_RECENT_COUNT = 5  # how many recent problems to list in the README

# Difficulty display order for the stats table
_DIFFICULTY_ORDER = ("Easy", "Medium", "Hard")

# Language display name map (canonical key → display)
_LANG_DISPLAY = {
    "python":     "Python",
    "cpp":        "C++",
    "java":       "Java",
    "javascript": "JavaScript",
    "csharp":     "C#",
}


# ─────────────────────────────────────────────────────────────────────────────
# RepoReadmeManager
# ─────────────────────────────────────────────────────────────────────────────

class RepoReadmeManager:
    """
    Generates and writes the repository-level README.md from RepositoryState.

    Stateless — every call to generate() produces a self-contained document.
    Safe to instantiate multiple times; holds no mutable state.
    """

    # ── Public API ───────────────────────────────────────────────────────────

    def generate(self, state: RepositoryState) -> str:
        """
        Produces a complete Markdown string for the repository README.

        The string is generated entirely from RepositoryState.
        No files are read.  No timestamps are inserted.

        Returns the Markdown string (no trailing newlines beyond one).
        """
        sections = [
            self._section_title(),
            self._section_stats(state),
            self._section_difficulty(state),
            self._section_languages(state),
            self._section_recent(state),
        ]
        return "\n\n".join(s for s in sections if s.strip()) + "\n"

    def write(self, path: Path, content: str) -> bool:
        """
        Atomically writes content to path.

        Uses tempfile → os.replace() to guarantee atomicity.
        Returns True on success, False on failure.
        """
        try:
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
            logger.info("Repository README written to %s", path)
            return True
        except Exception as exc:
            logger.error("Failed to write repository README: %s", exc)
            return False

    # ── Section builders ─────────────────────────────────────────────────────

    @staticmethod
    def _section_title() -> str:
        return (
            "# LeetSync — LeetCode Solutions Repository\n\n"
            "A curated collection of LeetCode solutions managed with "
            "[LeetSync](https://github.com). "
            "Each solution includes a structured README and starter template."
        )

    @staticmethod
    def _section_stats(state: RepositoryState) -> str:
        return (
            "## Progress\n\n"
            f"| Metric | Count |\n"
            f"|--------|-------|\n"
            f"| Total Solved | **{state.total_solved}** |\n"
            f"| Easy | {state.easy_count} |\n"
            f"| Medium | {state.medium_count} |\n"
            f"| Hard | {state.hard_count} |"
        )

    @staticmethod
    def _section_difficulty(state: RepositoryState) -> str:
        """Progress bar using GitHub-compatible emoji blocks."""
        total = state.total_solved or 1  # avoid division by zero
        easy_pct   = round(state.easy_count   / total * 100)
        medium_pct = round(state.medium_count / total * 100)
        hard_pct   = round(state.hard_count   / total * 100)

        return (
            "## Difficulty Distribution\n\n"
            f"🟢 Easy &nbsp; **{state.easy_count}** ({easy_pct}%)  \n"
            f"🟡 Medium &nbsp; **{state.medium_count}** ({medium_pct}%)  \n"
            f"🔴 Hard &nbsp; **{state.hard_count}** ({hard_pct}%)"
        )

    @staticmethod
    def _section_languages(state: RepositoryState) -> str:
        if not state.language_counts:
            return ""

        rows = []
        for lang_key, count in sorted(state.language_counts, key=lambda x: -x[1]):
            display = _LANG_DISPLAY.get(lang_key, lang_key.capitalize())
            rows.append(f"| {display} | {count} |")

        table = "\n".join(rows)
        return (
            "## Language Distribution\n\n"
            "| Language | Solutions |\n"
            "|----------|----------|\n"
            f"{table}"
        )

    @staticmethod
    def _section_recent(state: RepositoryState) -> str:
        if not state.problems:
            return ""

        # Compute recent — sort by last_synced descending, take N
        recent: List[ProblemStateEntry] = sorted(
            state.problems,
            key=lambda e: e.last_synced,
            reverse=True,
        )[:_RECENT_COUNT]

        rows = []
        for p in recent:
            langs = ", ".join(
                _LANG_DISPLAY.get(lang, lang) for lang in sorted(p.languages)
            )
            rows.append(
                f"| [{p.problem_number}. {p.problem_title}]"
                f"(./{p.folder_name}/README.md) "
                f"| {p.difficulty} | {langs} |"
            )

        table = "\n".join(rows)
        return (
            "## Recent Activity\n\n"
            "| Problem | Difficulty | Languages |\n"
            "|---------|------------|-----------|\n"
            f"{table}"
        )
