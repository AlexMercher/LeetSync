"""
Phase 20 Desktop-Extension Interoperability Regression Tests.

Verifies README multi-language round-trip preservation, unmanaged user-section
preservation, and state deletion compatibility between Python Desktop and
the Chrome Extension.
"""
import unittest

from core.domain import ProblemStateEntry
from core.metadata_manager import ProblemMetadata
from core.readme_manager import ReadmeManager
from core.repo_readme_manager import RepoReadmeManager
from core.solution_manager import ProblemInfo
from core.state_manager import StateManager


class _DummyWorkspace:
    def get_repository_path(self):
        return None


class TestPhase20Interop(unittest.TestCase):
    def setUp(self):
        self.rm = ReadmeManager()
        self.sm = StateManager(_DummyWorkspace())
        self.rrm = RepoReadmeManager()
        self.meta = ProblemMetadata(
            problem_number=1,
            problem_slug="two-sum",
            problem_title="Two Sum",
            difficulty="Easy",
            url="https://leetcode.com/problems/two-sum/",
        )

    def test_scenario_a_desktop_preserves_extension_other_language_and_user_blocks(self):
        extension_readme = (
            "# 1. Two Sum\n\n---\n\n"
            "## Explanation\n\n"
            "<!-- LEETSYNC:LANG:cpp:START -->\n### C++ (Accepted Submission)\n\nOld C++\n<!-- LEETSYNC:LANG:cpp:END -->\n\n"
            "<!-- LEETSYNC:LANG:python:START -->\n### Python (Accepted Submission)\n\nPython dict\n<!-- LEETSYNC:LANG:python:END -->\n\n---\n\n"
            "<!-- LEETSYNC:USER:START -->\nCustom user benchmarks\n<!-- LEETSYNC:USER:END -->"
        )

        info_cpp = ProblemInfo(1, "two-sum", "Two Sum", "cpp", "Easy")
        res = self.rm.generate(
            self.meta,
            info_cpp,
            explanation="Updated C++ hash map",
            existing_markdown=extension_readme,
        )
        self.assertTrue(res.success)
        md = res.document.markdown
        self.assertIn("Updated C++ hash map", md)
        self.assertIn("<!-- LEETSYNC:LANG:python:START -->", md)
        self.assertIn("Python dict", md)
        self.assertIn("Custom user benchmarks", md)

    def test_scenario_e_deletion_accounting_preserves_remaining_language(self):
        state = self.sm.empty_state()
        state = self.sm.apply_sync_case_a(
            ProblemStateEntry(1, "two-sum", "Two Sum", "Easy", ("python",), "0001-two-sum", "2026-08-03T11:00:00Z"),
            state,
            "2026-08-03T11:00:00Z",
        )
        state = self.sm.apply_sync_case_c(1, "cpp", state, "2026-08-03T12:00:00Z")
        del_res = self.sm.apply_deletion(1, state, language_to_remove="cpp")
        self.assertTrue(del_res.success)
        self.assertEqual(del_res.new_state.total_solved, 1)
        self.assertEqual(del_res.new_state.problems[0].languages, ("python",))
        readme = self.rrm.generate(del_res.new_state)
        self.assertIn("| Python | 1 |", readme)


if __name__ == "__main__":
    unittest.main()
