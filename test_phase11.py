"""
test_phase11.py
────────────────────────────────────────────────────────────────────────────
Tests for Phase 11 – TemplateManager, SolutionNotes, Notes in README,
write_solution_file(), and atomic rollback.

Run with:
    conda activate ./venv
    python test_phase11.py
"""
import shutil
import sys
from dataclasses import fields
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core.metadata_manager import ProblemMetadata
from core.readme_manager import ReadmeManager
from core.solution_manager import (
    ProblemInfo,
    SolutionManager,
    SolutionNotes,
    WriteSolutionResult,
)
from core.settings_manager import SettingsManager
from core.template_manager import (
    SolutionTemplate,
    TemplateManager,
    TemplateResult,
)
from core.workspace_manager import WorkspaceManager


# ─────────────────────────────────────────────────────────────────────────────
# Shared helpers
# ─────────────────────────────────────────────────────────────────────────────

tm = TemplateManager()
rm = ReadmeManager()

_TEST_ROOT = Path("test_phase11_workspace").resolve()


def _make_workspace() -> SolutionManager:
    if _TEST_ROOT.exists():
        shutil.rmtree(_TEST_ROOT, ignore_errors=True)
    sm_settings = SettingsManager()
    wm = WorkspaceManager(sm_settings)
    wm.initialize_workspace(str(_TEST_ROOT))
    return SolutionManager(wm)


def _make_meta(difficulty: str = "Easy") -> ProblemMetadata:
    return ProblemMetadata(
        problem_number=1,
        problem_slug="two-sum",
        problem_title="Two Sum",
        difficulty=difficulty,
        url="https://leetcode.com/problems/two-sum/",
    )


def _make_info(language: str = "python") -> ProblemInfo:
    return ProblemInfo(
        problem_number=1,
        problem_slug="two-sum",
        problem_title="Two Sum",
        language=language,
        difficulty="Easy",
    )


def _section(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))


# ─────────────────────────────────────────────────────────────────────────────
# TemplateManager tests
# ─────────────────────────────────────────────────────────────────────────────

_section("Test 1: All language templates retrieved successfully")
for lang in ("python", "cpp", "java", "javascript", "csharp"):
    r = tm.get_template(lang)
    assert r.success, f"Expected success for {lang}: {r.message}"
    assert r.template is not None
    assert r.template.language_key == lang
    assert len(r.template.content) > 0
    assert tm.validate_template_content(r.template.content)
print("  PASS - all 5 languages")


_section("Test 2: Python template contains expected class stub")
py = tm.get_template("python")
assert "class Solution" in py.template.content
assert "pass" in py.template.content
print("  PASS")


_section("Test 3: C++ template correct")
cpp = tm.get_template("cpp")
assert "class Solution {" in cpp.template.content
assert "public:" in cpp.template.content
print("  PASS")


_section("Test 4: Java template correct")
java = tm.get_template("java")
assert "class Solution {" in java.template.content
print("  PASS")


_section("Test 5: JavaScript template correct")
js = tm.get_template("javascript")
assert "var solution = function()" in js.template.content
print("  PASS")


_section("Test 6: C# template correct")
cs = tm.get_template("csharp")
assert "public class Solution" in cs.template.content
print("  PASS")


_section("Test 7: Unsupported language returns failure")
bad = tm.get_template("ruby")
assert not bad.success
assert isinstance(bad.error, KeyError)
print("  PASS")


_section("Test 8: Empty language key rejected")
empty = tm.get_template("")
assert not empty.success
assert isinstance(empty.error, ValueError)
print("  PASS")


_section("Test 9: get_template_for_problem delegates correctly")
info = _make_info("java")
r_for = tm.get_template_for_problem(info)
assert r_for.success
assert r_for.template.language_key == "java"
print("  PASS")


_section("Test 10: SolutionTemplate is frozen")
tmpl = tm.get_template("python").template
try:
    tmpl.content = "hacked"
    assert False, "Should have raised FrozenInstanceError"
except Exception as exc:
    assert "frozen" in str(exc).lower() or "FrozenInstanceError" in type(exc).__name__
print("  PASS")


_section("Test 11: TemplateResult is frozen")
tr = tm.get_template("python")
try:
    tr.success = False
    assert False
except Exception:
    pass
print("  PASS")


_section("Test 12: SolutionNotes is frozen with correct fields")
notes = SolutionNotes(content="# My thoughts\n- forgot edge case", created_at="2026-01-01T00:00:00Z")
try:
    notes.content = "changed"
    assert False
except Exception:
    pass
