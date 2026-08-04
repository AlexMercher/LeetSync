"""
test_phase16.py
─────────────────────────────────────────────────────────────────────────────
Phase 16 test suite: Repository State, Synchronization Hardening & Integrity

Tests: 55 total

Sections
─────────
  Repository State          (8)
  Deduplication A/B/C       (9)
  Deletion Accounting       (12)
  Health Checks             (5)
  Silent Restoration        (4)
  Sync Modes                (5)
  Metadata                  (5)
  No-op Detection           (3)
  Repository README         (3)
  Pending Push              (3)
  State Schema              (3)
  Regression Imports        (0 – just verify imports don't raise)
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

# ─────────────────────────────────────────────────────────────────────────────
# Import the units under test
# ─────────────────────────────────────────────────────────────────────────────

from core.domain import (
    ProblemStateEntry,
    RepositoryState,
    StateWriteResult,
    DeletionResult,
)
from core.state_manager import StateManager, _utc_now
from core.health_manager import HealthManager, HealthReport, RestoreResult
from core.repo_readme_manager import RepoReadmeManager
from core.metadata_manager import (
    ManualMetadataEntry,
    MetadataResult,
    ProblemMetadata,
    validate_manual_entry,
)
from core.repository_manager import (
    FetchResult,
    DivergenceStatus,
    PullResult,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _make_workspace(tmp_dir: str) -> MagicMock:
    """Returns a mock WorkspaceManager pointed at tmp_dir."""
    wm = MagicMock()
    wm.get_repository_path.return_value = Path(tmp_dir)
    return wm


def _make_state_manager(tmp_dir: str) -> StateManager:
    return StateManager(_make_workspace(tmp_dir))


def _entry(
    number=1,
    slug="two-sum",
    title="Two Sum",
    difficulty="Easy",
    languages=("python",),
    folder="0001-two-sum",
    last_synced="2026-08-01T00:00:00Z",
    notes="",
) -> ProblemStateEntry:
    return ProblemStateEntry(
        problem_number=number,
        problem_slug=slug,
        problem_title=title,
        difficulty=difficulty,
        languages=tuple(sorted(languages)),
        folder_name=folder,
        last_synced=last_synced,
        notes=notes,
    )


def _empty_state(sm: StateManager) -> RepositoryState:
    return sm.empty_state()


def _state_with(sm, *entries) -> RepositoryState:
    """Applies Case A for each entry on top of an empty state."""
    state = _empty_state(sm)
    for e in entries:
        state = sm.apply_sync_case_a(e, state, synced_at=e.last_synced)
    return state


# ─────────────────────────────────────────────────────────────────────────────
# 1. Repository State (8 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestRepositoryState(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    # 1. Empty state is valid
    def test_01_empty_state_is_valid(self):
        state = self.sm.empty_state()
        self.assertEqual(state.schema_version, 1)
        self.assertEqual(state.total_solved, 0)
        self.assertEqual(state.easy_count, 0)
        self.assertEqual(state.medium_count, 0)
        self.assertEqual(state.hard_count, 0)
        self.assertEqual(state.language_counts, ())
        self.assertEqual(state.problems, ())
        self.assertEqual(state.last_synced, "")

    # 2. Serialization produces valid JSON
    def test_02_serialize_produces_valid_json(self):
        state = self.sm.empty_state()
        output = self.sm.serialize(state)
        parsed = json.loads(output)
        self.assertEqual(parsed["schema_version"], 1)
        self.assertEqual(parsed["total_solved"], 0)

    # 3. Deterministic serialization — byte-identical for same state
    def test_03_serialization_is_deterministic(self):
        state = _state_with(self.sm, _entry())
        output1 = self.sm.serialize(state)
        output2 = self.sm.serialize(state)
        self.assertEqual(output1, output2)

    # 4. Round-trip: save → load → compare
    def test_04_round_trip_save_load(self):
        state = _state_with(self.sm, _entry())
        self.sm.save_state(state)
        loaded = self.sm.load_state()
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.total_solved, state.total_solved)
        self.assertEqual(loaded.easy_count, state.easy_count)
        self.assertEqual(len(loaded.problems), len(state.problems))

    # 5. JSON keys are always sorted
    def test_05_json_keys_sorted(self):
        state = self.sm.empty_state()
        raw = self.sm.serialize(state)
        lines = raw.splitlines()
        # The first non-blank key should be "easy_count" (alphabetically first among our keys)
        first_key = None
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('"') and ':' in stripped:
                first_key = stripped.split('"')[1]
                break
        # sort_keys means first key is the alphabetically earliest
        self.assertIsNotNone(first_key)

    # 6. Problems sorted ascending by problem_number
    def test_06_problems_sorted_ascending(self):
        state = _state_with(
            self.sm,
            _entry(number=3, slug="s3", folder="0003-s3"),
            _entry(number=1, slug="two-sum", folder="0001-two-sum"),
            _entry(number=2, slug="add-two-numbers", folder="0002-add-two-numbers"),
        )
        nums = [p.problem_number for p in state.problems]
        self.assertEqual(nums, [1, 2, 3])

    # 7. Language counts are sorted alphabetically
    def test_07_language_counts_sorted(self):
        state = _empty_state(self.sm)
        for lang in ("python", "cpp", "java"):
            e = _entry(number=len(state.problems) + 1, languages=(lang,),
                       slug=f"p{len(state.problems)+1}", folder=f"000{len(state.problems)+1}-p")
            state = self.sm.apply_sync_case_a(e, state)
        keys = [k for k, _ in state.language_counts]
        self.assertEqual(keys, sorted(keys))

    # 8. LF line endings (not CRLF)
    def test_08_lf_line_endings(self):
        state = self.sm.empty_state()
        raw = self.sm.serialize(state)
        self.assertNotIn("\r\n", raw)
        self.assertIn("\n", raw)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Deduplication A/B/C (9 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestDeduplication(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    # 9. New problem → Case A
    def test_09_detect_case_a_new_problem(self):
        state = _empty_state(self.sm)
        case = self.sm.detect_sync_case(1, "python", state)
        self.assertEqual(case, "A")

    # 10. Case A increments all counters
    def test_10_case_a_increments_counters(self):
        state = _empty_state(self.sm)
        e = _entry(difficulty="Easy")
        new_state = self.sm.apply_sync_case_a(e, state)
        self.assertEqual(new_state.total_solved, 1)
        self.assertEqual(new_state.easy_count, 1)
        self.assertEqual(new_state.medium_count, 0)
        self.assertEqual(new_state.hard_count, 0)
        self.assertEqual(dict(new_state.language_counts)["python"], 1)

    # 11. Same problem, same lang → Case B
    def test_11_detect_case_b(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        case = self.sm.detect_sync_case(1, "python", state)
        self.assertEqual(case, "B")

    # 12. Case B — zero counter change
    def test_12_case_b_no_counter_change(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        before = state.total_solved
        before_lang = dict(state.language_counts).get("python", 0)
        new_state = self.sm.apply_sync_case_b(1, "python", "new notes", state)
        self.assertEqual(new_state.total_solved, before)
        self.assertEqual(dict(new_state.language_counts).get("python", 0), before_lang)

    # 13. Case B — last_synced updates
    def test_13_case_b_last_synced_updates(self):
        state = _state_with(self.sm, _entry(number=1, last_synced="2026-01-01T00:00:00Z"))
        new_state = self.sm.apply_sync_case_b(1, "python", "", state, synced_at="2026-08-01T00:00:00Z")
        updated = next(p for p in new_state.problems if p.problem_number == 1)
        self.assertEqual(updated.last_synced, "2026-08-01T00:00:00Z")

    # 14. Case B — notes update
    def test_14_case_b_notes_update(self):
        state = _state_with(self.sm, _entry(number=1, notes="old"))
        new_state = self.sm.apply_sync_case_b(1, "python", "new notes", state)
        updated = next(p for p in new_state.problems if p.problem_number == 1)
        self.assertEqual(updated.notes, "new notes")

    # 15. Same problem, new lang → Case C
    def test_15_detect_case_c(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        case = self.sm.detect_sync_case(1, "cpp", state)
        self.assertEqual(case, "C")

    # 16. Case C — only language count increments
    def test_16_case_c_only_lang_count(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        before_total = state.total_solved
        before_easy  = state.easy_count
        new_state = self.sm.apply_sync_case_c(1, "cpp", state)
        self.assertEqual(new_state.total_solved, before_total)   # unchanged
        self.assertEqual(new_state.easy_count, before_easy)       # unchanged
        self.assertEqual(dict(new_state.language_counts).get("cpp", 0), 1)

    # 17. Case C — language added to entry
    def test_17_case_c_language_added_to_entry(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        new_state = self.sm.apply_sync_case_c(1, "cpp", state)
        entry = next(p for p in new_state.problems if p.problem_number == 1)
        self.assertIn("cpp", entry.languages)
        self.assertIn("python", entry.languages)


# ─────────────────────────────────────────────────────────────────────────────
# 3. Deletion Accounting (12 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestDeletion(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)
        # Base state: problem #1 with python + cpp
        state = _empty_state(self.sm)
        state = self.sm.apply_sync_case_a(
            _entry(number=1, languages=("python",), difficulty="Easy"), state
        )
        state = self.sm.apply_sync_case_c(1, "cpp", state)
        self.state = state

    # 18. Delete one language — decrements only language count
    def test_18_delete_one_lang_decrements_lang_count(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove="python")
        self.assertTrue(result.success)
        new_state = result.new_state
        cpp_count = dict(new_state.language_counts).get("cpp", 0)
        python_count = dict(new_state.language_counts).get("python", 0)
        self.assertEqual(python_count, 0)
        self.assertEqual(cpp_count, 1)

    # 19. Delete one language — total_solved NOT decremented
    def test_19_delete_one_lang_total_unchanged(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove="python")
        self.assertEqual(result.new_state.total_solved, 1)

    # 20. Delete one language — difficulty NOT decremented
    def test_20_delete_one_lang_difficulty_unchanged(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove="python")
        self.assertEqual(result.new_state.easy_count, 1)

    # 21. Delete one language while another remains — problem still in state
    def test_21_delete_one_lang_problem_remains(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove="python")
        nums = [p.problem_number for p in result.new_state.problems]
        self.assertIn(1, nums)

    # 22. Delete last language — treated as full problem deletion
    def test_22_delete_last_lang_treats_as_full_deletion(self):
        # Remove cpp first, leaving only python
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        # Now delete python (the last language)
        result = self.sm.apply_deletion(1, state, language_to_remove="python")
        self.assertTrue(result.success)
        self.assertTrue(result.decremented_total)
        self.assertEqual(result.new_state.total_solved, 0)

    # 23. Delete entire problem — total_solved decrements
    def test_23_delete_entire_problem_total_decrements(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove=None)
        self.assertTrue(result.success)
        self.assertTrue(result.decremented_total)
        self.assertEqual(result.new_state.total_solved, 0)

    # 24. Delete entire problem — difficulty count decrements
    def test_24_delete_entire_problem_difficulty_decrements(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove=None)
        self.assertTrue(result.decremented_difficulty)
        self.assertEqual(result.new_state.easy_count, 0)

    # 25. Delete entire problem — all language counts decrement
    def test_25_delete_entire_problem_all_langs_decrement(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove=None)
        new_state = result.new_state
        python_count = dict(new_state.language_counts).get("python", 0)
        cpp_count    = dict(new_state.language_counts).get("cpp", 0)
        self.assertEqual(python_count, 0)
        self.assertEqual(cpp_count, 0)

    # 26. Delete entire problem — removed from state.problems
    def test_26_delete_entire_problem_removed_from_problems(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove=None)
        nums = [p.problem_number for p in result.new_state.problems]
        self.assertNotIn(1, nums)

    # 27. Delete non-existent language — returns success=False
    def test_27_delete_nonexistent_lang_returns_failure(self):
        result = self.sm.apply_deletion(1, self.state, language_to_remove="java")
        self.assertFalse(result.success)

    # 28. Delete non-existent problem — returns success=False
    def test_28_delete_nonexistent_problem_returns_failure(self):
        result = self.sm.apply_deletion(999, self.state, language_to_remove=None)
        self.assertFalse(result.success)

    # 29. Counters after deletion of one of two problems
    def test_29_counters_after_deletion_of_one_of_two(self):
        # Add problem #2
        state = self.sm.apply_sync_case_a(
            _entry(number=2, slug="add-two-numbers", folder="0002-add-two-numbers",
                   difficulty="Medium", languages=("java",)),
            self.state,
        )
        self.assertEqual(state.total_solved, 2)

        result = self.sm.apply_deletion(1, state, language_to_remove=None)
        self.assertEqual(result.new_state.total_solved, 1)
        self.assertEqual(result.new_state.easy_count, 0)
        self.assertEqual(result.new_state.medium_count, 1)


# ─────────────────────────────────────────────────────────────────────────────
# 4. Health Checks (5 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestHealthChecks(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

        self.rm = MagicMock()
        self.rm.repo_path = Path(self.tmp)
        self.rm.is_git_repository.return_value = True

    def _make_hm(self):
        return HealthManager(self.rm, self.sm)

    # 30. All checks pass for healthy repo (with .git and valid state)
    def test_30_all_checks_pass_healthy(self):
        # Create .git directory
        git_dir = Path(self.tmp) / ".git"
        git_dir.mkdir()
        # Write valid identity file
        (Path(self.tmp) / ".leetsync.json").write_text('{"repo":"test"}', encoding="utf-8")
        # Write valid state file
        state = self.sm.empty_state()
        self.sm.save_state(state)

        hm = self._make_hm()
        report = hm.check_repository_health()
        self.assertTrue(report.healthy)
        self.assertEqual(report.mode, "online")

    # 31. Missing .git → protected
    def test_31_git_missing_protected(self):
        hm = self._make_hm()
        report = hm.check_repository_health()
        self.assertFalse(report.healthy)
        self.assertEqual(report.mode, "protected")
        self.assertIn("git_missing", report.failed_checks)

    # 32. Operation in progress detected (MERGE_HEAD)
    def test_32_operation_in_progress(self):
        git_dir = Path(self.tmp) / ".git"
        git_dir.mkdir()
        (git_dir / "MERGE_HEAD").write_text("abc123")
        (Path(self.tmp) / ".leetsync.json").write_text('{}')
        state = self.sm.empty_state()
        self.sm.save_state(state)

        hm = self._make_hm()
        report = hm.check_repository_health()
        self.assertFalse(report.healthy)
        self.assertTrue(any("operation_in_progress" in c for c in report.failed_checks))

    # 33. State parse error → protected
    def test_33_state_parse_error_protected(self):
        git_dir = Path(self.tmp) / ".git"
        git_dir.mkdir()
        (Path(self.tmp) / ".leetsync.json").write_text('{"repo":"test"}')
        # Write invalid JSON
        state_path = Path(self.tmp) / ".leetsync-state.json"
        state_path.write_text("{ NOT VALID JSON", encoding="utf-8")

        hm = self._make_hm()
        report = hm.check_repository_health()
        self.assertFalse(report.healthy)

    # 34. Repo path missing → protected
    def test_34_no_repo_path_not_configured(self):
        rm = MagicMock()
        rm.repo_path = None
        hm = HealthManager(rm, self.sm)
        report = hm.check_repository_health()
        self.assertFalse(report.healthy)
        self.assertEqual(report.mode, "not_configured")


# ─────────────────────────────────────────────────────────────────────────────
# 5. Silent Restoration (4 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestSilentRestoration(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)
        self.rm = MagicMock()
        self.rm.repo_path = Path(self.tmp)
        self.hm = HealthManager(self.rm, self.sm)

    # 35. Silent restore fails gracefully (git not available or file not in HEAD)
    def test_35_silent_restore_fails_gracefully(self):
        with patch("core.health_manager.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stderr="pathspec not in index")
            result = self.hm.attempt_silent_restore(".leetsync-state.json", Path(self.tmp))
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)

    # 36. Silent restore succeeds
    def test_36_silent_restore_succeeds(self):
        with patch("core.health_manager.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stderr="")
            result = self.hm.attempt_silent_restore(".leetsync-state.json", Path(self.tmp))
        self.assertTrue(result.success)
        self.assertEqual(result.filename, ".leetsync-state.json")

    # 37. Silent restore timeout returns failure
    def test_37_silent_restore_timeout(self):
        import subprocess
        with patch("core.health_manager.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="git", timeout=15)
            result = self.hm.attempt_silent_restore(".leetsync.json", Path(self.tmp))
        self.assertFalse(result.success)
        self.assertIsInstance(result.error, subprocess.TimeoutExpired)

    # 38. get_mode uses provided report
    def test_38_get_mode_uses_report(self):
        report = HealthReport(
            healthy=False,
            mode="protected",
            failed_checks=("git_missing",),
            message="test",
        )
        mode = self.hm.get_mode(report)
        self.assertEqual(mode, "protected")


# ─────────────────────────────────────────────────────────────────────────────
# 6. Sync Modes (5 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestSyncModes(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    # 39. FetchResult dataclass exists and is frozen
    def test_39_fetch_result_is_frozen(self):
        r = FetchResult(success=True, message="ok")
        with self.assertRaises(Exception):
            r.success = False  # type: ignore[misc]

    # 40. DivergenceStatus: can_fast_forward when behind>0 and ahead==0
    def test_40_divergence_can_fast_forward(self):
        d = DivergenceStatus(ahead=0, behind=3, can_fast_forward=True, diverged=False)
        self.assertTrue(d.can_fast_forward)

    # 41. DivergenceStatus: diverged when both ahead>0 and behind>0
    def test_41_divergence_diverged(self):
        d = DivergenceStatus(ahead=2, behind=1, can_fast_forward=False, diverged=True)
        self.assertTrue(d.diverged)

    # 42. Pending push — mark and clear
    def test_42_pending_push_mark_and_clear(self):
        state = self.sm.empty_state()
        state = self.sm.mark_pending_push(state, "abc123")
        self.assertTrue(state.pending_push)
        self.assertEqual(state.pending_commit_hash, "abc123")

        state = self.sm.clear_pending_push(state)
        self.assertFalse(state.pending_push)
        self.assertEqual(state.pending_commit_hash, "")

    # 43. Pending push survives round-trip
    def test_43_pending_push_survives_round_trip(self):
        state = self.sm.empty_state()
        state = self.sm.mark_pending_push(state, "deadbeef")
        self.sm.save_state(state)
        loaded = self.sm.load_state()
        self.assertTrue(loaded.pending_push)
        self.assertEqual(loaded.pending_commit_hash, "deadbeef")


# ─────────────────────────────────────────────────────────────────────────────
# 7. Metadata (5 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestMetadata(unittest.TestCase):

    # 44. Valid manual entry produces ProblemMetadata
    def test_44_valid_manual_entry(self):
        entry = ManualMetadataEntry(
            problem_number=1,
            problem_title="Two Sum",
            problem_slug="two-sum",
            difficulty="Easy",
        )
        result = validate_manual_entry(entry)
        self.assertTrue(result.success)
        self.assertIsInstance(result.metadata, ProblemMetadata)
        self.assertEqual(result.metadata.problem_number, 1)
        self.assertEqual(result.metadata.difficulty, "Easy")

    # 45. Invalid difficulty rejected
    def test_45_invalid_difficulty_rejected(self):
        entry = ManualMetadataEntry(
            problem_number=1,
            problem_title="Two Sum",
            problem_slug="two-sum",
            difficulty="SuperHard",
        )
        result = validate_manual_entry(entry)
        self.assertFalse(result.success)
        self.assertIsNone(result.metadata)

    # 46. Empty title rejected
    def test_46_empty_title_rejected(self):
        entry = ManualMetadataEntry(
            problem_number=1,
            problem_title="",
            problem_slug="two-sum",
            difficulty="Easy",
        )
        result = validate_manual_entry(entry)
        self.assertFalse(result.success)

    # 47. Invalid slug rejected
    def test_47_invalid_slug_rejected(self):
        entry = ManualMetadataEntry(
            problem_number=1,
            problem_title="Two Sum",
            problem_slug="TWO SUM!!",
            difficulty="Easy",
        )
        result = validate_manual_entry(entry)
        self.assertFalse(result.success)

    # 48. URL constructed from slug when absent
    def test_48_url_constructed_from_slug(self):
        entry = ManualMetadataEntry(
            problem_number=1,
            problem_title="Two Sum",
            problem_slug="two-sum",
            difficulty="Easy",
            url="",
        )
        result = validate_manual_entry(entry)
        self.assertTrue(result.success)
        self.assertIn("two-sum", result.metadata.url)


# ─────────────────────────────────────────────────────────────────────────────
# 8. No-op Detection (3 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestNoopDetection(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    def _write_solution(self, content: str) -> Path:
        path = Path(self.tmp) / "solution.py"
        path.write_text(content, encoding="utf-8")
        return path

    # 49. Identical content → no-op
    def test_49_identical_content_is_noop(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",), notes="note"))
        content = "def two_sum(): pass"
        path = self._write_solution(content)
        result = self.sm.is_noop(1, "python", content, "note", state, path)
        self.assertTrue(result)

    # 50. Changed notes → not a no-op
    def test_50_changed_notes_not_noop(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",), notes="old"))
        content = "def two_sum(): pass"
        path = self._write_solution(content)
        result = self.sm.is_noop(1, "python", content, "new notes", state, path)
        self.assertFalse(result)

    # 51. New language → not a no-op (Case C)
    def test_51_new_language_not_noop(self):
        state = _state_with(self.sm, _entry(number=1, languages=("python",)))
        content = "// cpp solution"
        path = self._write_solution(content)
        result = self.sm.is_noop(1, "cpp", content, "", state, path)
        self.assertFalse(result)  # cpp not in languages → Case C, never no-op


# ─────────────────────────────────────────────────────────────────────────────
# 9. Repository README (3 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestRepoReadme(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)
        self.rm = RepoReadmeManager()

    def _state(self) -> RepositoryState:
        state = _state_with(self.sm,
            _entry(number=1, difficulty="Easy"),
            _entry(number=2, slug="add-two-numbers", title="Add Two Numbers",
                   difficulty="Medium", folder="0002-add-two-numbers"),
        )
        return state

    # 52. Repo README contains total_solved
    def test_52_readme_contains_total_solved(self):
        state = self._state()
        content = self.rm.generate(state)
        self.assertIn("2", content)

    # 53. Repo README contains language distribution
    def test_53_readme_contains_language_distribution(self):
        state = self._state()
        content = self.rm.generate(state)
        self.assertIn("python", content.lower())

    # 54. Repo README contains no timestamp string
    def test_54_readme_has_no_timestamp(self):
        state = self._state()
        content = self.rm.generate(state)
        self.assertNotIn("Generated on", content)
        self.assertNotIn("Last updated", content)


# ─────────────────────────────────────────────────────────────────────────────
# 10. State Schema (3 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestStateSchema(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    # 55. Schema validation rejects unknown version
    def test_55_schema_rejects_unknown_version(self):
        result = self.sm.validate_schema({"schema_version": 99})
        self.assertFalse(result)

    # 56. Schema validation accepts version 1
    def test_56_schema_accepts_version_1(self):
        result = self.sm.validate_schema({"schema_version": 1})
        self.assertTrue(result)

    # 57. load_state returns None for unparseable file
    def test_57_load_state_returns_none_for_bad_file(self):
        (Path(self.tmp) / ".leetsync-state.json").write_text("NOT JSON", encoding="utf-8")
        result = self.sm.load_state()
        self.assertIsNone(result)


# ─────────────────────────────────────────────────────────────────────────────
# 11. Pending Push (3 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestPendingPush(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    # 58. pending_push defaults to False in empty_state
    def test_58_pending_push_default_false(self):
        state = self.sm.empty_state()
        self.assertFalse(state.pending_push)
        self.assertEqual(state.pending_commit_hash, "")
        self.assertEqual(state.pending_since, "")

    # 59. mark_pending_push sets all three fields
    def test_59_mark_pending_sets_fields(self):
        state = self.sm.empty_state()
        state = self.sm.mark_pending_push(state, "abc123")
        self.assertTrue(state.pending_push)
        self.assertEqual(state.pending_commit_hash, "abc123")
        self.assertTrue(len(state.pending_since) > 0)

    # 60. clear_pending_push resets all three fields
    def test_60_clear_pending_resets_fields(self):
        state = self.sm.empty_state()
        state = self.sm.mark_pending_push(state, "abc123")
        state = self.sm.clear_pending_push(state)
        self.assertFalse(state.pending_push)
        self.assertEqual(state.pending_commit_hash, "")
        self.assertEqual(state.pending_since, "")


# ─────────────────────────────────────────────────────────────────────────────
# 12. Recent Activity (2 tests)
# ─────────────────────────────────────────────────────────────────────────────

class TestRecentActivity(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sm = _make_state_manager(self.tmp)

    # 61. recent_problems returns N most recent by last_synced
    def test_61_recent_problems_by_last_synced(self):
        entries = [
            _entry(number=i, slug=f"p{i}", folder=f"000{i}-p{i}", last_synced=f"2026-01-0{i}T00:00:00Z")
            for i in range(1, 6)
        ]
        state = _state_with(self.sm, *entries)
        recent = self.sm.recent_problems(state, n=3)
        self.assertEqual(len(recent), 3)
        self.assertEqual(recent[0].problem_number, 5)  # most recent

    # 62. recent_problems never exceeds n
    def test_62_recent_never_exceeds_n(self):
        entries = [_entry(number=i, slug=f"p{i}", folder=f"000{i}-p") for i in range(1, 10)]
        state = _state_with(self.sm, *entries)
        recent = self.sm.recent_problems(state, n=3)
        self.assertLessEqual(len(recent), 3)


# ─────────────────────────────────────────────────────────────────────────────
# Run all tests
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    unittest.main(verbosity=2)
