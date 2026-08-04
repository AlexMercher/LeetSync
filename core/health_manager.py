"""
core/health_manager.py
─────────────────────────────────────────────────────────────────────────────
HealthManager owns repository health checks, mode determination, and silent
restoration.

Single Responsibility
─────────────────────
  • Repository health checks (6 checks, in order)
  • Silent restoration via git checkout HEAD -- <file>
  • Mode determination: "online" | "offline" | "protected"

What HealthManager is NOT
──────────────────────────
  • It does NOT orchestrate the sync pipeline.
  • It does NOT write solution files.
  • It does NOT know about the UI.
  • Internet connectivity is NOT a health check.

Protected Mode
───────────────
  Disables: Create Solution, Sync, Push
  Allows:   Settings, History, Statistics, Dashboard, Workspace Change, Restore

Health Checks (in order)
─────────────────────────
  1. .git directory exists
  2. No merge / rebase / cherry-pick in progress
  3. .leetsync.json (identity file) exists
  4. .leetsync-state.json (state file) exists
  5. State file parses as valid JSON
  6. Schema version is recognized (== 1)

Silent Restoration
──────────────────
  If check 3 or 4 fails: attempt git checkout HEAD -- <file>
  If checkout succeeds:  re-run check; if now passing, continue silently
  If checkout fails:     enter Protected Mode (user sees error)

Mode Determination
──────────────────
  protected_mode = any unresolvable health failure after restoration attempt
  offline_mode   = healthy + GitHub unreachable (checked lazily by caller)
  online_mode    = healthy + GitHub reachable
"""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from core.repository_manager import RepositoryManager
from core.state_manager import StateManager

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

_IDENTITY_FILE = ".leetsync.json"
_STATE_FILE    = ".leetsync-state.json"
_SCHEMA_VERSION = 1


# ─────────────────────────────────────────────────────────────────────────────
# Domain objects
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class HealthReport:
    """
    The result of HealthManager.check_repository_health().

    ``healthy``  — True when repository is healthy ("online", "offline") or ready ("initializing").
    ``mode``     — "not_configured" | "initializing" | "online" | "offline" | "protected"
    ``failed_checks`` — names of checks that failed AND could not be restored.
    ``message``  — human-readable summary.
    ``restored_files`` — files that were silently restored (user sees nothing).
    ``needs_user_action`` — files that could NOT be restored (triggers protected mode).
    """
    healthy:            bool
    mode:               str             # "not_configured" | "initializing" | "online" | "offline" | "protected"
    failed_checks:      tuple           # tuple[str, ...] unresolvable failures
    message:            str
    restored_files:     tuple = ()      # tuple[str, ...] silently restored
    needs_user_action:  tuple = ()      # tuple[str, ...] requiring user intervention

    @property
    def can_create_solution(self) -> bool:
        """Returns True if the current mode permits creating solutions."""
        return self.mode in ("online", "offline", "initializing")


@dataclass(frozen=True)
class RestoreResult:
    """Returned by HealthManager.attempt_silent_restore()."""
    success:  bool
    message:  str
    filename: str
    error:    Optional[Exception] = None


# ─────────────────────────────────────────────────────────────────────────────
# HealthManager
# ─────────────────────────────────────────────────────────────────────────────

