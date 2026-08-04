"""
solution_manager.py
────────────────────────────────────────────────────────────────────────────
SolutionManager is the single authority over all solution folder and file
naming conventions, creation, validation, and rollback.

No other manager or view may construct solution paths or folder names.
"""
import logging
import shutil
import stat
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from core.workspace_manager import WorkspaceManager

# ─────────────────────────────────────────────────────────────────────────────
# Language mapping – single, centralized source of truth
# ─────────────────────────────────────────────────────────────────────────────

LANGUAGE_EXTENSIONS: Dict[str, str] = {
    "cpp":        ".cpp",
    "python":     ".py",
    "java":       ".java",
    "javascript": ".js",
    "csharp":     ".cs",
}

LANGUAGE_DISPLAY_NAMES: Dict[str, str] = {
    "cpp":        "C++",
    "python":     "Python",
    "java":       "Java",
    "javascript": "JavaScript",
    "csharp":     "C#",
}


# ─────────────────────────────────────────────────────────────────────────────
# Domain objects
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ProblemInfo:
    """Represents the identity of a LeetCode problem as supplied by the user."""
    problem_number: int          # e.g. 1
    problem_slug:   str          # e.g. "two-sum"
    problem_title:  str          # e.g. "Two Sum"
    language:       str          # canonical key, e.g. "python"
    difficulty:     str = ""     # optional; filled in later phases

    @property
    def extension(self) -> str:
        """Returns the file extension for this problem's language."""
        return LANGUAGE_EXTENSIONS.get(self.language, ".txt")


@dataclass
class SolutionCreationResult:
    """Returned by SolutionManager.create_solution() to communicate outcome."""
    success:         bool
    message:         str
    folder_path:     Optional[Path] = None
    solution_file:   Optional[Path] = None
    readme_file:     Optional[Path] = None
    error:           Optional[Exception] = None


@dataclass
class WriteReadmeResult:
    """Returned by SolutionManager.write_readme() to communicate outcome."""
    success:      bool
    message:      str
    readme_file:  Optional[Path] = None
    error:        Optional[Exception] = None


@dataclass
class WriteSolutionResult:
    """Returned by SolutionManager.write_solution_file() to communicate outcome."""
    success:        bool
    message:        str
    solution_file:  Optional[Path] = None
    error:          Optional[Exception] = None


@dataclass(frozen=True)
class SolutionNotes:
    """
    Immutable carrier for user-authored notes attached to a solution.

    Notes are treated as user-authored Markdown and are never reformatted
    or escaped by LeetSync.  The content field may be empty string if the
    user provides no notes.
    """
    content:    str          # raw user-authored Markdown (may be empty)
    created_at: str          # ISO-8601 UTC timestamp


# ─────────────────────────────────────────────────────────────────────────────
# Manager
# ─────────────────────────────────────────────────────────────────────────────

