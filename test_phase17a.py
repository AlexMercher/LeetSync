"""
test_phase17a.py
─────────────────────────────────────────────────────────────────────────────
Phase 17A – Critical Transaction Boundary Verification Tests

Verifies:
  1. Multi-session sync accumulation (#1406 -> #3014 -> #1 across app restarts).
  2. Git cleanliness invariant: `git status --porcelain` is empty ("") after every sync.
  3. Identical state & views before and after application restart.
  4. Initialization atomic single-commit (all markers + solution in Commit #1).
"""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import git
from PySide6.QtWidgets import QApplication
import sys

app = QApplication.instance() or QApplication(sys.argv)

from core.database_manager import DatabaseManager
from core.metadata_manager import ProblemMetadata
from core.solution_manager import ProblemInfo, SolutionManager
from core.repository_manager import CommitRequest, RepositoryManager
from core.health_manager import HealthManager
from core.metadata_manager import MetadataManager
from core.readme_manager import ReadmeManager
from core.repo_readme_manager import RepoReadmeManager
from core.repository_manager import RepositoryManager
from core.solution_manager import SolutionManager
from core.state_manager import StateManager
from views.new_solution_view import NewSolutionView


class TestPhase17A(unittest.TestCase):

    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="phase17a_test_"))
        self.workspace_root = self.test_dir / "workspace"
        self.repo_dir = self.workspace_root / "repository"
        self.db_dir = self.workspace_root / "database"

        self.repo_dir.mkdir(parents=True, exist_ok=True)
        self.db_dir.mkdir(parents=True, exist_ok=True)

        # Mock WorkspaceManager
        self.wm = MagicMock()
        self.wm.get_workspace_path.return_value = self.workspace_root
        self.wm.get_repository_path.return_value = self.repo_dir
        self.wm.get_database_path.return_value = self.db_dir / "leetsync.db"
        self.wm.get_safe_path.side_effect = lambda *args: (self.workspace_root / Path(*args)).resolve()
        self.wm.resolve_path.side_effect = lambda *args: (self.workspace_root / Path(*args)).resolve()
        self.wm.is_valid.return_value = True

        # Mock SettingsManager
        self.sm_cfg = MagicMock()
        self.sm_cfg.get.return_value = str(self.workspace_root)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def _init_git_repo(self, path: Path) -> git.Repo:
        """Initializes a bare-minimum Git repository with user config."""
        repo = git.Repo.init(str(path))
        with repo.config_writer() as cw:
            cw.set_value("user", "name", "LeetSync Tester")
            cw.set_value("user", "email", "tester@leetsync.local")
        return repo

    def _create_app_session(self):
        """Simulates launching a new application session with fresh managers."""
        repo_mgr = RepositoryManager(self.wm, self.sm_cfg)
        state_mgr = StateManager(self.wm)
        health_mgr = HealthManager(repo_mgr, state_mgr)
        db_mgr = DatabaseManager(self.wm)
        sol_mgr = SolutionManager(self.wm)
        meta_mgr = MetadataManager()
        readme_mgr = ReadmeManager()
        repo_readme_mgr = RepoReadmeManager()

        # Startup cache rebuild if healthy
        health = health_mgr.check_repository_health()
        if health.healthy or health.mode in ("online", "offline"):
            st = state_mgr.load_state()
            if st:
                db_mgr.rebuild_cache_from_state(st)

        return {
            "repo_mgr": repo_mgr,
            "state_mgr": state_mgr,
            "health_mgr": health_mgr,
            "db_mgr": db_mgr,
            "sol_mgr": sol_mgr,
            "meta_mgr": meta_mgr,
            "readme_mgr": readme_mgr,
            "repo_readme_mgr": repo_readme_mgr,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Test 1 & Acceptance Criteria: 3 Problems Sync Across 3 Sessions
    # ─────────────────────────────────────────────────────────────────────────

    def test_01_sync_three_problems_across_sessions(self):
        """
        Simulates:
          Session 1: Sync #1406 -> Close App
          Session 2: Sync #3014 -> Close App
          Session 3: Sync #1    -> Close App
          Session 4: Launch App & Verify Final State
        """
        # Initialize Git repository (empty repo initializing mode)
        repo = self._init_git_repo(self.repo_dir)

        # ── Session 1: Sync #1406 (Stone Game III) ───────────────────────
        sess1 = self._create_app_session()
        meta1 = ProblemMetadata(1406, "stone-game-iii", "Stone Game III", "Hard", "https://leetcode.com/problems/stone-game-iii")
        info1 = ProblemInfo(1406, "stone-game-iii", "Stone Game III", "python", "Hard")

        # 0. Bootstrap identity file
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')

        # 1. Create solution
        c1 = sess1["sol_mgr"].create_solution(info1)
        sess1["sol_mgr"].write_solution_file(info1, "def stoneGameIII(): pass")
        doc1 = sess1["readme_mgr"].generate(meta1, info1, None)
        sess1["sol_mgr"].write_readme(info1, doc1.document)

        # 2. Finalize state & root README BEFORE staging (Phase 17A core fix)
        view1 = NewSolutionView(
            sess1["sol_mgr"], sess1["meta_mgr"], sess1["readme_mgr"],
            MagicMock(), sess1["repo_mgr"], sess1["db_mgr"],
            sess1["state_mgr"], sess1["health_mgr"], sess1["repo_readme_mgr"]
        )
        st1 = view1._finalize_state_and_readme(info1, None)
        sess1["db_mgr"].rebuild_cache_from_state(st1)

        # 3. Stage & Commit & Push
        stage_res1 = sess1["repo_mgr"].stage_solution(c1.folder_path)
        self.assertTrue(stage_res1.success)
        commit_res1 = sess1["repo_mgr"].commit_solution(CommitRequest("LeetCode 1406: Stone Game III"))
        self.assertTrue(commit_res1.success)

        # 4. Verify post-push cleanliness
        status1 = repo.git.status("--porcelain")
        self.assertEqual(status1, "", "git status --porcelain must be empty after sync #1406")

        # ── Session 2: Sync #3014 (Minimum Number of Pushes...) ──────────
        sess2 = self._create_app_session()
        meta2 = ProblemMetadata(3014, "minimum-number-of-pushes-to-type-word-i", "Minimum Number of Pushes to Type Word I", "Easy", "https://leetcode.com/problems/minimum-number-of-pushes-to-type-word-i")
        info2 = ProblemInfo(3014, "minimum-number-of-pushes-to-type-word-i", "Minimum Number of Pushes to Type Word I", "python", "Easy")

        c2 = sess2["sol_mgr"].create_solution(info2)
        sess2["sol_mgr"].write_solution_file(info2, "def minimumPushes(): pass")
        doc2 = sess2["readme_mgr"].generate(meta2, info2, None)
        sess2["sol_mgr"].write_readme(info2, doc2.document)

        view2 = NewSolutionView(
            sess2["sol_mgr"], sess2["meta_mgr"], sess2["readme_mgr"],
            MagicMock(), sess2["repo_mgr"], sess2["db_mgr"],
            sess2["state_mgr"], sess2["health_mgr"], sess2["repo_readme_mgr"]
        )
        st2 = view2._finalize_state_and_readme(info2, None)
        sess2["db_mgr"].rebuild_cache_from_state(st2)

        stage_res2 = sess2["repo_mgr"].stage_solution(c2.folder_path)
        self.assertTrue(stage_res2.success)
        commit_res2 = sess2["repo_mgr"].commit_solution(CommitRequest("LeetCode 3014: Minimum Number of Pushes"))
        self.assertTrue(commit_res2.success)

        status2 = repo.git.status("--porcelain")
        self.assertEqual(status2, "", "git status --porcelain must be empty after sync #3014")

        # ── Session 3: Sync #1 (Two Sum) ─────────────────────────────────
        sess3 = self._create_app_session()
        meta3 = ProblemMetadata(1, "two-sum", "Two Sum", "Easy", "https://leetcode.com/problems/two-sum")
        info3 = ProblemInfo(1, "two-sum", "Two Sum", "python", "Easy")

        c3 = sess3["sol_mgr"].create_solution(info3)
        sess3["sol_mgr"].write_solution_file(info3, "def twoSum(): pass")
        doc3 = sess3["readme_mgr"].generate(meta3, info3, None)
        sess3["sol_mgr"].write_readme(info3, doc3.document)

        view3 = NewSolutionView(
            sess3["sol_mgr"], sess3["meta_mgr"], sess3["readme_mgr"],
            MagicMock(), sess3["repo_mgr"], sess3["db_mgr"],
            sess3["state_mgr"], sess3["health_mgr"], sess3["repo_readme_mgr"]
        )
        st3 = view3._finalize_state_and_readme(info3, None)
        sess3["db_mgr"].rebuild_cache_from_state(st3)

        stage_res3 = sess3["repo_mgr"].stage_solution(c3.folder_path)
        self.assertTrue(stage_res3.success)
        commit_res3 = sess3["repo_mgr"].commit_solution(CommitRequest("LeetCode 1: Two Sum"))
        self.assertTrue(commit_res3.success)

        status3 = repo.git.status("--porcelain")
        self.assertEqual(status3, "", "git status --porcelain must be empty after sync #1")

        # ── Session 4: Final Verification ─────────────────────────────────
        sess4 = self._create_app_session()

        # 1. Git commit count
        commits = list(repo.iter_commits())
        self.assertEqual(len(commits), 3, "Git history must contain exactly 3 commits")

        # 2. .leetsync-state.json contains all 3 problems
        final_state = sess4["state_mgr"].load_state()
        self.assertIsNotNone(final_state)
        self.assertEqual(len(final_state.problems), 3, "State file must contain all 3 problems")
        self.assertEqual(final_state.total_solved, 3)

        prob_numbers = [p.problem_number for p in final_state.problems]
        self.assertEqual(prob_numbers, [1, 1406, 3014], "Problems must be sorted by number")

        # 3. Root README shows 3 solved
        root_readme_text = (self.repo_dir / "README.md").read_text(encoding="utf-8")
        self.assertIn("3", root_readme_text)

        # 4. SQLite cache rebuilt from state
        snap = sess4["db_mgr"].statistics_snapshot()
        self.assertEqual(snap.total_submissions, 3, "SQLite cache must show 3 solved")

        repo.close()

    # ─────────────────────────────────────────────────────────────────────────
    # Test 2: Repository Cleanliness Invariant (git status --porcelain == "")
    # ─────────────────────────────────────────────────────────────────────────

    def test_02_post_sync_repository_cleanliness_invariant(self):
        """
        Verify that immediately after every successful sync, git status --porcelain
        returns empty string (zero uncommitted files on disk).
        """
        repo = self._init_git_repo(self.repo_dir)
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')

        sess = self._create_app_session()
        meta = ProblemMetadata(1, "two-sum", "Two Sum", "Easy", "https://leetcode.com/problems/two-sum")
        info = ProblemInfo(1, "two-sum", "Two Sum", "python", "Easy")

        c = sess["sol_mgr"].create_solution(info)
        sess["sol_mgr"].write_solution_file(info, "def two_sum(): pass")
        doc = sess["readme_mgr"].generate(meta, info, None)
        sess["sol_mgr"].write_readme(info, doc.document)

        view = NewSolutionView(
            sess["sol_mgr"], sess["meta_mgr"], sess["readme_mgr"],
            MagicMock(), sess["repo_mgr"], sess["db_mgr"],
            sess["state_mgr"], sess["health_mgr"], sess["repo_readme_mgr"]
        )
        st = view._finalize_state_and_readme(info, None)
        sess["db_mgr"].rebuild_cache_from_state(st)

        stage_res = sess["repo_mgr"].stage_solution(c.folder_path)
        self.assertTrue(stage_res.success)

        commit_res = sess["repo_mgr"].commit_solution(CommitRequest("LeetCode 1: Two Sum"))
        self.assertTrue(commit_res.success)

        # STRICT CLEANLINESS INVARIANT: git status --porcelain MUST BE EMPTY!
        porcelain = repo.git.status("--porcelain")
        self.assertEqual(porcelain, "", "git status --porcelain must be completely empty post-sync")
        repo.close()

    # ─────────────────────────────────────────────────────────────────────────
    # Test 3: Application Restart Preserves Identical State
    # ─────────────────────────────────────────────────────────────────────────

    def test_03_restart_preserves_identical_state(self):
        """
        Verify that reloading state and rebuilding SQLite cache after app restart
        produces identical results before and after restart.
        """
        repo = self._init_git_repo(self.repo_dir)
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')

        # Session 1: Sync Problem #1
        sess1 = self._create_app_session()
        meta1 = ProblemMetadata(1, "two-sum", "Two Sum", "Easy", "https://leetcode.com/problems/two-sum")
        info1 = ProblemInfo(1, "two-sum", "Two Sum", "python", "Easy")

        c1 = sess1["sol_mgr"].create_solution(info1)
        sess1["sol_mgr"].write_solution_file(info1, "def two_sum(): pass")
        doc1 = sess1["readme_mgr"].generate(meta1, info1, None)
        sess1["sol_mgr"].write_readme(info1, doc1.document)

        view1 = NewSolutionView(
            sess1["sol_mgr"], sess1["meta_mgr"], sess1["readme_mgr"],
            MagicMock(), sess1["repo_mgr"], sess1["db_mgr"],
            sess1["state_mgr"], sess1["health_mgr"], sess1["repo_readme_mgr"]
        )
        st1 = view1._finalize_state_and_readme(info1, None)
        sess1["db_mgr"].rebuild_cache_from_state(st1)

        sess1["repo_mgr"].stage_solution(c1.folder_path)
        sess1["repo_mgr"].commit_solution(CommitRequest("LeetCode 1: Two Sum"))

        # Snapshot before restart
        state_before = sess1["state_mgr"].load_state()
        snap_before = sess1["db_mgr"].statistics_snapshot()

        # Session 2: Restart Application
        sess2 = self._create_app_session()
        state_after = sess2["state_mgr"].load_state()
        snap_after = sess2["db_mgr"].statistics_snapshot()

        self.assertEqual(state_before, state_after, "RepositoryState must be identical before & after restart")
        self.assertEqual(snap_before.total_submissions, snap_after.total_submissions)
        self.assertEqual(snap_before.easy, snap_after.easy)
        repo.close()

    # ─────────────────────────────────────────────────────────────────────────
    # Test 4: Initialization Single Atomic Commit
    # ─────────────────────────────────────────────────────────────────────────

    def test_04_initialization_single_commit(self):
        """
        Verify that in Initializing mode, the very first commit contains:
          - .leetsync.json
          - .leetsync-state.json
          - Root README.md
          - First solution files
        No second commit is required.
        """
        repo = self._init_git_repo(self.repo_dir)

        sess = self._create_app_session()
        meta = ProblemMetadata(1, "two-sum", "Two Sum", "Easy", "https://leetcode.com/problems/two-sum")
        info = ProblemInfo(1, "two-sum", "Two Sum", "python", "Easy")

        # Bootstrap marker
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}')

        c = sess["sol_mgr"].create_solution(info)
        sess["sol_mgr"].write_solution_file(info, "def two_sum(): pass")
        doc = sess["readme_mgr"].generate(meta, info, None)
        sess["sol_mgr"].write_readme(info, doc.document)

        view = NewSolutionView(
            sess["sol_mgr"], sess["meta_mgr"], sess["readme_mgr"],
            MagicMock(), sess["repo_mgr"], sess["db_mgr"],
            sess["state_mgr"], sess["health_mgr"], sess["repo_readme_mgr"]
        )
        view._finalize_state_and_readme(info, None)

        stage_res = sess["repo_mgr"].stage_solution(c.folder_path)
        self.assertTrue(stage_res.success)

        commit_res = sess["repo_mgr"].commit_solution(CommitRequest("LeetCode 1: Two Sum"))
        self.assertTrue(commit_res.success)

        # Check commit contents
        commit = repo.head.commit
        files = list(commit.stats.files.keys())

        self.assertIn(".leetsync.json", files)
        self.assertIn(".leetsync-state.json", files)
        self.assertIn("README.md", files)
        self.assertTrue(any("0001-two-sum" in f for f in files))

        # Check working tree cleanliness
        self.assertEqual(repo.git.status("--porcelain"), "")
        repo.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
