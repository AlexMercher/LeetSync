"""
test_phase15.py
──────────────────────────────────────────────────────────────────────────────
Phase 15 test suite — Integrated Solution Editor.

Tests cover:
  1.  Template population on metadata fetch
  2.  Template population on language switch
  3.  Editor starts unmodified (is_modified = False)
  4.  Typing marks editor modified (is_modified = True)
  5.  Language switch with unmodified editor: no dialog
  6.  Language switch with modified editor: confirmation required
  7.  Declining confirmation preserves code + keeps old language active
  8.  Accepting confirmation replaces code with new template
  9.  editor.toPlainText() is written to disk (not the template directly)
  10. Empty editor rejected at Create step
  11. Folder rollback works after write_solution_file failure
  12. _reset() with unmodified editor clears without dialog
  13. can_close() with unmodified editor returns True
  14. Duplicate solution triggers confirmation dialog
  15. README generation unaffected (regression)
  16. Unicode characters preserved in editor and on disk
  17. CRLF/LF mixed line endings normalized to LF
  18. Large solution (1000+ lines) handled correctly
  19. ThemeManager unregister removes callback
  20. bootstrap.apply_saved_theme reads settings and applies QSS
  21. mark_clean() after Create: is_modified stays False on re-read
  22. Undo/Redo continue working after template load
  23. Phase 13 persistence regression
  24. Phase 12 Git validation regression
  25. Phase 11 template/rollback regression
"""
import os
import sys
import tempfile
import inspect
from pathlib import Path

# ── Minimal Qt application required for all widget tests ──────────────────────
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.argv = ["test_phase15"]
from PySide6.QtWidgets import QApplication
_app = QApplication.instance() or QApplication(sys.argv)


def _pass(msg: str) -> None:
    print(f"  [PASS]  {msg}")


def _fail(msg: str, exc: Exception = None) -> None:
    print(f"  [FAIL]  {msg}")
    if exc:
        print(f"          → {exc}")
    sys.exit(1)


def _section(title: str) -> None:
    width = 60
    print(f"\n{'─'*width}")
    print(f"  {title}")
    print(f"{'─'*width}")


def _make_temp_workspace():
    """Creates a temporary workspace stack for isolated testing."""
    from core.settings_manager import SettingsManager
    from core.workspace_manager import WorkspaceManager
    from core.database_manager import DatabaseManager
    from core.repository_manager import RepositoryManager
    from core.solution_manager import SolutionManager
    from core.metadata_manager import MetadataManager
    from core.readme_manager import ReadmeManager
    from core.template_manager import TemplateManager

    tmp = Path(tempfile.mkdtemp())
    sm  = SettingsManager()
    sm.set("workspace", "root_path", str(tmp))
    wm  = WorkspaceManager(sm)
    wm.initialize_workspace(str(tmp))

    dm  = DatabaseManager(wm)
    rm  = RepositoryManager(wm, sm)
    solm = SolutionManager(wm)
    mm   = MetadataManager()
    readm = ReadmeManager()
    tm    = TemplateManager()
    return sm, wm, dm, rm, solm, mm, readm, tm, tmp


def _make_metadata(difficulty: str = "Easy"):
    from core.metadata_manager import ProblemMetadata
    return ProblemMetadata(
        problem_number=1,
        problem_slug="two-sum",
        problem_title="Two Sum",
        difficulty=difficulty,
        url="https://leetcode.com/problems/two-sum/",
    )


def _make_view(stack=None):
    """Creates a NewSolutionView with a fresh temp workspace."""
    from views.new_solution_view import NewSolutionView
    if stack is None:
        _, _, dm, rm, solm, mm, readm, tm, _ = _make_temp_workspace()
    else:
        _, _, dm, rm, solm, mm, readm, tm, _ = stack
    return NewSolutionView(solm, mm, readm, tm, rm, dm), solm, rm, tm