class HealthManager:
    """
    Checks repository health and determines the current operational mode.

    State Machine
    ─────────────
      "not_configured" — Workspace root or repository/ missing.
      "protected"      — Missing .git, corrupted state file, or foreign files exist.
      "initializing"   — .git exists AND zero files/folders exist outside .git/.
      "online"         — Fully operational + GitHub reachable.
      "offline"        — Fully operational + GitHub unreachable.

    HealthManager determines repository state only. It MUST NEVER create, modify,
    or repair repository contents except for the existing silent restoration of
    required internal files from HEAD. Bootstrapping remains the responsibility of
    NewSolutionView after the first successful solution creation.
    """

    def __init__(
        self,
        repository_manager: RepositoryManager,
        state_manager: StateManager,
    ) -> None:
        self.repository_manager = repository_manager
        self.state_manager      = state_manager

    # ── Public API ───────────────────────────────────────────────────────────

    def check_repository_health(self) -> HealthReport:
        """
        Runs repository health checks according to the Phase 16.2 state machine.

        Returns HealthReport with mode "not_configured", "initializing", "online",
        "offline", or "protected".
        """
        repo_path = self.repository_manager.repo_path

        if not repo_path or not repo_path.exists():
            return HealthReport(
                healthy=False,
                mode="not_configured",
                failed_checks=("repository_path_missing",),
                message="Repository path is not configured or does not exist.",
            )

        failed:   list[str] = []
        restored: list[str] = []
        needs_action: list[str] = []

        # ── Step 1: .git exists ──────────────────────────────────────────
        git_dir = repo_path / ".git"
        if not git_dir.exists() or not git_dir.is_dir():
            return HealthReport(
                healthy=False,
                mode="protected",
                failed_checks=("git_missing",),
                message="Repository is not a Git repository (.git missing).",
            )

        # ── Step 2: No operation in progress ────────────────────────────
        op_in_progress = self._detect_operation_in_progress(repo_path)
        if op_in_progress:
            return HealthReport(
                healthy=False,
                mode="protected",
                failed_checks=(f"operation_in_progress:{op_in_progress}",),
                message=f"Git operation in progress: {op_in_progress}. "
                        "Complete or abort it before using LeetSync.",
            )

        # ── Step 3: Check items outside .git ────────────────────────────
        items_outside_git = [p for p in repo_path.iterdir() if p.name != ".git"]

        if len(items_outside_git) == 0:
            # Repository contains ONLY Git metadata — ready for initialization!
            return HealthReport(
                healthy=True,
                mode="initializing",
                failed_checks=(),
                message="Repository is empty and ready for initialization.",
            )

        # ── Step 4: Validate LeetSync markers for non-empty repository ──
        identity_path = repo_path / _IDENTITY_FILE
        if not identity_path.exists():
            restore = self.attempt_silent_restore(_IDENTITY_FILE, repo_path)
            if restore.success:
                restored.append(_IDENTITY_FILE)
                logger.info("Silently restored %s", _IDENTITY_FILE)
            else:
                failed.append("identity_missing")
                needs_action.append(_IDENTITY_FILE)
                logger.warning("Could not restore %s: %s", _IDENTITY_FILE, restore.message)

        state_path = repo_path / _STATE_FILE
        if not state_path.exists():
            restore = self.attempt_silent_restore(_STATE_FILE, repo_path)
            if restore.success:
                restored.append(_STATE_FILE)
                logger.info("Silently restored %s", _STATE_FILE)
            else:
                failed.append("state_missing")
                needs_action.append(_STATE_FILE)
                logger.warning("Could not restore %s: %s", _STATE_FILE, restore.message)

        if state_path.exists():
            state = self.state_manager.load_state()
            if state is None:
                failed.append("state_parse_error")
            elif state.schema_version != _SCHEMA_VERSION:
                failed.append(f"schema_version_unknown:{state.schema_version}")
            else:
                from core.solution_manager import LANGUAGE_EXTENSIONS
                for problem in state.problems:
                    folder_path = repo_path / problem.folder_name
                    if not folder_path.exists() or not folder_path.is_dir():
                        failed.append(f"missing_folder:{problem.folder_name}")
                        needs_action.append(problem.folder_name)
                    else:
                        for lang in problem.languages:
                            ext = LANGUAGE_EXTENSIONS.get(lang, ".txt")
                            sol_file = folder_path / f"solution{ext}"
                            if not sol_file.exists():
                                failed.append(f"missing_solution_file:{problem.folder_name}/solution{ext}")
                                needs_action.append(f"{problem.folder_name}/solution{ext}")

        if failed:
            return HealthReport(
                healthy=False,
                mode="protected",
                failed_checks=tuple(failed),
                message=(
                    f"Repository integrity check failed: {', '.join(failed)}. "
                    "The repository contains unmanaged or corrupted files."
                ),
                restored_files=tuple(restored),
                needs_user_action=tuple(needs_action),
            )

        return HealthReport(
            healthy=True,
            mode="online",  # Caller upgrades to "offline" if network unreachable
            failed_checks=(),
            message="Repository is healthy.",
            restored_files=tuple(restored),
            needs_user_action=(),
        )

    def attempt_silent_restore(
        self,
        filename: str,
        repo_path: Path,
    ) -> RestoreResult:
        """
        Attempts to restore a missing file via git checkout HEAD -- <filename>.

        Silent recovery is strictly restricted to LeetSync metadata files (.leetsync.json,
        .leetsync-state.json). User solution files are NEVER silently restored or overwritten.
        """
        if filename not in (_IDENTITY_FILE, _STATE_FILE):
            return RestoreResult(
                success=False,
                message=f"Silent restore is restricted to metadata files only ({_IDENTITY_FILE}, {_STATE_FILE}). "
                        f"User file '{filename}' cannot be silently restored.",
                filename=filename,
                error=PermissionError("User files cannot be silently restored."),
            )

        try:
            result = subprocess.run(
                ["git", "checkout", "HEAD", "--", filename],
                cwd=str(repo_path),
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode == 0:
                return RestoreResult(
                    success=True,
                    message=f"Restored {filename} from HEAD.",
                    filename=filename,
                )
            else:
                stderr = result.stderr.strip()
                return RestoreResult(
                    success=False,
                    message=f"git checkout HEAD -- {filename} failed: {stderr}",
                    filename=filename,
                    error=RuntimeError(stderr),
                )
        except subprocess.TimeoutExpired as exc:
            return RestoreResult(
                success=False,
                message=f"git checkout timed out for {filename}.",
                filename=filename,
                error=exc,
            )
        except FileNotFoundError as exc:
            return RestoreResult(
                success=False,
                message="git executable not found. Is Git installed?",
                filename=filename,
                error=exc,
            )
        except Exception as exc:
            logger.error("Silent restore failed for %s: %s", filename, exc)
            return RestoreResult(
                success=False,
                message=f"Unexpected error restoring {filename}: {exc}",
                filename=filename,
                error=exc,
            )

    def get_mode(self, health: Optional[HealthReport] = None) -> str:
        """
        Returns the current operational mode.

        "protected" — repository integrity cannot be guaranteed.
                      Create, Sync, Push are disabled.

        "offline"   — repository is healthy but GitHub is unreachable.
                      Create, commit, update state are allowed.
                      Push is disabled.

        "online"    — fully operational.

        If health is None, a fresh check is performed.
        Connectivity check (online vs offline) is the caller's responsibility;
        pass a HealthReport with mode="offline" to surface it here.
        """
        if health is not None:
            return health.mode
        report = self.check_repository_health()
        return report.mode

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _detect_operation_in_progress(repo_path: Path) -> Optional[str]:
        """
        Returns the name of any Git operation currently in progress, or None.

        Checks for MERGE_HEAD, CHERRY_PICK_HEAD, REVERT_HEAD, REBASE_MERGE,
        REBASE_APPLY to detect merge / cherry-pick / revert / rebase states.
        """
        git_dir = repo_path / ".git"
        markers = {
            "MERGE_HEAD":       "merge",
            "CHERRY_PICK_HEAD": "cherry-pick",
            "REVERT_HEAD":      "revert",
        }
        for filename, op_name in markers.items():
            if (git_dir / filename).exists():
                return op_name

        if (git_dir / "rebase-merge").is_dir() or (git_dir / "rebase-apply").is_dir():
            return "rebase"

        return None
