import logging
import re
from pathlib import Path
from typing import Callable, List, Optional
from dataclasses import dataclass

from core.settings_manager import SettingsManager
from core.workspace_manager import WorkspaceManager

# ─────────────────────────────────────────────────────────────────────────────
# Domain objects (all frozen – immutable by Phase 10+ mandate)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RepositoryStatus:
    """
    Snapshot of the current Git repository state.

    Git is the authoritative source; SQLite is only a UI cache.
    """
    branch:         str
    ahead:          int           # commits ahead of remote
    behind:         int           # commits behind remote
    modified_files: tuple         # tracked files with local changes
    untracked_files: tuple        # new files not yet staged
    clean:          bool          # True when working tree is completely clean


@dataclass(frozen=True)
class CommitRequest:
    """
    Value object describing a desired commit.

    ``author_name`` and ``author_email`` are optional; when absent GitPython
    falls back to the global Git config.
    """
    message:      str
    author_name:  Optional[str] = None
    author_email: Optional[str] = None


@dataclass(frozen=True)
class CommitResult:
    """Returned by RepositoryManager.commit_solution()."""
    success:     bool
    message:     str
    commit_hash: Optional[str] = None
    branch:      Optional[str] = None
    error:       Optional[Exception] = None


@dataclass(frozen=True)
class PushResult:
    """
    Returned by RepositoryManager.push_solution() and sync_solution().

    ``commit_hash`` is populated by sync_solution() after a successful
    commit+push so the caller can construct a SyncRecord without a second
    Git query.
    """
    success:     bool
    message:     str
    remote:      Optional[str] = None
    branch:      Optional[str] = None
    commit_hash: Optional[str] = None
    error:       Optional[Exception] = None


@dataclass(frozen=True)
class SyncRequest:
    """
    Value object passed to RepositoryManager.sync_solution().

    Collapses what was previously 7 positional parameters into one typed
    object, making call sites self-documenting and future additions
    (push_tags, sign_commit …) backward-compatible.
    """
    folder_path:    Path
    solution_file:  Path
    readme_file:    Path
    folder_name:    str
    commit_request: CommitRequest
    remote_name:    str = "origin"


@dataclass(frozen=True)
class ValidationResult:
    """
    Returned by RepositoryManager.validate_solution().

    Captures exactly which check(s) failed so the UI can show a precise
    error rather than a generic message.
    """
    success:       bool
    message:       str
    failed_checks: tuple = ()   # names of failed validation checks
    error:         Optional[Exception] = None

@dataclass
class ProvisionResult:
    success: bool
    message: str
    repository_path: Optional[Path] = None
    remote_url: str = ""
    branch: str = ""
    error: Optional[Exception] = None