class SolutionManager:
    """
    Manages creation, validation, and path generation for LeetCode solution
    folders within the workspace repository.

    SolutionManager is the sole naming authority; no other component may
    construct solution folder or file paths independently.
    """

    def __init__(self, workspace_manager: WorkspaceManager) -> None:
        self.workspace_manager = workspace_manager

    # ── Naming API (public, reused by all future phases) ─────────────────────

    def generate_folder_name(self, problem_info: ProblemInfo) -> str:
        """
        Returns the canonical folder name for a problem.

        Format: ``NNNN-problem-slug``
        Example: ``0001-two-sum``
        """
        number_str = f"{problem_info.problem_number:04d}"
        slug = problem_info.problem_slug.strip().lower()
        return f"{number_str}-{slug}"

    def generate_solution_filename(self, problem_info: ProblemInfo) -> str:
        """
        Returns the canonical solution file name for a given language.

        Example: ``solution.py``
        """
        return f"solution{problem_info.extension}"

    def generate_readme_filename(self) -> str:
        """Returns the canonical README file name used inside every solution folder."""
        return "README.md"

    def get_solution_path(self, problem_info: ProblemInfo) -> Optional[Path]:
        """
        Returns the absolute path to the solution folder for the given problem.

        All access is routed through WorkspaceManager.get_safe_path() to
        prevent path traversal.
        """
        folder_name = self.generate_folder_name(problem_info)
        return self.workspace_manager.get_safe_path(f"repository/{folder_name}")

    def get_solution_file_path(self, problem_info: ProblemInfo) -> Optional[Path]:
        """Returns the absolute path to the solution source file."""
        folder = self.get_solution_path(problem_info)
        if folder is None:
            return None
        return folder / self.generate_solution_filename(problem_info)

    def get_readme_path(self, problem_info: ProblemInfo) -> Optional[Path]:
        """Returns the absolute path to the README inside a solution folder."""
        folder = self.get_solution_path(problem_info)
        if folder is None:
            return None
        return folder / self.generate_readme_filename()

    # ── Validation ───────────────────────────────────────────────────────────

    def validate_problem_number(self, number: int) -> bool:
        """Problem numbers must be positive integers."""
        return isinstance(number, int) and number > 0

    def validate_language(self, language: str) -> bool:
        """Language key must exist in the centralized mapping."""
        return language in LANGUAGE_EXTENSIONS

    def validate_slug(self, slug: str) -> bool:
        """
        A valid slug contains only lowercase letters, digits, and hyphens.
        This prevents directory-traversal characters such as ``/``, ``\\``,
        ``..``, ``<``, ``>``, etc. from leaking into filesystem paths.
        """
        import re
        return bool(slug) and bool(re.match(r'^[a-z0-9][a-z0-9\-]*$', slug))

    def solution_folder_exists(self, problem_info: ProblemInfo) -> bool:
        """Returns True if the solution folder already exists on disk."""
        path = self.get_solution_path(problem_info)
        if path is None:
            return False
        return path.exists() and path.is_dir()

    def solution_file_exists(self, problem_info: ProblemInfo) -> bool:
        """Returns True if the solution source file already exists on disk."""
        path = self.get_solution_file_path(problem_info)
        if path is None:
            return False
        return path.exists() and path.is_file()

    def readme_exists(self, problem_info: ProblemInfo) -> bool:
        """Returns True if README.md already exists inside the solution folder."""
        path = self.get_readme_path(problem_info)
        if path is None:
            return False
        return path.exists() and path.is_file()

    # ── Atomic Creation ──────────────────────────────────────────────────────

    def create_solution(self, problem_info: ProblemInfo) -> SolutionCreationResult:
        """
        Atomically creates the solution folder structure:

            repository/
            └── NNNN-problem-slug/
                ├── solution.<ext>   (empty stub)
                └── README.md        (empty, filled in future phases)

        If any step fails the partially created folder is rolled back, leaving
        the repository in a clean state.

        Returns a :class:`SolutionCreationResult` describing the outcome.
        """
        # ── Pre-flight validation ─────────────────────────────────────────
        if not self.validate_problem_number(problem_info.problem_number):
            return SolutionCreationResult(
                success=False,
                message=f"Invalid problem number: {problem_info.problem_number!r}. "
                        "Must be a positive integer.",
                error=ValueError("Invalid problem number."),
            )

        if not self.validate_language(problem_info.language):
            return SolutionCreationResult(
                success=False,
                message=f"Unsupported language: {problem_info.language!r}. "
                        f"Supported: {list(LANGUAGE_EXTENSIONS.keys())}",
                error=ValueError(f"Unsupported language: {problem_info.language!r}"),
            )

        if not self.validate_slug(problem_info.problem_slug):
            return SolutionCreationResult(
                success=False,
                message=f"Invalid slug: {problem_info.problem_slug!r}. "
                        "Slugs must contain only lowercase letters, digits, and hyphens.",
                error=ValueError(f"Invalid slug: {problem_info.problem_slug!r}"),
            )

        if not self.workspace_manager.is_valid():
            return SolutionCreationResult(
                success=False,
                message="Workspace is not configured or does not exist.",
                error=RuntimeError("Workspace not valid."),
            )

        folder_path = self.get_solution_path(problem_info)
        if folder_path is None:
            return SolutionCreationResult(
                success=False,
                message="Could not resolve a safe path for this solution. "
                        "Possible path traversal in slug.",
                error=ValueError("Unsafe solution path."),
            )

        # ── Atomic creation with rollback ─────────────────────────────────
        try:
            # Step 1: create directory (exist_ok=True allows sibling files & language updates)
            folder_path.mkdir(parents=True, exist_ok=True)

            # Step 2: create README.md (empty stub)
            readme_path = folder_path / self.generate_readme_filename()
            readme_path.touch()

            # Step 3: create solution file (empty stub)
            solution_path = folder_path / self.generate_solution_filename(problem_info)
            solution_path.touch()

            logging.info(
                "Solution created: %s (%s)",
                self.generate_folder_name(problem_info),
                problem_info.language,
            )

            return SolutionCreationResult(
                success=True,
                message="Solution created successfully.",
                folder_path=folder_path,
                solution_file=solution_path,
                readme_file=readme_path,
            )

        except Exception as exc:
            logging.error("Failed to create solution %s: %s", folder_path, exc)
            self._rollback_folder(folder_path)
            return SolutionCreationResult(
                success=False,
                message=f"Failed to create solution: {exc}",
                error=exc,
            )

    # ── Rollback ─────────────────────────────────────────────────────────────

    def _rollback_folder(self, folder_path: Path) -> None:
        """
        Removes a partially created solution folder.

        Handles read-only files on Windows (e.g. Git lock files) via a
        chmod-then-retry pattern.
        """
        if not folder_path.exists():
            return

        def _handle_readonly(func, path, exc_info):
            """onerror handler for shutil.rmtree on Windows read-only files."""
            if not os.access(path, os.W_OK):
                os.chmod(path, stat.S_IWUSR)
                func(path)
            else:
                raise exc_info[1]

        try:
            shutil.rmtree(folder_path, onerror=_handle_readonly)
            logging.info("Rolled back partial solution folder: %s", folder_path)
        except Exception as exc:
            logging.error("Rollback failed for %s: %s", folder_path, exc)

    # ── Utility ───────────────────────────────────────────────────────────────

    @staticmethod
    def supported_languages() -> Dict[str, str]:
        """Returns a mapping of language keys to their display names."""
        return dict(LANGUAGE_DISPLAY_NAMES)

    def write_readme(self, problem_info: ProblemInfo, document: "ReadmeDocument") -> "WriteReadmeResult":
        """
        Writes the Markdown content of a ReadmeDocument into the solution
        folder for the given problem.

        SolutionManager is the ONLY manager permitted to write solution files.
        ReadmeManager generates the document; SolutionManager persists it.

        Transactional behaviour:
          - The README is written atomically to a temporary path and then
            renamed so that a partial write never leaves a corrupted file.
          - If writing fails the original (empty-stub) README is restored.
        """
        from core.readme_manager import ReadmeDocument  # local import prevents circular dependency

        readme_path = self.get_readme_path(problem_info)
        if readme_path is None:
            return WriteReadmeResult(
                success=False,
                message="Could not resolve README path. Workspace may not be configured.",
                error=RuntimeError("README path is None."),
            )

        if not readme_path.parent.exists():
            return WriteReadmeResult(
                success=False,
                message=f"Solution folder does not exist: {readme_path.parent}",
                error=FileNotFoundError(str(readme_path.parent)),
            )

        # ── Atomic write via temp-then-rename ─────────────────────────────
        tmp_path = readme_path.with_suffix(".tmp")
        try:
            tmp_path.write_text(document.markdown, encoding="utf-8")
            tmp_path.replace(readme_path)   # atomic on POSIX; near-atomic on Windows

            logging.info("README written: %s", readme_path)
            return WriteReadmeResult(
                success=True,
                message="README written successfully.",
                readme_file=readme_path,
            )

        except Exception as exc:
            logging.error("Failed to write README %s: %s", readme_path, exc)
            # Clean up orphaned temp file
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            return WriteReadmeResult(
                success=False,
                message=f"Failed to write README: {exc}",
                error=exc,
            )

    def write_solution_file(
        self, problem_info: ProblemInfo, content: str
    ) -> WriteSolutionResult:
        """
        Writes language-starter template content to the solution source file.

        Uses the same atomic temp-then-rename strategy as ``write_readme()``.
        SolutionManager is the ONLY manager permitted to write solution files.

        Parameters
        ----------
        problem_info : ProblemInfo
            Identifies which solution folder and filename to write.
        content : str
            The template content produced by TemplateManager.
        """
        solution_path = self.get_solution_file_path(problem_info)
        if solution_path is None:
            return WriteSolutionResult(
                success=False,
                message="Could not resolve solution file path. Workspace may not be configured.",
                error=RuntimeError("Solution file path is None."),
            )

        if not solution_path.parent.exists():
            return WriteSolutionResult(
                success=False,
                message=f"Solution folder does not exist: {solution_path.parent}",
                error=FileNotFoundError(str(solution_path.parent)),
            )

        tmp_path = solution_path.with_suffix(solution_path.suffix + ".tmp")
        try:
            tmp_path.write_text(content, encoding="utf-8")
            tmp_path.replace(solution_path)

            logging.info("Solution file written: %s", solution_path)
            return WriteSolutionResult(
                success=True,
                message="Solution file written successfully.",
                solution_file=solution_path,
            )

        except Exception as exc:
            logging.error("Failed to write solution file %s: %s", solution_path, exc)
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            return WriteSolutionResult(
                success=False,
                message=f"Failed to write solution file: {exc}",
                error=exc,
            )