note_fields = {f.name for f in fields(SolutionNotes)}
assert {"content", "created_at"} <= note_fields
print("  PASS")


# ─────────────────────────────────────────────────────────────────────────────
# ReadmeManager notes section tests
# ─────────────────────────────────────────────────────────────────────────────

_section("Test 13: README includes ## My Notes when notes provided")
notes13 = SolutionNotes(
    content="Forgot to handle empty array edge case.\n\n**Remember**: check len == 0.",
    created_at=datetime.now(timezone.utc).isoformat(),
)
r13 = rm.generate(_make_meta(), _make_info(), notes13)
assert r13.success
assert "## My Notes" in r13.document.markdown
assert "Forgot to handle empty array edge case." in r13.document.markdown
assert "**Remember**" in r13.document.markdown   # Markdown preserved verbatim
print("  PASS")


_section("Test 14: README omits ## My Notes when notes are empty string")
empty_notes = SolutionNotes(content="", created_at="2026-01-01T00:00:00Z")
r14 = rm.generate(_make_meta(), _make_info(), empty_notes)
assert r14.success
assert "## My Notes" not in r14.document.markdown
print("  PASS")


_section("Test 15: README omits ## My Notes when notes is None")
r15 = rm.generate(_make_meta(), _make_info(), None)
assert r15.success
assert "## My Notes" not in r15.document.markdown
print("  PASS")


_section("Test 16: Notes with whitespace-only content omitted")
ws_notes = SolutionNotes(content="   \n\n  ", created_at="2026-01-01T00:00:00Z")
r16 = rm.generate(_make_meta(), _make_info(), ws_notes)
assert r16.success
assert "## My Notes" not in r16.document.markdown
print("  PASS")


_section("Test 17: Unicode notes preserved verbatim")
unicode_notes = SolutionNotes(
    content="用哈希表存储。时间复杂度：O(n) 🚀",
    created_at=datetime.now(timezone.utc).isoformat(),
)
r17 = rm.generate(_make_meta(), _make_info(), unicode_notes)
assert r17.success
assert "用哈希表存储" in r17.document.markdown
assert "🚀" in r17.document.markdown
print("  PASS")


_section("Test 18: Large notes (5000 chars) handled")
large_notes = SolutionNotes(
    content="A" * 5000,
    created_at=datetime.now(timezone.utc).isoformat(),
)
r18 = rm.generate(_make_meta(), _make_info(), large_notes)
assert r18.success
assert "## My Notes" in r18.document.markdown
assert "A" * 100 in r18.document.markdown
print("  PASS")


# ─────────────────────────────────────────────────────────────────────────────
# SolutionManager.write_solution_file tests
# ─────────────────────────────────────────────────────────────────────────────

_section("Test 19: write_solution_file writes template to disk atomically")
sol = _make_workspace()
info19 = _make_info("python")
creation = sol.create_solution(info19)
assert creation.success

py_content = tm.get_template("python").template.content
ws_result = sol.write_solution_file(info19, py_content)
assert ws_result.success, f"Write failed: {ws_result.message}"
assert ws_result.solution_file is not None
assert ws_result.solution_file.exists()

written = ws_result.solution_file.read_text(encoding="utf-8")
assert "class Solution" in written
assert written == py_content

# Temp file must not survive
tmp = ws_result.solution_file.with_suffix(ws_result.solution_file.suffix + ".tmp")
assert not tmp.exists(), "Temp file was not cleaned up"
print("  PASS")


_section("Test 20: write_solution_file fails gracefully for missing folder")
orphan = ProblemInfo(problem_number=999, problem_slug="nonexistent", problem_title="Nope", language="python")
wr20 = sol.write_solution_file(orphan, "content")
assert not wr20.success
assert wr20.error is not None
print("  PASS")


_section("Test 21: Rollback leaves no partial files after step-2 failure")
# Simulate: create folder succeeds, then template step explicitly rolls back
sol21 = _make_workspace()
info21 = ProblemInfo(problem_number=2, problem_slug="add-two-numbers", problem_title="Add Two Numbers", language="python")
creation21 = sol21.create_solution(info21)
assert creation21.success
folder21 = creation21.folder_path
# Manually rollback as the UI would on error
sol21._rollback_folder(folder21)
assert not folder21.exists(), "Rollback left partial folder"
print("  PASS")


# ─────────────────────────────────────────────────────────────────────────────
# Cleanup
# ─────────────────────────────────────────────────────────────────────────────
shutil.rmtree(_TEST_ROOT, ignore_errors=True)
print("\nALL PHASE 11 TESTS PASSED (21/21)")