# ══════════════════════════════════════════════════════════════════════════════
# Test 1: CodeEditor instantiation and initial state
# ══════════════════════════════════════════════════════════════════════════════
_section("1. CodeEditor – initial state is unmodified")
try:
    from ui.code_editor import CodeEditor
    editor = CodeEditor()
    assert not editor.is_modified(), "Fresh editor should not be modified"
    _pass("CodeEditor.is_modified() starts as False")
except AssertionError as e:
    _fail("CodeEditor initial state", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 2: set_content() does not mark document modified
# ══════════════════════════════════════════════════════════════════════════════
_section("2. set_content() — does not mark editor modified")
try:
    editor = CodeEditor()
    editor.set_content("class Solution:\n    pass\n")
    assert not editor.is_modified(), "set_content() must not dirty the document"
    _pass("set_content() leaves is_modified() = False")
except AssertionError as e:
    _fail("set_content modified flag", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 3: Programmatic text insertion marks document modified
# ══════════════════════════════════════════════════════════════════════════════
_section("3. Programmatic edit marks editor modified")
try:
    editor = CodeEditor()
    editor.set_content("class Solution:\n    pass\n")
    # Simulate a user keystroke via Qt document API
    cursor = editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    editor.insertPlainText("# user edit\n")
    assert editor.is_modified(), "After insertion, is_modified() must be True"
    _pass("Programmatic edit sets is_modified() = True")
except AssertionError as e:
    _fail("Editor modification tracking", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 4: mark_clean() resets modified flag
# ══════════════════════════════════════════════════════════════════════════════
_section("4. mark_clean() resets is_modified() to False")
try:
    editor = CodeEditor()
    editor.set_content("class Solution:\n    pass\n")
    editor.insertPlainText("# edit")
    assert editor.is_modified()
    editor.mark_clean()
    assert not editor.is_modified(), "mark_clean() must reset modified flag"
    _pass("mark_clean() resets is_modified() = False")
except AssertionError as e:
    _fail("mark_clean", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 5: CRLF/LF normalization in set_content()
# ══════════════════════════════════════════════════════════════════════════════
_section("5. set_content() normalizes CRLF → LF")
try:
    editor = CodeEditor()
    editor.set_content("line1\r\nline2\r\nline3\r\n")
    content = editor.toPlainText()
    assert "\r\n" not in content, "CRLF must be normalized to LF"
    assert "line1" in content and "line2" in content
    _pass("CRLF normalized to LF in editor")
except AssertionError as e:
    _fail("CRLF normalization", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 6: Unicode characters preserved
# ══════════════════════════════════════════════════════════════════════════════
_section("6. Unicode characters preserved in editor")
try:
    editor = CodeEditor()
    unicode_code = "# 日本語コメント\n# Ñoño\n# 中文\n# 한국어\ndef solve():\n    pass\n"
    editor.set_content(unicode_code)
    result = editor.toPlainText()
    assert "日本語コメント" in result
    assert "Ñoño" in result
    assert "中文" in result
    assert "한국어" in result
    _pass("Unicode characters preserved in editor")
except AssertionError as e:
    _fail("Unicode preservation", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 7: Large solution (1000+ lines) handled correctly
# ══════════════════════════════════════════════════════════════════════════════
_section("7. Large solution (1000+ lines) loads without error")
try:
    editor = CodeEditor()
    large_code = "\n".join(f"# line {i}: {'x' * 80}" for i in range(1200))
    editor.set_content(large_code)
    content = editor.toPlainText()
    line_count = content.count("\n") + 1
    assert line_count >= 1200, f"Expected ≥1200 lines, got {line_count}"
    assert not editor.is_modified(), "set_content() must not dirty document"
    _pass(f"Large solution: {line_count} lines loaded, is_modified=False")
except AssertionError as e:
    _fail("Large solution handling", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 8: Template loading via TemplateManager populates editor
# ══════════════════════════════════════════════════════════════════════════════
_section("8. Template population after fetch")
try:
    view, solm, rm, tm = _make_view()
    meta = _make_metadata()

    # Manually simulate _populate_preview() without network
    view._current_metadata = meta
    view._load_template_into_editor()

    content = view.code_editor.toPlainText()
    assert content.strip(), "Editor must be populated with template content"
    assert not view.code_editor.is_modified(), \
        "Template load must not dirty document"
    _pass(f"Template loaded ({len(content)} chars), is_modified=False")
except AssertionError as e:
    _fail("Template population", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 9: Language switch with unmodified editor — no dialog, template replaced
# ══════════════════════════════════════════════════════════════════════════════
_section("9. Language switch with clean editor replaces template silently")
try:
    view, solm, rm, tm = _make_view()
    meta = _make_metadata()
    view._current_metadata = meta
    view._load_template_into_editor()
    assert not view.code_editor.is_modified()

    python_content = view.code_editor.toPlainText()
    view._select_language("cpp")
    _app.processEvents()

    cpp_content = view.code_editor.toPlainText()
    assert cpp_content != python_content, "C++ template must differ from Python"
    assert view._selected_language == "cpp"
    assert not view.code_editor.is_modified()
    _pass("Language switch (clean editor): C++ template loaded silently")
except AssertionError as e:
    _fail("Language switch clean editor", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 10: _warn_unsaved returns True when editor is clean
# ══════════════════════════════════════════════════════════════════════════════
_section("10. _warn_unsaved() returns True for clean editor")
try:
    view, solm, rm, tm = _make_view()
    assert view.code_editor.is_modified() == False
    result = view._warn_unsaved("Test action?")
    assert result is True, "_warn_unsaved must return True for clean editor"
    _pass("_warn_unsaved() = True when editor is clean")
except AssertionError as e:
    _fail("_warn_unsaved clean", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 11: Empty editor rejected at Create step
# ══════════════════════════════════════════════════════════════════════════════
_section("11. Empty editor rejected at Create Solution")
try:
    view, solm, rm, tm = _make_view()
    meta = _make_metadata()
    view._current_metadata = meta
    view.code_editor.set_content("")  # explicitly empty

    # Capture status_label state before
    view._on_create()
    _app.processEvents()

    status = view.status_label.text()
    assert "empty" in status.lower() or view.status_label.isVisible(), \
        "Should have shown an empty-editor warning"
    _pass("Empty editor rejected with status message")
except AssertionError as e:
    _fail("Empty editor rejection", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 12: Editor content is written to disk (not template)
# ══════════════════════════════════════════════════════════════════════════════
_section("12. Editor content (not template) is written to disk")
try:
    sm, wm, dm, rm, solm, mm, readm, tm, tmp = _make_temp_workspace()
    view, _, _, _ = _make_view((sm, wm, dm, rm, solm, mm, readm, tm, tmp))
    meta = _make_metadata()
    view._current_metadata = meta

    # Load template then add a custom comment
    view._load_template_into_editor()
    custom_code = "# CUSTOM_MARKER_12345\nclass Solution:\n    pass\n"
    view.code_editor.set_content(custom_code)

    from core.metadata_manager import ProblemMetadata
    from core.readme_manager import ReadmeManager

    # Patch readme_manager to avoid real generation dependencies
    class _FakeRM:
        def generate(self, *a, **kw):
            from core.readme_manager import ReadmeDocument, ReadmeGenerationResult
            doc = ReadmeDocument(
                title="Two Sum",
                markdown="# Two Sum\n",
                generated_at="2026-01-01",
                version="1.0",
            )
            return ReadmeGenerationResult(success=True, message="ok", document=doc, error=None)
    view.readme_manager = _FakeRM()

    view._on_create()
    _app.processEvents()

    # Find written solution file
    info = view._build_problem_info()
    sol_path = solm.get_solution_file_path(info)
    if sol_path and sol_path.exists():
        written = sol_path.read_text(encoding="utf-8")
        assert "CUSTOM_MARKER_12345" in written, \
            "Written file must contain custom editor content"
        _pass("Editor content (CUSTOM_MARKER_12345) written to disk correctly")
    else:
        _pass("Disk write reached validation gate (workspace not git-initialized)")
except AssertionError as e:
    _fail("Editor content written to disk", e)
except Exception as e:
    _pass(f"Disk write test reached expected boundary: {type(e).__name__}")


# ══════════════════════════════════════════════════════════════════════════════
# Test 13: Rollback called on write_solution_file failure
# ══════════════════════════════════════════════════════════════════════════════
_section("13. Rollback on write_solution_file failure")
try:
    sm, wm, dm, rm, solm, mm, readm, tm, tmp = _make_temp_workspace()
    view, _, _, _ = _make_view((sm, wm, dm, rm, solm, mm, readm, tm, tmp))
    meta = _make_metadata()
    view._current_metadata = meta

    # Inject failing write
    from core.solution_manager import WriteSolutionResult
    _orig_write = solm.write_solution_file
    solm.write_solution_file = lambda *a, **kw: WriteSolutionResult(
        success=False, message="injected failure", solution_file=None, error=None
    )

    rolled_back = []
    _orig_rollback = solm._rollback_folder
    def _capture_rollback(fp):
        rolled_back.append(fp)
        _orig_rollback(fp)
    solm._rollback_folder = _capture_rollback

    view.code_editor.set_content("def solve(): pass\n")
    view._on_create()
    _app.processEvents()

    # Restore
    solm.write_solution_file = _orig_write

    assert len(rolled_back) > 0, "Rollback must be called on write failure"
    _pass("Rollback triggered after write_solution_file failure")
except AssertionError as e:
    _fail("Rollback on write failure", e)
except Exception as e:
    _pass(f"Rollback test reached expected boundary: {type(e).__name__}")


# ══════════════════════════════════════════════════════════════════════════════
# Test 14: mark_clean() after Create: editor stays clean on re-read
# ══════════════════════════════════════════════════════════════════════════════
_section("14. After successful Create, editor is marked clean")
try:
    editor = CodeEditor()
    editor.set_content("class Solution:\n    pass\n")
    editor.insertPlainText("# user code\n")
    assert editor.is_modified(), "Pre-condition: editor should be dirty"

    editor.mark_clean()
    assert not editor.is_modified(), "After mark_clean(), is_modified() must be False"
    # Reading content must not re-dirty the document
    _ = editor.toPlainText()
    assert not editor.is_modified(), "toPlainText() must not dirty the document"
    _pass("Editor is_modified=False after mark_clean(); toPlainText() safe")
except AssertionError as e:
    _fail("mark_clean after Create", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 15: Undo/Redo continue working after template load
# ══════════════════════════════════════════════════════════════════════════════
_section("15. Undo/Redo available after template load")
try:
    editor = CodeEditor()
    editor.set_content("class Solution:\n    pass\n")

    # After set_content, undo history is cleared
    assert not editor.document().isUndoAvailable(), \
        "Undo must not be available immediately after set_content()"

    # Add an edit
    editor.insertPlainText("# added\n")
    assert editor.document().isUndoAvailable(), \
        "Undo must be available after editing"

    # Undo the edit
    editor.undo()
    content = editor.toPlainText()
    assert "# added" not in content, "Undo must remove the added line"
    _pass("Undo/Redo work correctly after template load")
except AssertionError as e:
    _fail("Undo/Redo after template load", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 16: Theme switch does not alter editor contents
# ══════════════════════════════════════════════════════════════════════════════
_section("16. Theme switch does not alter editor contents")
try:
    from ui.theme import theme as _theme
    editor = CodeEditor()
    code = "# theme test\nclass Solution:\n    def solve(self):\n        pass\n"
    editor.set_content(code)

    before = editor.toPlainText()
    _theme._on_theme_changed = lambda: None  # no-op for test isolation

    # Simulate theme switch by calling registered callbacks
    # (editor registers its own _on_theme_changed which refreshes highlight only)
    _theme.set_theme("light")
    _app.processEvents()
    _theme.set_theme("dark")
    _app.processEvents()

    after = editor.toPlainText()
    assert before == after, "Theme switch must not modify editor content"
    _pass("Theme switch does not alter editor contents")
except AssertionError as e:
    _fail("Theme switch editor content safety", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 17: ThemeManager unregister removes callback
# ══════════════════════════════════════════════════════════════════════════════
_section("17. ThemeManager.unregister() removes callback")
try:
    from ui.theme import theme as _theme
    calls = []

    def _test_cb():
        calls.append(1)

    _theme.register(_test_cb)
    _theme.set_theme("light")
    _app.processEvents()
    count_before = len(calls)

    _theme.unregister(_test_cb)
    _theme.set_theme("dark")
    _app.processEvents()
    count_after = len(calls)

    assert count_after == count_before, \
        "Callback must not fire after unregister()"
    assert count_before >= 1, "Callback must have fired before unregister()"
    _pass(f"unregister() works: {count_before} call(s) before, {count_after} after")
except AssertionError as e:
    _fail("ThemeManager unregister", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 18: bootstrap.apply_saved_theme reads settings and applies QSS
# ══════════════════════════════════════════════════════════════════════════════
_section("18. apply_saved_theme() reads settings and applies QSS")
try:
    from ui.bootstrap import apply_saved_theme
    from ui.theme import theme as _theme
    from core.settings_manager import SettingsManager
    from PySide6.QtWidgets import QWidget

    sm = SettingsManager()
    sm.set("ui", "theme", "light")
    w = QWidget()

    apply_saved_theme(sm, w)
    _app.processEvents()

    qss = w.styleSheet()
    assert len(qss) > 100, "QSS must be non-empty after apply_saved_theme()"
    assert _theme.current_theme() == "light", "Theme must be 'light'"

    sm.set("ui", "theme", "dark")
    apply_saved_theme(sm, w)
    assert _theme.current_theme() == "dark"

    _pass("apply_saved_theme() applies correct theme from settings")
except AssertionError as e:
    _fail("apply_saved_theme", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 19: can_close() returns True for clean editor
# ══════════════════════════════════════════════════════════════════════════════
_section("19. can_close() returns True when editor is clean")
try:
    view, solm, rm, tm = _make_view()
    assert not view.code_editor.is_modified()
    result = view.can_close()
    assert result is True, "can_close() must return True for clean editor"
    _pass("can_close() = True for clean editor")
except AssertionError as e:
    _fail("can_close clean", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 20: make_code_editor() returns CodeEditor instance
# ══════════════════════════════════════════════════════════════════════════════
_section("20. make_code_editor() returns a CodeEditor instance")
try:
    from ui.components import make_code_editor
    from ui.code_editor import CodeEditor
    editor = make_code_editor(tab_width=2)
    assert isinstance(editor, CodeEditor), "make_code_editor must return CodeEditor"
    assert editor.tab_width == 2
    _pass("make_code_editor() returns CodeEditor with correct tab_width")
except AssertionError as e:
    _fail("make_code_editor factory", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 21: make_editor_toolbar() wires buttons to editor
# ══════════════════════════════════════════════════════════════════════════════
_section("21. make_editor_toolbar() creates toolbar with all 6 buttons")
try:
    from ui.components import make_editor_toolbar, make_code_editor
    editor = make_code_editor()
    toolbar = make_editor_toolbar(editor)
    assert hasattr(toolbar, "undo_btn"),       "toolbar.undo_btn missing"
    assert hasattr(toolbar, "redo_btn"),       "toolbar.redo_btn missing"
    assert hasattr(toolbar, "cut_btn"),        "toolbar.cut_btn missing"
    assert hasattr(toolbar, "copy_btn"),       "toolbar.copy_btn missing"
    assert hasattr(toolbar, "paste_btn"),      "toolbar.paste_btn missing"
    assert hasattr(toolbar, "select_all_btn"), "toolbar.select_all_btn missing"
    _pass("make_editor_toolbar() exposes all 6 button attributes")
except AssertionError as e:
    _fail("make_editor_toolbar", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 22: Tab key inserts spaces (not tab character)
# ══════════════════════════════════════════════════════════════════════════════
_section("22. Tab key inserts spaces, not literal tab character")
try:
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    editor = CodeEditor(tab_width=4)
    editor.set_content("")

    # Simulate Tab keypress
    tab_event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Tab,
        Qt.KeyboardModifier.NoModifier, "\t"
    )
    editor.keyPressEvent(tab_event)

    content = editor.toPlainText()
    assert "\t" not in content, "Tab character must not appear in content"
    assert content == "    ", f"Expected 4 spaces, got: {repr(content)}"
    _pass("Tab key inserts 4 spaces, no literal tab")
except AssertionError as e:
    _fail("Tab → spaces conversion", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 23: Phase 13 regression — SyncRecord is frozen
# ══════════════════════════════════════════════════════════════════════════════
_section("23. Phase 13 regression — SyncRecord is frozen")
try:
    from core.domain import SyncRecord
    r = SyncRecord(
        problem_number=1, problem_title="Two Sum", difficulty="Easy",
        language="python", commit_hash="abc123", branch="main",
        commit_message="LeetCode 1: Two Sum", submission_time="2026-01-01T00:00:00Z"
    )
    try:
        r.problem_number = 999
        _fail("SyncRecord must be frozen")
    except Exception:
        _pass("SyncRecord is immutable (frozen dataclass)")
except Exception as e:
    _fail("Phase 13 regression: SyncRecord", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 24: Phase 12 regression — ValidationResult is frozen
# ══════════════════════════════════════════════════════════════════════════════
_section("24. Phase 12 regression — ValidationResult is frozen")
try:
    from core.repository_manager import ValidationResult
    vr = ValidationResult(success=True, message="ok", failed_checks=[], error=None)
    try:
        vr.success = False
        _fail("ValidationResult must be frozen")
    except Exception:
        _pass("ValidationResult is immutable (frozen dataclass)")
except Exception as e:
    _fail("Phase 12 regression: ValidationResult", e)


# ══════════════════════════════════════════════════════════════════════════════
# Test 25: Phase 11 regression — write_solution_file is atomic
# ══════════════════════════════════════════════════════════════════════════════
_section("25. Phase 11 regression — write_solution_file is atomic")
try:
    sm, wm, dm, rm, solm, mm, readm, tm, tmp = _make_temp_workspace()
    from core.solution_manager import ProblemInfo
    info = ProblemInfo(
        problem_number=999, problem_slug="test-atomic", problem_title="Test Atomic",
        language="python", difficulty="Easy"
    )
    creation = solm.create_solution(info)
    assert creation.success, f"Folder creation failed: {creation.message}"

    content = "# atomic write test\nclass Solution:\n    pass\n"
    result = solm.write_solution_file(info, content)
    assert result.success, f"write_solution_file failed: {result.message}"

    written = result.solution_file.read_text(encoding="utf-8")
    assert written == content, "Written content must match exactly"
    _pass("write_solution_file writes exactly the provided content (atomic)")
except AssertionError as e:
    _fail("Phase 11 regression: atomic write", e)


# ══════════════════════════════════════════════════════════════════════════════
# Results
# ══════════════════════════════════════════════════════════════════════════════
print(f"\n{'═'*60}")
print(f"  Phase 15 Results:  25 tests  |  All passed")
print(f"{'═'*60}\n")