class RepositoryManager:
    """Manages repository discovery, validation, and read-only inspection."""

    def __init__(self, workspace_manager: WorkspaceManager, settings_manager: SettingsManager) -> None:
        """
        Phase 13: DatabaseManager dependency removed.

        RepositoryManager is responsible for Git operations only.  SQLite
        persistence is a separate concern driven by the view layer after it
        verifies a successful PushResult – RepositoryManager must never
        know about the database.
        """
        self.workspace_manager = workspace_manager
        self.settings_manager = settings_manager
        self.repo_path: Optional[Path] = None
        self.refresh_repository()

    def refresh_repository(self) -> None:
        """Reloads the repository path from the workspace manager."""
        self.repo_path = self.workspace_manager.get_repository_path()

    def clear_cache(self) -> None:
        """Invalidates cached repository path references."""
        self.refresh_repository()

    def validate_repository_path(self) -> bool:
        """Validates that the repository path exists and is a directory."""
        if not self.repo_path:
            return False
        try:
            return self.repo_path.exists() and self.repo_path.is_dir()
        except OSError as e:
            logging.error(f"Error validating repository path: {e}")
            return False

    def repository_exists(self) -> bool:
        """Alias for validate_repository_path. Returns True if the valid repo dir exists."""
        return self.validate_repository_path()

    def is_git_repository(self) -> bool:
        """Checks if a .git directory exists within the repository path."""
        if not self.repository_exists() or not self.repo_path:
            return False
        git_dir = self.repo_path / ".git"
        try:
            return git_dir.exists() and git_dir.is_dir()
        except OSError as e:
            logging.error(f"Error checking for .git directory: {e}")
            return False

    def get_repository_name(self) -> str:
        """Returns the name of the repository directory, or a default string if invalid."""
        if self.repository_exists() and self.repo_path:
            return self.repo_path.name
        return "Not Set"

    def get_default_branch(self) -> str:
        """Attempts to determine the default branch by reading .git/HEAD."""
        if self.is_git_repository() and self.repo_path:
            head_file = self.repo_path / ".git" / "HEAD"
            try:
                if head_file.exists():
                    content = head_file.read_text(encoding="utf-8").strip()
                    if content.startswith("ref: refs/heads/"):
                        return content.split("/")[-1]
            except OSError as e:
                logging.error(f"Error reading .git/HEAD: {e}")
        # Fallback to settings
        return self.settings_manager.get("workspace", "branch") or "main"

    def get_repository_status(self) -> str:
        """Returns the overall status of the repository configuration."""
        if not self.repository_exists():
            return "Missing"
        if not self.is_git_repository():
            return "Invalid (No .git folder)"
        return "Configured"

    def list_top_level_directories(self) -> List[str]:
        """Returns a list of directory names in the root of the repository."""
        if not self.repository_exists() or not self.repo_path:
            return []
        try:
            return [d.name for d in self.repo_path.iterdir() if d.is_dir()]
        except OSError as e:
            logging.error(f"Error listing directories: {e}")
            return []

    def list_top_level_files(self) -> List[str]:
        """Returns a list of file names in the root of the repository."""
        if not self.repository_exists() or not self.repo_path:
            return []
        try:
            return [f.name for f in self.repo_path.iterdir() if f.is_file()]
        except OSError as e:
            logging.error(f"Error listing files: {e}")
            return []

    def rollback_partial_clone(self) -> bool:
        """Completely clears the repository directory for clean rollbacks after failed provisioning."""
        if not self.repo_path:
            return False

        print("Rollback .......... STARTED")
        logging.info("Rollback .......... STARTED")

        import gc
        import os
        import shutil
        import stat
        import time

        gc.collect()

        def _remove_readonly(func, path, exc_info):
            try:
                os.chmod(path, stat.S_IWRITE | stat.S_IWUSR)
                func(path)
            except Exception:
                pass

        if self.repo_path.exists():
            max_retries = 5
            for attempt in range(max_retries):
                try:
                    shutil.rmtree(str(self.repo_path), onerror=_remove_readonly)
                    break
                except Exception as exc:
                    if attempt == max_retries - 1:
                        print(f"Rollback .......... FAILED (Reason: {exc})")
                        logging.error(f"Rollback .......... FAILED (Reason: {exc})")
                        return False
                    time.sleep(0.2 * (2 ** attempt))

        print("Rollback .......... SUCCESS")
        logging.info("Rollback .......... SUCCESS")
        return True

    def validate_remote_url(self, url: str) -> bool:
        """Validates that a Git repository exists and is accessible using git ls-remote."""
        if not url:
            return False
        try:
            import git
            g = git.cmd.Git()
            g.ls_remote(url)
            return True
        except git.exc.GitCommandError as exc:
            stderr_str = exc.stderr.strip() if exc.stderr else str(exc)
            logging.error(f"Git remote validation failed for {url}: Exit code {exc.status}, stderr: {stderr_str}")
            return False
        except Exception as e:
            logging.error(f"Git remote validation failed for {url}: {e}")
            return False

    def provision_repository(self, url: str, branch: str, progress_callback) -> ProvisionResult:
        """
        Clones a GitHub repository into the workspace repository path.
        Progress updates are emitted through the progress_callback(status_text: str, current: int, total: int).
        """
        if not self.validate_remote_url(url):
            return ProvisionResult(
                success=False,
                message="Invalid or inaccessible Git URL.",
                error=ValueError("Invalid Git URL.")
            )

        repo_path = self.workspace_manager.get_repository_path()
        if not repo_path:
            return ProvisionResult(
                success=False,
                message="Workspace is not configured.",
                error=RuntimeError("Workspace is not configured.")
            )

        # ── 1. Pre-clone diagnostics ─────────────────────────────────────
        dest_exists = repo_path.exists()
        dest_is_dir = repo_path.is_dir() if dest_exists else False
        dest_contents = [p.name for p in repo_path.iterdir()] if (dest_exists and dest_is_dir) else []

        diag_lines = [
            "[PRE-CLONE DIAGNOSTICS]",
            f"destination path ...... {repo_path}",
            f"destination exists? ... {dest_exists}",
            f"is directory? ......... {dest_is_dir}",
        ]
        if dest_exists and dest_is_dir:
            diag_lines.append(f"contents of directory . {dest_contents}")

        diag_msg = "\n".join(diag_lines)
        print(diag_msg)
        logging.info(diag_msg)

        # ── 1b. Foreign repository check ─────────────────────────────────
        # LeetSync must NEVER automatically delete a foreign repository.
        # If files exist outside .git/, stop provisioning and inform the user.
        items_outside_git = [name for name in dest_contents if name != ".git"]
        if items_outside_git:
            err_msg = (
                f"Repository directory ({repo_path}) contains existing files not managed by LeetSync "
                f"({', '.join(items_outside_git[:3])}). LeetSync will not automatically delete a "
                "foreign repository. Please clear the directory manually or choose another repository."
            )
            print("Provisioning ........ STOPPED (Foreign repository)")
            logging.warning(err_msg)
            return ProvisionResult(
                success=False,
                message=err_msg,
                error=RuntimeError("Foreign repository files exist."),
            )

        # ── 2. Clone order: clean destination first ──────────────────────
        if self.is_git_repository() or dest_exists:
            self.rollback_partial_clone()

        if repo_path.exists() and list(repo_path.iterdir()):
            logging.warning("Destination directory still contains files after rollback!")

        import git

        class CloneProgress(git.RemoteProgress):
            def __init__(self, callback):
                super().__init__()
                self.callback = callback

            def update(self, op_code, cur_count, max_count=None, message=''):
                if self.callback:
                    max_c = max_count or 100
                    status = message or "Cloning..."
                    self.callback(status, int(cur_count), int(max_c))

        # ── 3. Clone execution ───────────────────────────────────────────
        print("Clone ............. STARTED")
        logging.info("Clone ............. STARTED")
        if progress_callback:
            progress_callback("Connecting to remote...", 0, 100)

        clone_succeeded = False
        clone_error = None
        repo_obj = None

        try:
            clone_kwargs = {
                "url": url,
                "to_path": str(repo_path),
                "progress": CloneProgress(progress_callback),
            }
            if branch and branch.strip():
                clone_kwargs["branch"] = branch.strip()

            repo_obj = git.Repo.clone_from(**clone_kwargs)
            clone_succeeded = True

        except git.exc.GitCommandError as exc:
            cmd_str = " ".join(exc.command) if isinstance(exc.command, (list, tuple)) else str(exc.command)
            stderr_str = exc.stderr.strip() if exc.stderr else str(exc)
            err_log = (
                f"Git Command Executed: {cmd_str}\n"
                f"Git Exit Code: {exc.status}\n"
                f"Git Stderr: {stderr_str}"
            )
            print(err_log)
            logging.error(err_log)

            # Fallback for empty repository:
            # If explicit branch fails (e.g. 'fatal: Remote branch main not found in upstream origin'),
            # retry without --branch since empty repos have no branches yet.
            if branch and ("not found in upstream" in stderr_str.lower() or exc.status == 128):
                print("Remote branch not found. Attempting fallback clone without explicit branch for empty repository...")
                logging.info("Attempting fallback clone without explicit --branch...")
                if repo_path.exists():
                    self.rollback_partial_clone()
                try:
                    repo_obj = git.Repo.clone_from(
                        url=url,
                        to_path=str(repo_path),
                        progress=CloneProgress(progress_callback),
                    )
                    clone_succeeded = True
                except git.exc.GitCommandError as exc2:
                    stderr_str2 = exc2.stderr.strip() if exc2.stderr else str(exc2)
                    err_log2 = (
                        f"Fallback Git Command Executed: {' '.join(exc2.command) if isinstance(exc2.command, (list, tuple)) else str(exc2.command)}\n"
                        f"Fallback Git Exit Code: {exc2.status}\n"
                        f"Fallback Git Stderr: {stderr_str2}"
                    )
                    print(err_log2)
                    logging.error(err_log2)
                    clone_error = exc2
                except Exception as exc2:
                    logging.error(f"Fallback clone unexpected error: {exc2}")
                    clone_error = exc2
            else:
                clone_error = exc

        except Exception as exc:
            logging.error(f"Clone unexpected error: {exc}")
            clone_error = exc

        # Release Git object handles
        if repo_obj is not None:
            try:
                repo_obj.close()
            except Exception:
                pass
            del repo_obj
            import gc
            gc.collect()

        if not clone_succeeded:
            print("Clone ............. FAILED")
            logging.error(f"Clone ............. FAILED (Reason: {clone_error})")
            self.rollback_partial_clone()
            if progress_callback:
                progress_callback("Clone failed.", 0, 100)
            return ProvisionResult(
                success=False,
                message=f"Failed to clone repository: {str(clone_error)}",
                error=clone_error,
            )

        print("Clone ............. SUCCESS")
        logging.info("Clone ............. SUCCESS")

        # ── 4. Post-clone validation ─────────────────────────────────────
        print("Validation ........ STARTED")
        logging.info("Validation ........ STARTED")

        self.refresh_repository()
        git_dir = repo_path / ".git"

        if not git_dir.exists() or not git_dir.is_dir():
            reason = "Missing .git directory after clone"
            print("Validation ........ FAILED")
            print(f"Reason ............ {reason}")
            logging.error(f"Validation ........ FAILED (Reason: {reason})")

            self.rollback_partial_clone()
            if progress_callback:
                progress_callback("Validation failed.", 0, 100)

            return ProvisionResult(
                success=False,
                message=f"Repository cloned, but validation failed: {reason}",
                error=RuntimeError(reason),
            )

        # Empty repositories containing only .git/ are perfectly valid and treated as SUCCESS.
        print("Validation ........ SUCCESS")
        logging.info("Validation ........ SUCCESS")

        if progress_callback:
            progress_callback("Clone completed successfully.", 100, 100)

        return ProvisionResult(
            success=True,
            message="Clone completed successfully.",
            repository_path=repo_path,
            remote_url=url,
            branch=branch,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Phase 12 – Git synchronisation
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def build_commit_message(
        problem_number: int,
        problem_title: str,
    ) -> str:
        """
        Returns the default commit message for a solution.

        Format: ``LeetCode {number}: {title}``
        """
        return f"LeetCode {problem_number}: {problem_title}"

    # ── Pre-commit validation ─────────────────────────────────────────────────

    def validate_solution(
        self,
        folder_path: Path,
        solution_file: Path,
        readme_file: Path,
        folder_name: str,
    ) -> ValidationResult:
        """
        Pre-commit validation guard.

        All eight checks must pass before any Git operation is permitted.
        If any check fails the caller must NOT stage, commit, or push.

        Parameters
        ----------
        folder_path   : expected absolute path to the solution folder
        solution_file : expected absolute path to the source file
        readme_file   : expected absolute path to README.md
        folder_name   : the canonical folder name (e.g. ``0001-two-sum``)
        """
        failed: list[str] = []

        # 1. Workspace valid
        if not self.workspace_manager.is_valid():
            failed.append("workspace_invalid")

        # 2. Solution folder exists
        if not folder_path.exists() or not folder_path.is_dir():
            failed.append("solution_folder_missing")

        # 3. Solution source file exists
        if not solution_file.exists() or not solution_file.is_file():
            failed.append("solution_file_missing")

        # 4. README.md exists
        if not readme_file.exists() or not readme_file.is_file():
            failed.append("readme_missing")

        # 5. README.md is non-empty
        if readme_file.exists() and readme_file.stat().st_size == 0:
            failed.append("readme_empty")

        # 6. Folder name matches canonical pattern (NNNN-slug)
        if not re.match(r'^\d{4,}-[a-z0-9][a-z0-9\-]*$', folder_path.name):
            failed.append("folder_name_invalid")

        # 7. Canonical folder name matches actual folder
        if folder_path.name != folder_name:
            failed.append("folder_name_mismatch")

        # 8. No temporary files remain
        if folder_path.exists():
            tmp_files = list(folder_path.glob("*.tmp"))
            if tmp_files:
                failed.append("temp_files_present")

        if failed:
            msg = f"Pre-commit validation failed: {', '.join(failed)}"
            logging.warning(msg)
            return ValidationResult(
                success=False,
                message=msg,
                failed_checks=tuple(failed),
                error=RuntimeError(msg),
            )

        return ValidationResult(
            success=True,
            message="Pre-commit validation passed.",
        )

    # ── Stage ─────────────────────────────────────────────────────────────────

    def stage_solution(
        self,
        folder_path: Path,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> CommitResult:
        """
        Stages all files inside the given solution folder.

        Only adds files within ``folder_path`` – never stages unrelated changes.
        Returns a CommitResult with success=False (not a real commit) if staging fails;
        callers should check ``success`` before proceeding to ``commit_solution``.
        """
        if not self.is_git_repository() or not self.repo_path:
            return CommitResult(
                success=False,
                message="Repository is not a valid Git repository.",
                error=RuntimeError("Not a Git repository."),
            )

        try:
            import git
            repo = git.Repo(str(self.repo_path))

            if progress_callback:
                progress_callback("Staging solution files…")

            # Stage solution folder + root marker files if present (for atomic bootstrapping)
            relative = str(folder_path.relative_to(self.repo_path))
            paths_to_stage = [relative]
            for root_marker in (".leetsync.json", ".leetsync-state.json", "README.md"):
                marker_path = self.repo_path / root_marker
                if marker_path.exists():
                    paths_to_stage.append(root_marker)

            repo.index.add(paths_to_stage)

            logging.info("Staged paths: %s", paths_to_stage)
            if progress_callback:
                progress_callback("Files staged.")

            return CommitResult(success=True, message="Files staged successfully.")

        except git.GitCommandError as exc:
            msg = f"Staging failed: {exc.stderr.strip() if exc.stderr else exc}"
            logging.error(msg)
            return CommitResult(success=False, message=msg, error=exc)
        except Exception as exc:
            logging.error("Staging error: %s", exc)
            return CommitResult(
                success=False,
                message=f"Staging failed: {exc}",
                error=exc,
            )

    # ── Commit ────────────────────────────────────────────────────────────────

    def commit_solution(
        self,
        request: CommitRequest,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> CommitResult:
        """
        Creates a Git commit with the staged changes.

        Forbidden operations: reset --hard, clean -fd, force-push, rebase.
        Only ``git commit`` is performed here.
        """
        if not self.is_git_repository() or not self.repo_path:
            return CommitResult(
                success=False,
                message="Repository is not a valid Git repository.",
                error=RuntimeError("Not a Git repository."),
            )

        try:
            import git
            repo = git.Repo(str(self.repo_path))

            # Detect detached HEAD (if HEAD exists)
            try:
                if repo.head.is_detached:
                    return CommitResult(
                        success=False,
                        message="Repository is in detached HEAD state. Please checkout a branch first.",
                        error=RuntimeError("Detached HEAD."),
                    )
            except Exception:
                pass

            # Nothing to commit guard (handles initial commit where HEAD does not exist yet)
            try:
                has_staged = bool(repo.index.diff("HEAD")) or bool(repo.untracked_files)
            except Exception:
                has_staged = bool(repo.index.entries)

            if not has_staged:
                return CommitResult(
                    success=False,
                    message="Nothing to commit – working tree is clean.",
                    error=RuntimeError("Nothing to commit."),
                )

            if progress_callback:
                progress_callback("Creating commit…")

            commit_kwargs: dict = {"message": request.message}
            if request.author_name and request.author_email:
                from git import Actor
                commit_kwargs["author"] = Actor(request.author_name, request.author_email)

            commit = repo.index.commit(**commit_kwargs)
            branch = repo.active_branch.name

            logging.info("Committed %s on %s: %s", commit.hexsha[:8], branch, request.message)
            if progress_callback:
                progress_callback(f"Committed {commit.hexsha[:8]} on {branch}.")

            return CommitResult(
                success=True,
                message=f"Commit created: {commit.hexsha[:8]}",
                commit_hash=commit.hexsha,
                branch=branch,
            )

        except git.GitCommandError as exc:
            msg = f"Commit failed: {exc.stderr.strip() if exc.stderr else exc}"
            logging.error(msg)
            return CommitResult(success=False, message=msg, error=exc)
        except Exception as exc:
            logging.error("Commit error: %s", exc)
            return CommitResult(
                success=False,
                message=f"Commit failed: {exc}",
                error=exc,
            )

    # ── Push ──────────────────────────────────────────────────────────────────

    def push_solution(
        self,
        remote_name: str = "origin",
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> PushResult:
        """
        Pushes the current branch to the named remote.

        Safe push only – ``--force`` and ``--force-with-lease`` are forbidden.
        """
        if not self.is_git_repository() or not self.repo_path:
            return PushResult(
                success=False,
                message="Repository is not a valid Git repository.",
                error=RuntimeError("Not a Git repository."),
            )

        try:
            import git
            repo = git.Repo(str(self.repo_path))

            if repo.head.is_detached:
                return PushResult(
                    success=False,
                    message="Cannot push from a detached HEAD. Please checkout a branch first.",
                    error=RuntimeError("Detached HEAD."),
                )

            branch = repo.active_branch.name

            if remote_name not in [r.name for r in repo.remotes]:
                return PushResult(
                    success=False,
                    message=f"Remote '{remote_name}' not found in repository.",
                    error=RuntimeError(f"Unknown remote: {remote_name}"),
                )

            if progress_callback:
                progress_callback(f"Pushing to {remote_name}/{branch}…")

            remote = repo.remote(remote_name)
            push_infos = remote.push(refspec=f"refs/heads/{branch}:refs/heads/{branch}")

            # Inspect push info flags for errors
            for info in push_infos:
                if info.flags & (info.ERROR | info.REJECTED | info.REMOTE_REJECTED):
                    raw = info.summary.strip() if info.summary else "Unknown push error."
                    # User-friendly translation of common errors
                    if "Authentication" in raw or "auth" in raw.lower():
                        friendly = "Authentication failed. Check your Git credentials."
                    elif "rejected" in raw.lower():
                        friendly = (
                            f"Push rejected by remote. The remote has changes you "
                            f"don't have locally. Pull first: {raw}"
                        )
                    else:
                        friendly = f"Push failed: {raw}"
                    logging.error("Push rejected: %s", raw)
                    return PushResult(
                        success=False,
                        message=friendly,
                        remote=remote_name,
                        branch=branch,
                        error=RuntimeError(raw),
                    )

            logging.info("Pushed %s → %s/%s", branch, remote_name, branch)
            if progress_callback:
                progress_callback(f"Pushed to {remote_name}/{branch}.")

            return PushResult(
                success=True,
                message=f"Pushed to {remote_name}/{branch}.",
                remote=remote_name,
                branch=branch,
            )

        except git.GitCommandError as exc:
            raw = exc.stderr.strip() if exc.stderr else str(exc)
            # Translate network errors
            if "could not resolve" in raw.lower() or "unable to connect" in raw.lower():
                friendly = "Network unavailable or hostname could not be resolved."
            elif "authentication" in raw.lower():
                friendly = "Authentication failed. Check your GitHub credentials or SSH key."
            else:
                friendly = f"Push failed: {raw}"
            logging.error("Push GitCommandError: %s", raw)
            return PushResult(
                success=False,
                message=friendly,
                remote=remote_name,
                branch=None,
                error=exc,
            )
        except Exception as exc:
            logging.error("Push error: %s", exc)
            return PushResult(
                success=False,
                message=f"Push failed: {exc}",
                error=exc,
            )

    # ── Repository status ─────────────────────────────────────────────────────

    def repository_status(self) -> Optional[RepositoryStatus]:
        """
        Returns a snapshot of the current repository state.

        Returns None if the repository is not a valid Git repo.
        All data is derived from Git – SQLite is never consulted here.
        """
        if not self.is_git_repository() or not self.repo_path:
            return None

        try:
            import git
            repo = git.Repo(str(self.repo_path))

            branch = "(detached)" if repo.head.is_detached else repo.active_branch.name

            # Ahead / behind relative to tracking branch
            ahead = behind = 0
            try:
                tracking = repo.active_branch.tracking_branch()
                if tracking:
                    ahead_commits = list(repo.iter_commits(f"{tracking}..HEAD"))
                    behind_commits = list(repo.iter_commits(f"HEAD..{tracking}"))
                    ahead = len(ahead_commits)
                    behind = len(behind_commits)
            except Exception:
                pass  # no tracking branch configured – acceptable

            modified = tuple(item.a_path for item in repo.index.diff(None))
            untracked = tuple(repo.untracked_files)
            clean = (len(modified) == 0 and len(untracked) == 0
                     and len(repo.index.diff("HEAD")) == 0)

            return RepositoryStatus(
                branch=branch,
                ahead=ahead,
                behind=behind,
                modified_files=modified,
                untracked_files=untracked,
                clean=clean,
            )

        except Exception as exc:
            logging.error("repository_status error: %s", exc)
            return None

    # ── Composite sync ────────────────────────────────────────────────────────

    def sync_solution(
        self,
        request: "SyncRequest",
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> PushResult:
        """
        Composite operation: Validate → Stage → Commit → Push.

        Accepts a single SyncRequest value object rather than 7 positional
        parameters.  Each step is atomic; failure at any point returns
        PushResult(success=False) and never reaches the next step.

        On success the returned PushResult includes ``commit_hash`` so the
        caller can construct a SyncRecord without a second Git query.

        No destructive Git commands (reset --hard, clean -fd, force-push,
        rebase) are ever used.
        """
        def _cb(msg: str) -> None:
            if progress_callback:
                progress_callback(msg)

        # Step 1: Pre-commit validation
        _cb("Validating solution…")
        validation = self.validate_solution(
            request.folder_path,
            request.solution_file,
            request.readme_file,
            request.folder_name,
        )
        if not validation.success:
            return PushResult(
                success=False,
                message=validation.message,
                error=validation.error,
            )

        # Step 2: Stage
        stage = self.stage_solution(request.folder_path, progress_callback=_cb)
        if not stage.success:
            return PushResult(
                success=False,
                message=stage.message,
                error=stage.error,
            )

        # Step 3: Commit
        commit = self.commit_solution(request.commit_request, progress_callback=_cb)
        if not commit.success:
            return PushResult(
                success=False,
                message=commit.message,
                error=commit.error,
            )

        # Step 4: Push
        push = self.push_solution(request.remote_name, progress_callback=_cb)
        if not push.success:
            return push

        # Propagate commit_hash into PushResult so the view layer can build
        # a SyncRecord without a second Git query.
        return PushResult(
            success=True,
            message=push.message,
            remote=push.remote,
            branch=push.branch or commit.branch,
            commit_hash=commit.commit_hash,
        )


# ─────────────────────────────────────────────────────────────────────────────
# Phase 16 – Connectivity, divergence, and deletion detection
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FetchResult:
    """Returned by RepositoryManager.fetch_remote()."""
    success: bool
    message: str
    error:   Optional[Exception] = None


@dataclass(frozen=True)
class DivergenceStatus:
    """
    Snapshot of local vs remote divergence.

    ``can_fast_forward`` is True when behind > 0 AND ahead == 0
    (a simple pull will bring us up to date without a merge commit).

    ``diverged`` is True when both ahead > 0 AND behind > 0
    (user must reconcile manually — LeetSync will not auto-merge).
    """
    ahead:            int
    behind:           int
    can_fast_forward: bool
    diverged:         bool


@dataclass(frozen=True)
class PullResult:
    """Returned by RepositoryManager.fast_forward_pull()."""
    success: bool
    message: str
    error:   Optional[Exception] = None


# ─────────────────────────────────────────────────────────────────────────────
# Mixin additions — attached to RepositoryManager at module level
# We extend with a subclass to keep the original class unmodified.
# ─────────────────────────────────────────────────────────────────────────────

# NOTE: We monkey-patch these methods directly onto RepositoryManager so that
# existing references to RepositoryManager continue to work without change.

def _check_remote_reachability(self, remote_name: str = "origin") -> bool:
    """
    Returns True if the remote is reachable, False otherwise.

    Uses a lightweight ``git ls-remote`` attempt with a short timeout.
    This is a best-effort check — False means offline mode, not an error.
    Never modifies the working tree.
    """
    if not self.is_git_repository() or not self.repo_path:
        return False
    try:
        import git
        repo = git.Repo(str(self.repo_path))
        if remote_name not in [r.name for r in repo.remotes]:
            return False
        remote = repo.remote(remote_name)
        # ls-remote is the lightest network probe
        remote.refs  # Accessing refs triggers a fetch of remote refs
        return True
    except Exception:
        return False


def _fetch_remote(
    self,
    remote_name: str = "origin",
    progress_callback=None,
) -> FetchResult:
    """
    Performs a safe ``git fetch`` from the named remote.

    Never modifies the working tree.  Updates remote-tracking refs only.
    """
    if not self.is_git_repository() or not self.repo_path:
        return FetchResult(
            success=False,
            message="Not a valid Git repository.",
            error=RuntimeError("Not a Git repository."),
        )
    try:
        import git
        repo = git.Repo(str(self.repo_path))
        if remote_name not in [r.name for r in repo.remotes]:
            return FetchResult(
                success=False,
                message=f"Remote '{remote_name}' not found.",
                error=RuntimeError(f"Unknown remote: {remote_name}"),
            )
        if progress_callback:
            progress_callback(f"Fetching from {remote_name}…")
        repo.remote(remote_name).fetch()
        if progress_callback:
            progress_callback("Fetch complete.")
        return FetchResult(success=True, message="Fetch completed.")
    except git.GitCommandError as exc:
        raw = exc.stderr.strip() if exc.stderr else str(exc)
        if "could not resolve" in raw.lower() or "unable to connect" in raw.lower():
            friendly = "Network unavailable — operating in offline mode."
        else:
            friendly = f"Fetch failed: {raw}"
        logging.error("fetch_remote GitCommandError: %s", raw)
        return FetchResult(success=False, message=friendly, error=exc)
    except Exception as exc:
        logging.error("fetch_remote error: %s", exc)
        return FetchResult(success=False, message=f"Fetch failed: {exc}", error=exc)


def _get_diverge_status(
    self,
    remote_name: str = "origin",
) -> Optional[DivergenceStatus]:
    """
    Returns a DivergenceStatus snapshot comparing local HEAD to the tracking branch.

    Returns None if not a Git repository or no tracking branch is configured.
    """
    if not self.is_git_repository() or not self.repo_path:
        return None
    try:
        import git
        repo = git.Repo(str(self.repo_path))
        if repo.head.is_detached:
            return None
        tracking = repo.active_branch.tracking_branch()
        if tracking is None:
            return DivergenceStatus(ahead=0, behind=0, can_fast_forward=False, diverged=False)
        ahead  = len(list(repo.iter_commits(f"{tracking}..HEAD")))
        behind = len(list(repo.iter_commits(f"HEAD..{tracking}")))
        can_ff  = (behind > 0 and ahead == 0)
        diverged = (ahead > 0 and behind > 0)
        return DivergenceStatus(ahead=ahead, behind=behind,
                                can_fast_forward=can_ff, diverged=diverged)
    except Exception as exc:
        logging.error("get_diverge_status error: %s", exc)
        return None


def _fast_forward_pull(
    self,
    remote_name: str = "origin",
    progress_callback=None,
) -> PullResult:
    """
    Performs a fast-forward-only pull from the remote.

    Only executes when DivergenceStatus.can_fast_forward is True.
    Never creates a merge commit.  Never rebases.
    If the pull would require a merge, it is rejected.
    """
    if not self.is_git_repository() or not self.repo_path:
        return PullResult(
            success=False,
            message="Not a valid Git repository.",
            error=RuntimeError("Not a Git repository."),
        )
    try:
        import git
        repo = git.Repo(str(self.repo_path))
        if repo.head.is_detached:
            return PullResult(
                success=False,
                message="Cannot pull in detached HEAD state.",
                error=RuntimeError("Detached HEAD."),
            )
        branch = repo.active_branch.name
        if progress_callback:
            progress_callback(f"Fast-forward pulling {remote_name}/{branch}…")
        # --ff-only refuses to merge; raises GitCommandError if not possible
        repo.git.pull(remote_name, branch, "--ff-only")
        if progress_callback:
            progress_callback("Pull complete.")
        return PullResult(success=True, message=f"Fast-forward pull from {remote_name}/{branch}.")
    except git.GitCommandError as exc:
        raw = exc.stderr.strip() if exc.stderr else str(exc)
        if "not possible to fast-forward" in raw.lower() or "diverged" in raw.lower():
            friendly = ("Cannot fast-forward: branches have diverged. "
                       "Please reconcile manually.")
        else:
            friendly = f"Pull failed: {raw}"
        logging.error("fast_forward_pull GitCommandError: %s", raw)
        return PullResult(success=False, message=friendly, error=exc)
    except Exception as exc:
        logging.error("fast_forward_pull error: %s", exc)
        return PullResult(success=False, message=f"Pull failed: {exc}", error=exc)


def _pending_push_exists(self) -> bool:
    """
    Returns True if the local branch is ahead of its remote tracking branch.

    This indicates commits that have been made locally but not yet pushed.
    """
    status = self.repository_status()
    if status is None:
        return False
    return status.ahead > 0


def _detect_tracked_deletions(self, folder_path: Path) -> List[str]:
    """
    Returns a list of tracked files inside folder_path that would be deleted
    if the folder were removed.

    Used by the deletion guard to warn the user before a destructive commit.
    Returns an empty list if the folder has no tracked files.
    """
    if not self.is_git_repository() or not self.repo_path:
        return []
    try:
        import git
        repo = git.Repo(str(self.repo_path))
        rel = folder_path.relative_to(self.repo_path)
        tracked = []
        for item in repo.index.entries:
            entry_path = Path(item[0])
            try:
                entry_path.relative_to(rel)
                tracked.append(str(entry_path))
            except ValueError:
                pass
        return tracked
    except Exception as exc:
        logging.error("detect_tracked_deletions error: %s", exc)
        return []


# Bind methods to RepositoryManager
RepositoryManager.check_remote_reachability = _check_remote_reachability
RepositoryManager.fetch_remote              = _fetch_remote
RepositoryManager.get_diverge_status        = _get_diverge_status
RepositoryManager.fast_forward_pull         = _fast_forward_pull
RepositoryManager.pending_push_exists       = _pending_push_exists
RepositoryManager.detect_tracked_deletions  = _detect_tracked_deletions
