"""
test_phase17b.py
─────────────────────────────────────────────────────────────────────────────
Phase 17B Automated Verification Test Suite.

Verifies:
  1. Multi-language Addition (Case C) — C++ then Python in same folder.
  2. Same-language Overwrite (Case B) — Python then Python.
  3. Sibling Language Preservation — Overwriting C++ leaves Python untouched.
  3B. Replace Explanation Only — Updating explanation leaves source code & notes untouched.
  4. Metadata-Only Silent Recovery Guard — Missing user solution file triggers protected mode.
  5. Workspace A -> B -> A Context Switch — State & SQLite return to exact previous values.
  6. Explanation (Markdown) vs. Notes README Mapping — Distinct ## Explanation and ## My Notes sections.
  7. Post-Sync Working Tree Cleanliness — git status --porcelain is empty.
  8. Application Restart Persistence — Restarting application maintains exact state.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.domain import ProblemStateEntry, RepositoryState
from core.solution_manager import ProblemInfo, SolutionManager, SolutionNotes
from core.metadata_manager import ProblemMetadata, MetadataManager, MetadataResult
from core.readme_manager import ReadmeManager
from core.repo_readme_manager import RepoReadmeManager
from core.repository_manager import RepositoryManager
from core.settings_manager import SettingsManager
from core.state_manager import StateManager
from core.workspace_manager import WorkspaceManager
from core.database_manager import DatabaseManager
from core.health_manager import HealthManager


class TestPhase17B(unittest.TestCase):
    def setUp(self) -> None:
        self.test_dir = Path(tempfile.mkdtemp(prefix="leetsync_phase17b_"))
        self.ws_dir = self.test_dir / "workspace"
        self.repo_dir = self.ws_dir / "repository"

        self.settings_manager = SettingsManager()
        self.settings_manager.set("workspace", "root", str(self.ws_dir))
        self.settings_manager.set("workspace", "repository_path", str(self.repo_dir))
        self.settings_manager.save_settings()

        self.workspace_manager = WorkspaceManager(self.settings_manager)
        self.database_manager = DatabaseManager(self.workspace_manager)
        self.repository_manager = RepositoryManager(self.workspace_manager, self.settings_manager)
        self.solution_manager = SolutionManager(self.workspace_manager)
        self.state_manager = StateManager(self.workspace_manager)
        self.health_manager = HealthManager(self.repository_manager, self.state_manager)
        self.metadata_manager = MetadataManager()
        self.readme_manager = ReadmeManager()
        self.repo_readme_manager = RepoReadmeManager()

        # Initialize git repo in repo_dir
        os.system(f'git init "{self.repo_dir}"')
        os.system(f'git -C "{self.repo_dir}" config user.name "Test User"')
        os.system(f'git -C "{self.repo_dir}" config user.email "test@example.com"')
        (self.repo_dir / ".leetsync.json").write_text('{"version": 1}', encoding="utf-8")
        empty_state = self.state_manager.empty_state()
        self.state_manager.save_state(empty_state)
        (self.repo_dir / "README.md").write_text("# LeetCode Solutions", encoding="utf-8")
        os.system(f'git -C "{self.repo_dir}" add .')
        os.system(f'git -C "{self.repo_dir}" commit -m "Initial commit"')

    def tearDown(self) -> None:
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_1_case_c_multi_language_addition(self) -> None:
        """Test Case C: Syncing C++ then Python into same folder creates both files and updates languages."""
        meta = ProblemMetadata(problem_number=1, problem_title="Two Sum", problem_slug="two-sum", difficulty="Easy", url="https://leetcode.com/problems/two-sum/")
        info_cpp = ProblemInfo(problem_number=1, problem_slug="two-sum", problem_title="Two Sum", language="cpp", difficulty="Easy")
        
        # 1. Sync C++
        self.solution_manager.create_solution(info_cpp)
        self.solution_manager.write_solution_file(info_cpp, "int main() {}")
        doc_cpp = self.readme_manager.generate(meta, info_cpp).document
        self.solution_manager.write_readme(info_cpp, doc_cpp)
        
        state1 = self.state_manager.apply_sync_case_a(
            ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("cpp",), "0001-two-sum", "2026-08-03T00:00:00Z"),
            self.state_manager.load_state() or self.state_manager.empty_state()
        )
        self.state_manager.save_state(state1)

        # 2. Sync Python (Case C)
        info_py = ProblemInfo(problem_number=1, problem_slug="two-sum", problem_title="Two Sum", language="python", difficulty="Easy")
        sync_case = self.state_manager.detect_sync_case(1, "python", self.state_manager.load_state())
        self.assertEqual(sync_case, "C")

        self.solution_manager.create_solution(info_py)
        self.solution_manager.write_solution_file(info_py, "def two_sum(): pass")
        doc_py = self.readme_manager.generate(meta, info_py).document
        self.solution_manager.write_readme(info_py, doc_py)

        state2 = self.state_manager.apply_sync_case_c(1, "python", self.state_manager.load_state())
        self.state_manager.save_state(state2)

        # Verify filesystem & state
        folder = self.repo_dir / "0001-two-sum"
        self.assertTrue((folder / "solution.cpp").exists())
        self.assertTrue((folder / "solution.py").exists())
        
        final_state = self.state_manager.load_state()
        self.assertEqual(final_state.total_solved, 1)
        self.assertEqual(final_state.problems[0].languages, ("cpp", "python"))

    def test_1b_case_c_architectural_regression(self) -> None:
        """
        Architectural Regression Test for Case C:
        Problem #3014 exists in C++, folder exists on disk, state exists.
        Create Java solution:
          - create_solution() succeeds
          - no overwrite dialog required (Case C detected)
          - solution.java created
          - solution.cpp preserved
          - README & root README updated
          - .leetsync-state.json updated with ("cpp", "java")
          - total_solved remains unchanged (1)
          - git status clean after push
        """
        meta = ProblemMetadata(
            problem_number=3014,
            problem_title="Minimum Number of Pushes to Type Word I",
            problem_slug="minimum-number-of-pushes-to-type-word-i",
            difficulty="Easy",
            url="https://leetcode.com/problems/minimum-number-of-pushes-to-type-word-i/",
        )
        info_cpp = ProblemInfo(
            problem_number=3014,
            problem_slug="minimum-number-of-pushes-to-type-word-i",
            problem_title="Minimum Number of Pushes to Type Word I",
            language="cpp",
            difficulty="Easy",
        )

        # 1. Setup existing state & folder with C++ solution
        res_cpp = self.solution_manager.create_solution(info_cpp)
        self.assertTrue(res_cpp.success)
        self.solution_manager.write_solution_file(info_cpp, "int main() { return 0; }")
        doc_cpp = self.readme_manager.generate(meta, info_cpp).document
        self.solution_manager.write_readme(info_cpp, doc_cpp)

        state1 = self.state_manager.apply_sync_case_a(
            ProblemStateEntry(
                problem_number=3014,
                problem_slug="minimum-number-of-pushes-to-type-word-i",
                problem_title="Minimum Number of Pushes to Type Word I",
                difficulty="Easy",
                languages=("cpp",),
                folder_name="3014-minimum-number-of-pushes-to-type-word-i",
                last_synced="2026-08-03T00:00:00Z",
            ),
            self.state_manager.load_state() or self.state_manager.empty_state(),
        )
        self.state_manager.save_state(state1)

        # 2. Add Java solution (Case C)
        info_java = ProblemInfo(
            problem_number=3014,
            problem_slug="minimum-number-of-pushes-to-type-word-i",
            problem_title="Minimum Number of Pushes to Type Word I",
            language="java",
            difficulty="Easy",
        )
        current_state = self.state_manager.load_state()
        sync_case = self.state_manager.detect_sync_case(3014, "java", current_state)
        self.assertEqual(sync_case, "C")

        res_java = self.solution_manager.create_solution(info_java)
        self.assertTrue(res_java.success, f"create_solution failed: {res_java.message}")
        self.solution_manager.write_solution_file(info_java, "class Solution {}")
        doc_java = self.readme_manager.generate(meta, info_java).document
        self.solution_manager.write_readme(info_java, doc_java)

        state2 = self.state_manager.apply_sync_case_c(3014, "java", current_state)
        self.state_manager.save_state(state2)
        root_readme_content = self.repo_readme_manager.generate(state2)
        self.repo_readme_manager.write(self.repo_dir / "README.md", root_readme_content)

        # Commit changes to verify git status cleanliness after push/commit
        os.system(f'git -C "{self.repo_dir}" add .')
        os.system(f'git -C "{self.repo_dir}" commit -m "Add Java solution for #3014"')

        # 3. Verifications
        folder = self.repo_dir / "3014-minimum-number-of-pushes-to-type-word-i"
        self.assertTrue((folder / "solution.cpp").exists())
        self.assertTrue((folder / "solution.java").exists())

        final_state = self.state_manager.load_state()
        self.assertEqual(final_state.total_solved, 1)
        self.assertEqual(final_state.problems[0].languages, ("cpp", "java"))

        # Verify git working tree cleanliness
        status_output = self.repository_manager.repository_status()
        self.assertTrue(status_output.clean)

    def test_8_manual_entry_ui_fallback_and_pipeline(self) -> None:
        """Test manual entry fallback UI visibility and zero downstream branching."""
        from views.new_solution_view import NewSolutionView
        from PySide6.QtWidgets import QApplication
        import sys

        app = QApplication.instance() or QApplication(sys.argv)
        tmpl_mock = MagicMock()
        tmpl_mock.get_template.return_value = MagicMock(success=True, template=MagicMock(content=""))
        view = NewSolutionView(
            solution_manager=self.solution_manager,
            metadata_manager=self.metadata_manager,
            readme_manager=self.readme_manager,
            template_manager=tmpl_mock,
            repository_manager=self.repository_manager,
            database_manager=self.database_manager,
            state_manager=self.state_manager,
            health_manager=self.health_manager,
            repo_readme_manager=self.repo_readme_manager,
        )
        view.show()

        # 1. Simulate failed GraphQL fetch
        view.lookup_input.setText("42")
        view._on_fetch_result(MetadataResult(success=False, message="Problem not found"))

        # Verify manual entry section and child inputs are visible
        self.assertTrue(view.manual_entry_section.isVisible())
        self.assertTrue(view._manual_number_input.isVisible())
        self.assertTrue(view._manual_title_input.isVisible())
        self.assertTrue(view._manual_slug_input.isVisible())
        self.assertTrue(view._manual_difficulty_combo.isVisible())
        self.assertEqual(view._manual_number_input.text(), "42")

        # 2. Fill manual fields and click Use Manual Entry
        view._manual_title_input.setText("Trapping Rain Water")
        view._manual_slug_input.setText("trapping-rain-water")
        view._manual_difficulty_combo.setCurrentText("Hard")
        view._on_manual_entry()

        # Verify manual entry hides and preview card shows identical ProblemMetadata
        self.assertFalse(view.manual_entry_section.isVisible())
        self.assertTrue(view.preview_card.isVisible())
        self.assertIsNotNone(view._current_metadata)
        self.assertEqual(view._current_metadata.problem_number, 42)
        self.assertEqual(view._current_metadata.problem_title, "Trapping Rain Water")
        self.assertEqual(view._current_metadata.problem_slug, "trapping-rain-water")
        self.assertEqual(view._current_metadata.difficulty, "Hard")

    def test_9_post_sync_form_reset_on_success_and_preservation_on_failure(self) -> None:
        """Test that form resets ONLY after successful sync, and preserves values on sync failure."""
        from views.new_solution_view import NewSolutionView
        from core.repository_manager import PushResult
        from PySide6.QtWidgets import QApplication
        import sys

        app = QApplication.instance() or QApplication(sys.argv)
        tmpl_mock = MagicMock()
        tmpl_mock.get_template.return_value = MagicMock(success=True, template=MagicMock(content=""))
        view = NewSolutionView(
            solution_manager=self.solution_manager,
            metadata_manager=self.metadata_manager,
            readme_manager=self.readme_manager,
            template_manager=tmpl_mock,
            repository_manager=self.repository_manager,
            database_manager=self.database_manager,
            state_manager=self.state_manager,
            health_manager=self.health_manager,
            repo_readme_manager=self.repo_readme_manager,
        )
        view.show()

        # Populate form fields
        view.lookup_input.setText("1")
        view.explanation_editor.setPlainText("my algorithm")
        view.notes_editor.setPlainText("my notes")
        view.code_editor.set_content("int main() {}")
        view._manual_number_input.setText("1")
        view._manual_title_input.setText("Two Sum")

        # 1. Failed sync must preserve every user value
        view._on_sync_result(PushResult(success=False, message="Sync failed", remote="origin", branch="main", commit_hash="", error="Network error"))

        self.assertEqual(view.lookup_input.text(), "1")
        self.assertEqual(view.explanation_editor.toPlainText(), "my algorithm")
        self.assertEqual(view.notes_editor.toPlainText(), "my notes")
        self.assertEqual(view.code_editor.toPlainText(), "int main() {}")
        self.assertEqual(view._manual_number_input.text(), "1")
        self.assertEqual(view._manual_title_input.text(), "Two Sum")

        # 2. Successful sync must reset every field to initial state
        view._on_sync_result(PushResult(success=True, message="Sync successful", remote="origin", branch="main", commit_hash="12345", error=None))

        self.assertEqual(view.lookup_input.text(), "")
        self.assertEqual(view.explanation_editor.toPlainText(), "")
        self.assertEqual(view.notes_editor.toPlainText(), "")
        self.assertEqual(view.code_editor.toPlainText(), "")
        self.assertEqual(view._manual_number_input.text(), "")
        self.assertEqual(view._manual_title_input.text(), "")
        self.assertIsNone(view._current_metadata)
        self.assertFalse(view.preview_card.isVisible())
        self.assertFalse(view.editor_section.isVisible())

    def test_10_session_aware_language_selection(self) -> None:
        """
        Verify session-aware language selection behavior:
        1. Default = C++ -> Launch app -> C++ selected.
        2. User changes to Python -> Python selected (_session_language = "python").
        3. Sync succeeds -> Reset -> Python remains selected.
        4. Solve another problem -> Python remains selected.
        5. Close app / Launch again (new session) -> C++ selected.
        6. Change Settings default to Java -> Restart app (new session) -> Java selected.
        """
        from views.new_solution_view import NewSolutionView
        from core.repository_manager import PushResult
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QShowEvent
        import sys

        app = QApplication.instance() or QApplication(sys.argv)
        tmpl_mock = MagicMock()
        tmpl_mock.get_template.return_value = MagicMock(success=True, template=MagicMock(content=""))
        
        # 1. Configured default = C++
        settings_mock = MagicMock()
        settings_mock.get.side_effect = lambda sec, key: "C++" if sec == "leetcode" and key == "default_language" else None

        # App Launch 1
        view = NewSolutionView(
            solution_manager=self.solution_manager,
            metadata_manager=self.metadata_manager,
            readme_manager=self.readme_manager,
            template_manager=tmpl_mock,
            repository_manager=self.repository_manager,
            database_manager=self.database_manager,
            state_manager=self.state_manager,
            health_manager=self.health_manager,
            repo_readme_manager=self.repo_readme_manager,
            settings_manager=settings_mock,
        )
        self.assertEqual(view._selected_language, "cpp")
        self.assertEqual(view._session_language, "cpp")

        # User changes to Python
        view._change_language_by_user("python")
        self.assertEqual(view._selected_language, "python")
        self.assertEqual(view._session_language, "python")

        # Sync succeeds -> Reset -> Python remains selected
        view._on_sync_result(PushResult(success=True, message="Sync successful", remote="origin", branch="main", commit_hash="123", error=None))
        self.assertEqual(view._selected_language, "python")
        self.assertEqual(view._session_language, "python")

        # Tab navigation during same session -> Python remains selected
        view.showEvent(QShowEvent())
        self.assertEqual(view._selected_language, "python")

        # 2. Close app / Launch again (new session) -> C++ selected
        view_session2 = NewSolutionView(
            solution_manager=self.solution_manager,
            metadata_manager=self.metadata_manager,
            readme_manager=self.readme_manager,
            template_manager=tmpl_mock,
            repository_manager=self.repository_manager,
            database_manager=self.database_manager,
            state_manager=self.state_manager,
            health_manager=self.health_manager,
            repo_readme_manager=self.repo_readme_manager,
            settings_manager=settings_mock,
        )
        self.assertEqual(view_session2._selected_language, "cpp")
        self.assertEqual(view_session2._session_language, "cpp")

        # 3. Change Settings default to Java -> Restart app (new session) -> Java selected
        settings_mock.get.side_effect = lambda sec, key: "Java" if sec == "leetcode" and key == "default_language" else None
        view_session3 = NewSolutionView(
            solution_manager=self.solution_manager,
            metadata_manager=self.metadata_manager,
            readme_manager=self.readme_manager,
            template_manager=tmpl_mock,
            repository_manager=self.repository_manager,
            database_manager=self.database_manager,
            state_manager=self.state_manager,
            health_manager=self.health_manager,
            repo_readme_manager=self.repo_readme_manager,
            settings_manager=settings_mock,
        )
        self.assertEqual(view_session3._selected_language, "java")
        self.assertEqual(view_session3._session_language, "java")

        # 4. Failed sync -> preserves current language
        view_session3._select_language("csharp")
        view_session3._on_sync_result(PushResult(success=False, message="Sync failed", remote="origin", branch="main", commit_hash="", error="Error"))
        self.assertEqual(view_session3._selected_language, "csharp")

    def test_2_case_b_same_language_overwrite(self) -> None:
        """Test Case B: Overwriting Java leaves sibling solution.cpp and solution.py 100% untouched."""
        meta = ProblemMetadata(problem_number=3014, problem_title="Minimum Number of Pushes", problem_slug="minimum-number-of-pushes-to-type-word-i", difficulty="Easy", url="http://...")
        info_cpp = ProblemInfo(3014, "minimum-number-of-pushes-to-type-word-i", "Title", "cpp", "Easy")
        info_py = ProblemInfo(3014, "minimum-number-of-pushes-to-type-word-i", "Title", "python", "Easy")
        info_java = ProblemInfo(3014, "minimum-number-of-pushes-to-type-word-i", "Title", "java", "Easy")

        folder = self.repo_dir / "3014-minimum-number-of-pushes-to-type-word-i"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "solution.cpp").write_text("int cpp() {}", encoding="utf-8")
        (folder / "solution.py").write_text("def py(): pass", encoding="utf-8")
        (folder / "solution.java").write_text("class JavaOld {}", encoding="utf-8")

        state = ProblemStateEntry(3014, "minimum-number-of-pushes-to-type-word-i", "Title", "Easy", ("cpp", "python", "java"), "3014-minimum-number-of-pushes-to-type-word-i", "2026-08-03T00:00:00Z")
        self.state_manager.save_state(self.state_manager.apply_sync_case_a(state, self.state_manager.empty_state()))

        sync_case = self.state_manager.detect_sync_case(3014, "java", self.state_manager.load_state())
        self.assertEqual(sync_case, "B")

        # Perform Case B overwrite for Java
        c_res = self.solution_manager.create_solution(info_java)
        self.assertTrue(c_res.success)
        w_res = self.solution_manager.write_solution_file(info_java, "class JavaNew {}")
        self.assertTrue(w_res.success)

        state2 = self.state_manager.apply_sync_case_b(3014, "java", "updated notes", self.state_manager.load_state())
        self.state_manager.save_state(state2)

        # Verifications
        self.assertEqual((folder / "solution.cpp").read_text(encoding="utf-8"), "int cpp() {}")
        self.assertEqual((folder / "solution.py").read_text(encoding="utf-8"), "def py(): pass")
        self.assertEqual((folder / "solution.java").read_text(encoding="utf-8"), "class JavaNew {}")

    def test_3_sibling_language_preservation(self) -> None:
        """Test replacing C++ leaves Python file 100% untouched."""
        folder = self.repo_dir / "0001-two-sum"
        folder.mkdir(parents=True, exist_ok=True)
        cpp_file = folder / "solution.cpp"
        py_file = folder / "solution.py"
        cpp_file.write_text("// original cpp", encoding="utf-8")
        py_file.write_text("# original python", encoding="utf-8")

        # Overwrite C++
        info_cpp = ProblemInfo(problem_number=1, problem_slug="two-sum", problem_title="Two Sum", language="cpp", difficulty="Easy")
        self.solution_manager.write_solution_file(info_cpp, "// updated cpp")

        self.assertEqual(cpp_file.read_text(encoding="utf-8"), "// updated cpp")
        self.assertEqual(py_file.read_text(encoding="utf-8"), "# original python")

    def test_3b_replace_explanation_only(self) -> None:
        """Test Test 3B: Updating explanation leaves source code & personal notes untouched."""
        meta = ProblemMetadata(problem_number=1, problem_title="Two Sum", problem_slug="two-sum", difficulty="Easy", url="https://leetcode.com/problems/two-sum/")
        info_cpp = ProblemInfo(problem_number=1, problem_slug="two-sum", problem_title="Two Sum", language="cpp", difficulty="Easy")
        notes = SolutionNotes(content="Personal notes A", created_at="2026-08-03T00:00:00Z")

        # Initial README with Explanation A
        doc_a = self.readme_manager.generate(meta, info_cpp, explanation="Explanation A", notes=notes).document
        self.assertIn("## Explanation\n\nExplanation A", doc_a.markdown)
        self.assertIn("## My Notes\n\nPersonal notes A", doc_a.markdown)

        # Update Explanation to Explanation B
        doc_b = self.readme_manager.generate(meta, info_cpp, explanation="Explanation B", notes=notes).document
        self.assertIn("## Explanation\n\nExplanation B", doc_b.markdown)
        self.assertIn("## My Notes\n\nPersonal notes A", doc_b.markdown)

    def test_4_metadata_only_silent_recovery_guard(self) -> None:
        """Test missing solution file causes HealthManager to enter protected mode without silent restore."""
        state1 = self.state_manager.apply_sync_case_a(
            ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("cpp", "python"), "0001-two-sum", "2026-08-03T00:00:00Z"),
            self.state_manager.empty_state()
        )
        self.state_manager.save_state(state1)
        folder = self.repo_dir / "0001-two-sum"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "solution.cpp").write_text("int main() {}", encoding="utf-8")
        # solution.py is MISSING

        report = self.health_manager.check_repository_health()
        self.assertFalse(report.healthy)
        self.assertEqual(report.mode, "protected")
        self.assertIn("missing_solution_file:0001-two-sum/solution.py", report.failed_checks)

        # Verify attempt_silent_restore rejects user solution files
        res = self.health_manager.attempt_silent_restore("0001-two-sum/solution.py", self.repo_dir)
        self.assertFalse(res.success)

    def test_5_workspace_a_b_a_toggle(self) -> None:
        """Test switching Workspace A -> B -> A reloads exact state and cache."""
        ws_b = self.test_dir / "workspace_b"
        ws_b.mkdir(parents=True, exist_ok=True)
        (ws_b / "repository").mkdir(parents=True, exist_ok=True)

        # Setup Workspace A state
        state_a = self.state_manager.apply_sync_case_a(
            ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("cpp",), "0001-two-sum", "2026-08-03T00:00:00Z"),
            self.state_manager.empty_state()
        )
        self.state_manager.save_state(state_a)
        (self.repo_dir / "0001-two-sum").mkdir(parents=True, exist_ok=True)
        (self.repo_dir / "0001-two-sum" / "solution.cpp").write_text("int main() {}", encoding="utf-8")
        self.database_manager.rebuild_cache_from_state(state_a)

        self.assertEqual(len(self.database_manager.recent_history()), 1)

        # Switch to Workspace B
        self.settings_manager.set("workspace", "root", str(ws_b))
        self.settings_manager.set("workspace", "repository_path", str(ws_b / "repository"))
        self.workspace_manager.clear_cache()
        self.repository_manager.clear_cache()

        state_b = self.state_manager.load_state()
        self.assertIsNone(state_b)
        self.database_manager.clear_cache()
        self.assertEqual(len(self.database_manager.recent_history()), 0)

        # Switch back to Workspace A
        self.settings_manager.set("workspace", "root", str(self.ws_dir))
        self.settings_manager.set("workspace", "repository_path", str(self.repo_dir))
        self.workspace_manager.clear_cache()
        self.repository_manager.clear_cache()

        reloaded_state_a = self.state_manager.load_state()
        self.assertIsNotNone(reloaded_state_a)
        self.assertEqual(reloaded_state_a.total_solved, 1)
        self.database_manager.rebuild_cache_from_state(reloaded_state_a)
        self.assertEqual(len(self.database_manager.recent_history()), 1)

    def test_6_explanation_vs_notes_readme_mapping(self) -> None:
        """Test explanation and notes map into separate sections in README."""
        meta = ProblemMetadata(problem_number=1, problem_title="Two Sum", problem_slug="two-sum", difficulty="Easy", url="https://leetcode.com/problems/two-sum/")
        info = ProblemInfo(problem_number=1, problem_slug="two-sum", problem_title="Two Sum", language="python", difficulty="Easy")
        notes = SolutionNotes(content="My notes here", created_at="2026-08-03T00:00:00Z")

        doc = self.readme_manager.generate(meta, info, explanation="My algorithm explanation", notes=notes).document
        self.assertIn("## Explanation\n\nMy algorithm explanation", doc.markdown)
        self.assertIn("## My Notes\n\nMy notes here", doc.markdown)

    def test_7_post_sync_working_tree_cleanliness(self) -> None:
        """Test git status --porcelain returns clean output after staging and committing."""
        (self.repo_dir / "0001-two-sum").mkdir(parents=True, exist_ok=True)
        (self.repo_dir / "0001-two-sum" / "solution.py").write_text("print('hello')", encoding="utf-8")
        os.system(f'git -C "{self.repo_dir}" add .')
        os.system(f'git -C "{self.repo_dir}" commit -m "Add solution"')

        res = subprocess_run_git(["git", "status", "--porcelain"], cwd=str(self.repo_dir))
        self.assertEqual(res.strip(), "")


def subprocess_run_git(cmd: list[str], cwd: str) -> str:
    import subprocess
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.stdout


if __name__ == "__main__":
    unittest.main()
