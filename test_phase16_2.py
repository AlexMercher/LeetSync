"""
test_phase16_2.py
─────────────────────────────────────────────────────────────────────────────
Phase 16.2 Test Suite: Architectural Corrections & Critical Bug Fixes

Objectives Covered
──────────────────
  1. Workspace Ownership & Path Structure
  2. Clone Destination Layout Verification (repo_path == working_tree)
  3. Lifecycle State Machine (not_configured → initializing → healthy)
  4. Initialization Persistence Across App Restarts
  5. Atomic Bootstrapping (.leetsync.json + state + root README + solution in Commit #1)
  6. Foreign Repository Protection (Never auto-delete foreign repos)
  7. Corrupted Repository Handling
  8. Detailed Clone Stage & Error Reporting
  9. Rollback File Handle Safety & WinError 32 Prevention
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.domain import ProblemStateEntry, RepositoryState
from core.health_manager import HealthManager, HealthReport
from core.metadata_manager import ProblemMetadata
from core.readme_manager import ReadmeManager
from core.repo_readme_manager import RepoReadmeManager
from core.repository_manager import (
    CommitRequest,
    ProvisionResult,
    RepositoryManager,
    SyncRequest,
)
from core.solution_manager import ProblemInfo, SolutionManager
from core.state_manager import StateManager


class TestPhase16_2(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.workspace_root = Path(self.tmp_dir)

        # Create workspace structure
        (self.workspace_root / "config").mkdir(parents=True, exist_ok=True)
        (self.workspace_root / "database").mkdir(parents=True, exist_ok=True)
        (self.workspace_root / "logs").mkdir(parents=True, exist_ok=True)
        self.repo_dir = self.workspace_root / "repository"

        self.sm = MagicMock()
        self.sm.get_all.return_value = {}

        self.wm = MagicMock()
        self.wm.is_valid.return_value = True
        self.wm.get_workspace_root.return_value = self.workspace_root
        self.wm.get_repository_path.return_value = self.repo_dir
        self.wm.get_safe_path.side_effect = lambda sub_path: self.workspace_root / sub_path

        self.repository_manager = RepositoryManager(self.wm, self.sm)
        self.state_manager = StateManager(self.wm)
        self.health_manager = HealthManager(self.repository_manager, self.state_manager)
        self.repo_readme_manager = RepoReadmeManager()
        self.solution_manager = SolutionManager(self.wm)
        self.readme_manager = ReadmeManager()

    def _init_git_repo(self, path: Path):
        """Helper to create a local git repo at path."""
        import git
        path.mkdir(parents=True, exist_ok=True)
        repo = git.Repo.init(str(path))
        repo.close()
        return path

    # ─────────────────────────────────────────────────────────────────────────
    # 1. Workspace Ownership & Path Structure
    # ─────────────────────────────────────────────────────────────────────────

    def test_01_workspace_ownership_and_path_structure(self):
        """Verify repository path is strictly <workspace>/repository."""
        repo_path = self.repository_manager.repo_path
        self.assertEqual(repo_path, self.workspace_root / "repository")

    def test_02_clone_destination_layout_verification(self):
        """Verify repository root and working tree match <workspace>/repository."""
        self._init_git_repo(self.repo_dir)
        import git
        repo = git.Repo(str(self.repo_dir))
        self.assertEqual(Path(repo.working_tree_dir).resolve(), self.repo_dir.resolve())
        self.assertTrue((self.repo_dir / ".git").exists())
        self.assertFalse((self.repo_dir / "repository").exists())
        repo.close()

    # ─────────────────────────────────────────────────────────────────────────
    # 2. Lifecycle State Machine
    # ─────────────────────────────────────────────────────────────────────────

    def test_03_unconfigured_mode(self):
        """Missing repository directory reports mode 'not_configured'."""
        report = self.health_manager.check_repository_health()
        self.assertEqual(report.mode, "not_configured")
        self.assertFalse(report.can_create_solution)

    def test_04_initializing_mode_empty_repo(self):
        """Repository with ONLY .git reports mode 'initializing' and permits solution creation."""
        self._init_git_repo(self.repo_dir)
        report = self.health_manager.check_repository_health()
        self.assertEqual(report.mode, "initializing")
        self.assertTrue(report.healthy)
        self.assertTrue(report.can_create_solution)

    def test_05_initializing_mode_persists_across_restart(self):
        """Simulate app restart: new HealthManager instance on empty repo STILL reports 'initializing'."""
        self._init_git_repo(self.repo_dir)

        # First instance
        report1 = self.health_manager.check_repository_health()
        self.assertEqual(report1.mode, "initializing")

        # Simulate app restart: re-instantiate managers
        new_repository_manager = RepositoryManager(self.wm, self.sm)
        new_state_manager = StateManager(self.wm)
        new_health_manager = HealthManager(new_repository_manager, new_state_manager)

        report2 = new_health_manager.check_repository_health()
        self.assertEqual(report2.mode, "initializing")
        self.assertTrue(report2.can_create_solution)

    def test_06_healthy_mode_with_valid_markers(self):
        """Repository with valid markers reports mode 'online'."""
        self._init_git_repo(self.repo_dir)
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')
        state = self.state_manager.empty_state()
        self.state_manager.save_state(state)

        report = self.health_manager.check_repository_health()
        self.assertEqual(report.mode, "online")
        self.assertTrue(report.healthy)
        self.assertTrue(report.can_create_solution)

    # ─────────────────────────────────────────────────────────────────────────
    # 3. Foreign & Corrupted Repository Protection
    # ─────────────────────────────────────────────────────────────────────────

    def test_07_foreign_repository_reports_protected(self):
        """Repository containing foreign files outside .git without markers reports 'protected'."""
        self._init_git_repo(self.repo_dir)
        (self.repo_dir / "src").mkdir()
        (self.repo_dir / "random.txt").write_text("hello")

        report = self.health_manager.check_repository_health()
        self.assertEqual(report.mode, "protected")
        self.assertFalse(report.healthy)
        self.assertFalse(report.can_create_solution)

    def test_08_provision_refuses_to_overwrite_foreign_repository(self):
        """Provisioning must NEVER automatically delete a foreign repository."""
        self._init_git_repo(self.repo_dir)
        foreign_file = self.repo_dir / "my_secret_file.txt"
        foreign_file.write_text("do not delete")

        with patch.object(self.repository_manager, "validate_remote_url", return_value=True):
            result = self.repository_manager.provision_repository(
                "https://github.com/example/repo.git", "main", None
            )
        self.assertFalse(result.success)
        self.assertIn("foreign repository", result.message.lower())
        self.assertTrue(foreign_file.exists())  # Foreign file preserved!

    def test_09_corrupted_state_file_reports_protected(self):
        """State file with invalid JSON triggers Protected mode."""
        self._init_git_repo(self.repo_dir)
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')
        (self.repo_dir / ".leetsync-state.json").write_text('{ INVALID JSON')

        report = self.health_manager.check_repository_health()
        self.assertEqual(report.mode, "protected")
        self.assertFalse(report.can_create_solution)

    # ─────────────────────────────────────────────────────────────────────────
    # 4. Atomic Bootstrapping
    # ─────────────────────────────────────────────────────────────────────────

    def test_10_atomic_bootstrapping_in_first_commit(self):
        """
        Verify that first solution creation in Initializing mode generates:
          .leetsync.json + .leetsync-state.json + root README.md + solution files
        and stages all of them into a SINGLE commit.
        """
        self._init_git_repo(self.repo_dir)

        # 1. Create problem info & files
        info = ProblemInfo(1, "two-sum", "Two Sum", "python", "Easy")
        creation = self.solution_manager.create_solution(info)
        self.assertTrue(creation.success)

        # Write solution code & problem README
        self.solution_manager.write_solution_file(info, "def two_sum(): pass")
        meta = ProblemMetadata(1, "two-sum", "Two Sum", "Easy", "https://leetcode.com/problems/two-sum")
        readme_doc = self.readme_manager.generate(meta, info)
        self.solution_manager.write_readme(info, readme_doc.document)

        # 2. Bootstrap markers
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')
        init_state = self.state_manager.apply_sync_case_a(
            ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("python",), "0001-two-sum", "2026-08-03T00:00:00Z", ""),
            self.state_manager.empty_state()
        )
        self.state_manager.save_state(init_state)
        root_readme = self.repo_readme_manager.generate(init_state)
        self.repo_readme_manager.write(self.repo_dir / "README.md", root_readme)

        # 3. Stage & Commit
        stage_res = self.repository_manager.stage_solution(creation.folder_path)
        self.assertTrue(stage_res.success)

        commit_req = CommitRequest("LeetCode 1: Two Sum")
        commit_res = self.repository_manager.commit_solution(commit_req)
        self.assertTrue(commit_res.success)

        # 4. Inspect commit contents
        import git
        repo = git.Repo(str(self.repo_dir))
        commit = repo.head.commit
        files_in_commit = list(commit.stats.files.keys())

        self.assertIn(".leetsync.json", files_in_commit)
        self.assertIn(".leetsync-state.json", files_in_commit)
        self.assertIn("README.md", files_in_commit)
        self.assertTrue(any("0001-two-sum" in f for f in files_in_commit))
        repo.close()

    # ─────────────────────────────────────────────────────────────────────────
    # 5. State Accumulation & Cache Rebuild Verification
    # ─────────────────────────────────────────────────────────────────────────

    def test_12_multiple_sequential_syncs_accumulate_state(self):
        """
        Verify that sequential syncs accumulate problems in .leetsync-state.json
        and never overwrite existing problems.
        """
        self._init_git_repo(self.repo_dir)

        # 1. First sync: Problem #1 (Two Sum)
        state1 = self.state_manager.load_state() or self.state_manager.empty_state()
        entry1 = ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("python",), "0001-two-sum", "2026-08-03T01:00:00Z", "note 1")
        state1 = self.state_manager.apply_sync_case_a(entry1, state1)
        self.state_manager.save_state(state1)

        # 2. Second sync: Problem #2 (Add Two Numbers)
        state2 = self.state_manager.load_state()  # MUST load existing state from disk!
        self.assertIsNotNone(state2)
        self.assertEqual(len(state2.problems), 1)

        entry2 = ProblemStateEntry(2, "add-two-numbers", "Add Two Numbers", "Medium", ("python",), "0002-add-two-numbers", "2026-08-03T02:00:00Z", "note 2")
        state2 = self.state_manager.apply_sync_case_a(entry2, state2)
        self.state_manager.save_state(state2)

        # 3. Third sync: Problem #3 (Longest Substring)
        state3 = self.state_manager.load_state()  # MUST load existing state from disk!
        self.assertIsNotNone(state3)
        self.assertEqual(len(state3.problems), 2)

        entry3 = ProblemStateEntry(3, "longest-substring", "Longest Substring", "Medium", ("cpp",), "0003-longest-substring", "2026-08-03T03:00:00Z", "")
        state3 = self.state_manager.apply_sync_case_a(entry3, state3)
        self.state_manager.save_state(state3)

        # 4. Reload final state from disk and verify all 3 problems exist!
        final_state = self.state_manager.load_state()
        self.assertIsNotNone(final_state)
        self.assertEqual(len(final_state.problems), 3)
        self.assertEqual(final_state.total_solved, 3)
        self.assertEqual(final_state.easy_count, 1)
        self.assertEqual(final_state.medium_count, 2)
        problem_numbers = [p.problem_number for p in final_state.problems]
        self.assertEqual(problem_numbers, [1, 2, 3])

    def test_13_rebuild_sqlite_cache_from_state(self):
        """Verify that rebuild_cache_from_state accurately populates SQLite from RepositoryState."""
        self._init_git_repo(self.repo_dir)

        # Create a state with 2 problems
        entry1 = ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("python",), "0001-two-sum", "2026-08-03T01:00:00Z", "")
        entry2 = ProblemStateEntry(2, "add-two-numbers", "Add Two Numbers", "Medium", ("cpp",), "0002-add-two-numbers", "2026-08-03T02:00:00Z", "")
        state = self.state_manager.apply_sync_case_a(entry1, self.state_manager.empty_state())
        state = self.state_manager.apply_sync_case_a(entry2, state)
        self.state_manager.save_state(state)

        # Rebuild SQLite cache
        db_path = self.workspace_root / "database" / "leetsync.db"
        self.wm.get_database_path.return_value = db_path
        from core.database_manager import DatabaseManager
        db_mgr = DatabaseManager(self.wm)

        res = db_mgr.rebuild_cache_from_state(state)
        self.assertTrue(res.success)

        # Query snapshot & history to verify cache was populated
        snap = db_mgr.statistics_snapshot()
        self.assertEqual(snap.total_submissions, 2)
        self.assertEqual(snap.easy, 1)
        self.assertEqual(snap.medium, 1)

        history = db_mgr.recent_history()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0].problem_number, 2)  # Most recent first

    # ─────────────────────────────────────────────────────────────────────────
    # 6. Rollback Handle Safety
    # ─────────────────────────────────────────────────────────────────────────

    def test_11_rollback_partial_clone_cleanly_handles_locks(self):
        """Verify rollback_partial_clone clears directory without WinError 32."""
        self._init_git_repo(self.repo_dir)
        (self.repo_dir / "temp.txt").write_text("data")

        success = self.repository_manager.rollback_partial_clone()
        self.assertTrue(success)


if __name__ == "__main__":
    unittest.main(verbosity=2)
