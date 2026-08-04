"""
test_solution_manager.py
────────────────────────────────────────────────────────────────────────────
Regression tests for Phase 8 – SolutionManager.

Run with:
    conda activate ./venv
    python test_solution_manager.py
"""
import shutil
import sys
from pathlib import Path

# ── bootstrap path ──────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))

from core.settings_manager import SettingsManager
from core.workspace_manager import WorkspaceManager
from core.solution_manager import SolutionManager, ProblemInfo


def _make_stack(root: Path):
    sm = SettingsManager()
    wm = WorkspaceManager(sm)
    wm.initialize_workspace(str(root))
    sol = SolutionManager(wm)
    return sol


def run_tests():
    test_root = Path("test_solution_workspace").resolve()
    if test_root.exists():
        shutil.rmtree(test_root, ignore_errors=True)

    sol = _make_stack(test_root)

    info = ProblemInfo(
        problem_number=1,
        problem_slug="two-sum",
        problem_title="Two Sum",
        language="python",
    )

    # ── 1. Canonical naming ─────────────────────────────────────────────────
    print("Test 1: canonical folder name")
    assert sol.generate_folder_name(info) == "0001-two-sum"
    assert sol.generate_solution_filename(info) == "solution.py"
    assert sol.generate_readme_filename() == "README.md"
    print("  PASS")

    # ── 2. Valid solution creation ──────────────────────────────────────────
    print("Test 2: valid solution creation")
    result = sol.create_solution(info)
    assert result.success, f"Expected success, got: {result.message}"
    assert result.folder_path is not None and result.folder_path.is_dir()
    assert result.solution_file is not None and result.solution_file.exists()
    assert result.readme_file is not None and result.readme_file.exists()
    print("  PASS")

    # ── 3. Duplicate detection ──────────────────────────────────────────────
    print("Test 3: duplicate detection")
    dup = sol.create_solution(info)
    assert not dup.success
    assert isinstance(dup.error, FileExistsError)
    print("  PASS")

    # ── 4. Invalid problem number ───────────────────────────────────────────
    print("Test 4: invalid problem number")
    bad_num = ProblemInfo(
        problem_number=-5,
        problem_slug="two-sum",
        problem_title="Two Sum",
        language="python",
    )
    result4 = sol.create_solution(bad_num)
    assert not result4.success
    assert isinstance(result4.error, ValueError)
    print("  PASS")

    # ── 5. Invalid language ─────────────────────────────────────────────────
    print("Test 5: invalid language")
    bad_lang = ProblemInfo(
        problem_number=2,
        problem_slug="add-two-numbers",
        problem_title="Add Two Numbers",
        language="cobol",
    )
    result5 = sol.create_solution(bad_lang)
    assert not result5.success
    assert isinstance(result5.error, ValueError)
    print("  PASS")

    # ── 6. All supported languages ──────────────────────────────────────────
    print("Test 6: create solutions in all supported languages")
    langs = {
        "cpp":        ".cpp",
        "java":       ".java",
        "javascript": ".js",
        "csharp":     ".cs",
    }
    for num, (lang, ext) in enumerate(langs.items(), start=10):
        p = ProblemInfo(
            problem_number=num,
            problem_slug=f"problem-{num}",
            problem_title=f"Problem {num}",
            language=lang,
        )
        r = sol.create_solution(p)
        assert r.success, f"Failed for language {lang}: {r.message}"
        assert r.solution_file is not None
        assert r.solution_file.suffix == ext, (
            f"Expected {ext}, got {r.solution_file.suffix}"
        )
    print("  PASS")

    # ── 7. Rollback / invalid slug test ────────────────────────────────────
    print("Test 7: slug with forbidden characters is rejected before touching disk")
    traversal = ProblemInfo(
        problem_number=99,
        problem_slug="../../etc/passwd",   # contains / which is forbidden
        problem_title="Evil",
        language="python",
    )
    r7 = sol.create_solution(traversal)
    assert not r7.success, "Expected failure for traversal slug"
    assert isinstance(r7.error, ValueError), f"Expected ValueError, got {type(r7.error)}"
    # Confirm the folder was NOT created
    assert not (test_root / "repository" / "0099-../../etc/passwd").exists()
    print("  PASS")

    # ── 8. Persistence across restart ───────────────────────────────────────
    print("Test 8: folder persists across manager re-instantiation")
    sol2 = _make_stack(test_root)   # new stack, same root (initialize_workspace is idempotent)
    assert sol2.solution_folder_exists(info), "Folder should persist after restart"
    print("  PASS")

    # ── Cleanup ─────────────────────────────────────────────────────────────
    shutil.rmtree(test_root, ignore_errors=True)
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    run_tests()
